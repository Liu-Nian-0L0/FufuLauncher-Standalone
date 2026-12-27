using System.Net;
using FufuLauncher.Services;
using Xunit;

namespace FufuLauncher.Tests;

public sealed class MorePlayTimeTests : IDisposable
{
    private readonly string _dir = Directory.CreateTempSubdirectory("fufu-moretime-").FullName;
    private string FilePath => Path.Combine(_dir, "game_play_time.json");
    private GamePlayTimeStore NewStore() => new(_dir);
    public void Dispose() => Directory.Delete(_dir, recursive: true);
    private static readonly DateTime Noon = new(2026, 12, 25, 12, 0, 0, DateTimeKind.Local);

    [Fact]
    public async Task UnreadableReloadRevokesPermissionToSave()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        store.AddPlayTime(Noon, 30);
        await store.SaveAsync();
        const string unsupported = """{"schemaVersion":999,"storageKey":"fufu.game-play-time"}""";
        await File.WriteAllTextAsync(FilePath, unsupported);
        await Assert.ThrowsAsync<NotSupportedException>(() => store.LoadAsync());
        await Assert.ThrowsAsync<InvalidOperationException>(() => store.SaveAsync());
        Assert.Equal(unsupported, await File.ReadAllTextAsync(FilePath));
    }

    [Fact]
    public async Task CompleteInterruptedFirstWriteCanBeRecovered()
    {
        await File.WriteAllTextAsync(FilePath + ".tmp", """{"dailyPlayTimeSeconds":{"2025-01-01":123}}""");
        var store = NewStore();
        Assert.Equal(123, (await store.GetSummaryAsync()).TotalSeconds);
        Assert.True(store.RecoveredFromBackup);
        await store.SaveAsync();
        Assert.Equal(123, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public async Task CorruptUncommittedFirstWriteIsNotOverwrittenAsEmpty()
    {
        await File.WriteAllTextAsync(FilePath + ".tmp", """{"dailyPlayTimeSeconds":""");
        var store = NewStore();
        await Assert.ThrowsAsync<InvalidDataException>(() => store.EnsureInitializedAsync());
        await Assert.ThrowsAsync<InvalidOperationException>(() => store.SaveAsync());
        Assert.True(File.Exists(FilePath + ".tmp"));
    }

    [Fact]
    public async Task CompleteStagingFileCanRescueAnUnreadablePrimaryWithoutBackup()
    {
        await File.WriteAllTextAsync(FilePath, "{truncated");
        await File.WriteAllTextAsync(FilePath + ".tmp", """{"dailyPlayTimeSeconds":{"2025-02-03":215}}""");
        var store = NewStore();
        Assert.Equal(215, (await store.GetSummaryAsync()).TotalSeconds);
        await store.SaveAsync();
        Assert.Equal("{truncated", await File.ReadAllTextAsync(Assert.Single(Directory.GetFiles(_dir, "*.corrupt.*.bak"))));
        Assert.Equal(215, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public async Task TenYearsOfHistorySurviveRepeatedRestartAndOverlaps()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        var start = new DateTime(2016, 1, 1, 12, 0, 0, DateTimeKind.Local);
        var days = (Noon - start).Days;
        var legacy = Enumerable.Range(0, days).ToDictionary(i =>
            start.AddDays(i).ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture), _ => 61);
        await File.WriteAllTextAsync(FilePath, System.Text.Json.JsonSerializer.Serialize(new { dailyPlayTimeSeconds = legacy }));
        await store.LoadAsync();
        for (var i = 0; i < 10; i++)
        {
            store.AddPlayTime(Noon, 90);
            await store.SaveAsync();
            store = NewStore();
            await store.EnsureInitializedAsync();
        }
        var summary = await store.GetSummaryAsync();
        Assert.Equal(days + 1, summary.TotalDays);
        Assert.Equal(days * 61 + 90, summary.TotalSeconds);
    }
}

public sealed class AnnouncementTests
{
    [Theory]
    [InlineData("https://host.invalid/sub", "https://host.invalid/sub/test", true)]
    [InlineData("https://host.invalid", "https://host.invalid/ok", true)]
    [InlineData("https://host.invalid/a", "https://host.invalid/another/file", false)]
    [InlineData("https://host.invalid/sub", "https://host.invalid/sub/../outside", false)]
    [InlineData("https://host.invalid", "https://host.invalid:8080/a", false)]
    [InlineData("https://host.invalid", "http://host.invalid/a", false)]
    [InlineData("https://host.invalid", "https://host.invalid.other.invalid/a", false)]
    [InlineData("http://127.0.0.1:9876", "http://127.0.0.1:9876/news", true)]
    [InlineData("http://host.invalid", "http://host.invalid/a", false)]
    [InlineData("https://host.invalid", "file:///invalid", false)]
    [InlineData("https://host.invalid", "https://someone@host.invalid/info", false)]
    public void NewsLinkStaysInConfiguredOriginAndPrefix(string server, string link, bool valid) =>
        Assert.Equal(valid, StandaloneEndpoint.IsLocalPage(server, link));

    [Theory]
    [InlineData(0, 2)]
    [InlineData(8, 8)]
    [InlineData(999, 120)]
    public void DeadlineStaysBounded(int requested, int actual) =>
        Assert.Equal(TimeSpan.FromSeconds(actual), StandaloneEndpoint.Timeout(requested));

    [Theory]
    [InlineData("{}", null)]
    [InlineData("not-json", null)]
    [InlineData("[]", null)]
    [InlineData("{\"Info\":3}", null)]
    [InlineData("{\"Info\":\"https://other.invalid/news\"}", null)]
    [InlineData("{\"Info\":\"https://host.invalid/sub/news\"}", "https://host.invalid/sub/news")]
    public async Task OneQueryNoFallback(string json, string? expected)
    {
        var stub = new Response(json);
        using var client = new AnnouncementClient(stub);
        Assert.Equal(expected, await client.ReadAsync("https://host.invalid/sub/", 2));
        Assert.Equal("https://host.invalid/sub/announcement.json", Assert.Single(stub.Requests));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("http://host.invalid/")]
    [InlineData("https://host.invalid/?key=unused")]
    [InlineData("https://host.invalid/#fragment")]
    public async Task InvalidOrDisabledEndpointMakesNoRequests(string? endpoint)
    {
        var stub = new Response("{}");
        using var client = new AnnouncementClient(stub);
        Assert.Null(await client.ReadAsync(endpoint, 2));
        Assert.Empty(stub.Requests);
    }

    private sealed class Response(string text) : HttpMessageHandler
    {
        public List<string> Requests { get; } = new();
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
        {
            Requests.Add(request.RequestUri!.AbsoluteUri);
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(text) });
        }
    }
}
