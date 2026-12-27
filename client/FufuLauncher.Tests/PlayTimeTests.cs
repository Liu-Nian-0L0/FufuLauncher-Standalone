using System.Diagnostics;
using System.Globalization;
using System.Text.Json;
using FufuLauncher.Constants;
using FufuLauncher.Models;
using FufuLauncher.Services;
using Xunit;

namespace FufuLauncher.Tests;

public sealed class PlayTimeTests : IDisposable
{
    private readonly string _dir = Directory.CreateTempSubdirectory("fufu-time-").FullName;
    private string FilePath => Path.Combine(_dir, "game_play_time.json");
    private GamePlayTimeStore NewStore() => new(_dir);
    public void Dispose() => Directory.Delete(_dir, recursive: true);

    private static readonly DateTime Noon = new(2026, 12, 25, 12, 0, 0, DateTimeKind.Local);
    private static readonly DateOnly Today = DateOnly.FromDateTime(Noon);
    private static readonly Dictionary<string, long> History = new()
    {
        ["2025-01-01"] = 3660,
        ["2026-11-25"] = 200,
        ["2026-11-26"] = 100,
        ["2026-12-18"] = 60,
        ["2026-12-19"] = 60,
        ["2026-12-25"] = 20,
        ["2026-12-26"] = 500, // Future relative to this query.
        ["2025-01-02"] = 0
    };

    [Theory]
    [InlineData(PlayTimeRange.All, 4100, 6)]
    [InlineData(PlayTimeRange.Last7Days, 80, 2)]
    [InlineData(PlayTimeRange.Last30Days, 240, 4)]
    [InlineData(PlayTimeRange.Custom, 160, 2)]
    public void RangesAreInclusiveAndKeepFirstKnownDay(PlayTimeRange range, long seconds, int days)
    {
        var stats = new GamePlayTimeStats();
        stats.Refresh(History, range, Today, Today.AddDays(-29), Today.AddDays(-7));
        Assert.Equal(seconds, stats.TotalSeconds);
        Assert.Equal(days, stats.DailyRecords.Count);
        Assert.Equal(seconds / days, stats.AverageSeconds);
        Assert.Equal(new DateOnly(2025, 1, 1), stats.FirstRecordedDay);
        Assert.Equal(stats.DailyRecords.OrderByDescending(d => d.Date), stats.DailyRecords);
        Assert.Equal(8, History.Count);
    }

    [Fact]
    public void SameDayAndEmptyRangeAndInvalidDates()
    {
        var stats = new GamePlayTimeStats();
        stats.Refresh(History, PlayTimeRange.Custom, Today, Today, Today);
        Assert.Equal(20, stats.TotalSeconds);
        Assert.Equal("20s", stats.TotalHoursFormatted);
        stats.Refresh(History, PlayTimeRange.Custom, Today, Today.AddDays(-1), Today.AddDays(-1));
        Assert.Empty(stats.DailyRecords);
        Assert.Equal(0, stats.AverageSeconds);
        Assert.NotNull(stats.FirstRecordedDay);
        Assert.Throws<ArgumentException>(() => stats.Refresh(History, PlayTimeRange.Custom, Today, Today, Today.AddDays(-1)));
        Assert.Throws<ArgumentException>(() => stats.Refresh(History, PlayTimeRange.Custom, Today));
        stats.Refresh(new Dictionary<string, long>(), PlayTimeRange.All, Today);
        Assert.Null(stats.FirstRecordedDay);
    }

    [Fact]
    public void RollingWindowMovesAtMidnightAndRefreshesTotals()
    {
        var stats = new GamePlayTimeStats();
        stats.Refresh(History, PlayTimeRange.Last7Days, Today);
        stats.Refresh(History, PlayTimeRange.Last7Days, Today.AddDays(1));
        Assert.Equal(520, stats.TotalSeconds);
        Assert.Equal(260, stats.AverageSeconds);
        Assert.Equal("2026-12-26", stats.DailyRecords[0].DisplayDate);
        var updated = new Dictionary<string, long>(History) { ["2026-12-26"] = 550 };
        stats.Refresh(updated, PlayTimeRange.Last7Days, Today.AddDays(1));
        Assert.Equal(550, stats.DailyRecords[0].PlayTimeSeconds);
        Assert.Equal("9m 30s", stats.TotalHoursFormatted);
        Assert.Equal("265h 54m", GamePlayTimeStats.FormatDuration(957240));
    }

    [Fact]
    public async Task FirstRunEmptyAndReadOnlyQueriesDoNotCreateFiles()
    {
        var store = NewStore();
        await Task.WhenAll(Enumerable.Range(0, 12).Select(_ => store.EnsureInitializedAsync()));
        Assert.Equal(0, (await store.GetSummaryAsync()).TotalSeconds);
        Assert.Empty(Directory.GetFiles(_dir));
    }

    [Fact]
    public async Task ExactMidnightAndCrossYearSegmentsSurviveRestart()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        var midnight = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Local);
        store.AddPlayTime(midnight, 5);
        Assert.Single(store.GetDailyPlayTimeSnapshot());
        store.AddPlayTime(midnight.AddSeconds(8), 10);
        await store.SaveAsync();
        var restarted = NewStore();
        await restarted.EnsureInitializedAsync();
        restarted.AddPlayTime(midnight.AddSeconds(8), 10);
        restarted.AddPlayTime(midnight.AddSeconds(10), 4);
        var days = restarted.GetDailyPlayTimeSnapshot();
        Assert.Equal(5, days["2025-12-31"]);
        Assert.Equal(10, days["2026-01-01"]);
        Assert.Equal(1, (await restarted.GetSummaryAsync()).SegmentCount);
    }

    [Fact]
    public async Task ManyMonthsPreservedAfterFilteringSavingAndRestarting()
    {
        var old = Enumerable.Range(0, 800).ToDictionary(i => Today.AddDays(-i).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture), i => 3600L + i);
        await File.WriteAllTextAsync(FilePath, JsonSerializer.Serialize(new { schemaVersion = 1, dailyPlayTimeSeconds = old }));
        var store = NewStore();
        await store.EnsureInitializedAsync();
        var stats = new GamePlayTimeStats();
        stats.Refresh(store.GetDailyPlayTimeSnapshot(), PlayTimeRange.Last7Days, Today);
        Assert.Equal(7, stats.DailyRecords.Count);
        store.AddPlayTime(Noon, 15);
        await store.SaveAsync();
        var copy = NewStore();
        var totals = await copy.GetSummaryAsync();
        Assert.Equal(800, totals.TotalDays);
        Assert.Equal(old.Values.Sum() + 15, totals.TotalSeconds);
        Assert.Equal(old.Values.Sum(), totals.LegacySeconds);
        Assert.Equal(15, totals.SegmentedSeconds);
        Assert.Equal(1, totals.SegmentCount);
    }

    [Fact]
    public async Task LegacyFileIsMergedByDayWithoutDeletingOrDoubleCounting()
    {
        var cfgPath = Path.Combine(_dir, "FufuConfig.cfg");
        const string legacy = """{"GamePlayTimeData":{"2025-01-01":13,"2026-12-25":120},"OtherSetting":1}""";
        await File.WriteAllTextAsync(cfgPath, legacy);
        await File.WriteAllTextAsync(FilePath, """{"schemaVersion":1,"dailyPlayTimeSeconds":{"2026-12-25":100}}""");
        var store = NewStore();
        Assert.Equal(133, (await store.GetSummaryAsync()).TotalSeconds);
        store.AddPlayTime(Noon, 7);
        await store.SaveAsync();
        Assert.Equal(140, (await NewStore().GetSummaryAsync()).TotalSeconds);
        Assert.Equal(legacy, await File.ReadAllTextAsync(cfgPath));
    }

    [Fact]
    public async Task InterruptedOrLockedWritePreservesPriorCopyAndCanRetry()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        store.AddPlayTime(Noon, 30);
        await store.SaveAsync();
        var original = await File.ReadAllBytesAsync(FilePath);
        store.AddPlayTime(Noon.AddSeconds(10), 10);
        using var cts = new CancellationTokenSource();
        cts.Cancel();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => store.SaveAsync(cts.Token));
        using (var held = new FileStream(FilePath, FileMode.Open, FileAccess.Read, FileShare.None))
        {
            await Assert.ThrowsAnyAsync<IOException>(() => store.SaveAsync());
            var another = NewStore();
            await Assert.ThrowsAnyAsync<IOException>(() => another.EnsureInitializedAsync());
            await Assert.ThrowsAsync<InvalidOperationException>(() => another.SaveAsync());
        }
        Assert.Equal(original, await File.ReadAllBytesAsync(FilePath));
        await store.SaveAsync();
        Assert.Equal(40, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public async Task CorruptPrimaryRecoversBackupAndNeverReplacesItWithCorruptData()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        store.AddPlayTime(Noon, 50);
        await store.SaveAsync();
        store.AddPlayTime(Noon.AddSeconds(5), 5);
        await store.SaveAsync();
        var knownGood = await File.ReadAllBytesAsync(FilePath + ".bak");
        await File.WriteAllTextAsync(FilePath, "{truncated");
        var copy = NewStore();
        Assert.Equal(50, (await copy.GetSummaryAsync()).TotalSeconds);
        Assert.True(copy.RecoveredFromBackup);
        copy.AddPlayTime(Noon.AddSeconds(20), 5);
        await copy.SaveAsync();
        Assert.Equal(knownGood, await File.ReadAllBytesAsync(FilePath + ".bak"));
        Assert.Equal("{truncated", await File.ReadAllTextAsync(Assert.Single(Directory.GetFiles(_dir, "*.corrupt.*.bak"))));
        Assert.Equal(55, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Theory]
    [InlineData("{")]
    [InlineData("{}")]
    [InlineData("""{"dailyPlayTimeSeconds":{"2026-02-30":100}}""")]
    [InlineData("""{"segments":[{"start":1,"end":9223372036854775807}]}""")]
    [InlineData("""{"dailyPlayTimeSeconds":{"2026-01-01":9223372036854775807}}""")]
    public async Task InvalidHistoryIsNotOverwritten(string contents)
    {
        await File.WriteAllTextAsync(FilePath, contents);
        var store = NewStore();
        await Assert.ThrowsAsync<InvalidDataException>(() => store.EnsureInitializedAsync());
        await Assert.ThrowsAsync<InvalidOperationException>(() => store.SaveAsync());
        Assert.Equal(contents, await File.ReadAllTextAsync(FilePath));
    }

    [Theory]
    [InlineData("""{"schemaVersion":3,"storageKey":"fufu.game-play-time"}""")]
    [InlineData("""{"storageKey":"unrelated"}""")]
    public async Task ForeignOrNewerFileCannotBeOverwrittenEvenWhenBackupExists(string contents)
    {
        await File.WriteAllTextAsync(FilePath, contents);
        await File.WriteAllTextAsync(FilePath + ".bak", """{"dailyPlayTimeSeconds":{"2025-01-01":2}}""");
        var store = NewStore();
        await Assert.ThrowsAsync<NotSupportedException>(() => store.EnsureInitializedAsync());
        Assert.Equal(contents, await File.ReadAllTextAsync(FilePath));
    }

    [Fact]
    public async Task SegmentsFromAnotherTimeZoneDoNotDoubleCountCachedDays()
    {
        var end = new DateTimeOffset(Noon).ToUnixTimeSeconds();
        await File.WriteAllTextAsync(FilePath, JsonSerializer.Serialize(new
        {
            schemaVersion = 2, storageKey = GamePlayTimeStore.StorageIdentifier,
            dailyPlayTimeSeconds = new Dictionary<string, long> { ["2026-12-24"] = 50 },
            segments = new[] { new { start = end - 50, end } },
            legacyDailySeconds = new Dictionary<string, long>()
        }));
        Assert.Equal(50, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public async Task ConcurrentSavesAndOutOfOrderSamplesAreIdempotent()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        await Task.WhenAll(Enumerable.Range(0, 35).Reverse().Select(async i =>
        {
            store.AddPlayTime(Noon.AddSeconds(i), 5);
            await store.SaveAsync();
        }));
        Assert.Equal(39, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public async Task CloudFormatLocalRoundTripHasNoDuplicateGain()
    {
        var store = NewStore();
        await store.EnsureInitializedAsync();
        store.AddPlayTime(Noon, 60);
        var payload = await store.BuildCloudPlayTimeJsonAsync("local-test");
        var merged = await store.MergeCloudPlayTimeJsonAsync(payload);
        Assert.True(merged.Ok);
        Assert.Equal(0, merged.AddedSeconds);
        Assert.Equal(60, (await NewStore().GetSummaryAsync()).TotalSeconds);
    }

    [Fact]
    public void SamplesRespectExitPidChangesAbnormalShutdownAndRelaunch()
    {
        var sample = new PlayTimeSampler();
        Assert.Equal(0, sample.Sample(42, 100, 1000));
        Assert.Equal(5, sample.Sample(42, 105, 6000));
        Assert.Equal(0, sample.Sample(42, 105, 6000));
        Assert.Equal(2, sample.Sample(null, 110, 11000, 107));
        Assert.Equal(0, sample.Sample(99, 115, 16000));
        Assert.Equal(0, sample.Sample(100, 120, 21000));
        Assert.Equal(5, sample.Sample(100, 125, 26000));
        Assert.Equal(0, sample.Sample(null, 130, 31000));
        Assert.Equal(0, new PlayTimeSampler().Sample(100, 135, 36000));
    }

    [Theory]
    [InlineData(90, 6000)]
    [InlineData(105, 2000)]
    [InlineData(500, 401000)]
    [InlineData(110, 6000)]
    public void ClockJumpsOrLongGapsAreNotCounted(long unix, long tick)
    {
        var sample = new PlayTimeSampler();
        sample.Sample(1, 100, 1000);
        Assert.Equal(0, sample.Sample(1, unix, tick));
        Assert.Equal(5, sample.Sample(1, unix + 5, tick + 5000));
    }

    [Fact]
    public void OsProcessStatusCanObserveThisTestWithoutOpeningAGame()
    {
        using var self = Process.GetCurrentProcess();
        using var found = GamePlayTimeMonitor.FindProcess(new[] { self.ProcessName + ".exe" }, self.Id);
        Assert.NotNull(found);
        Assert.Equal(self.Id, found.Id);
        Assert.Null(GamePlayTimeMonitor.FindProcess(new[] { "NoSuchFufuTestProcess_990022.exe" }));
    }

    [Theory]
    [InlineData(0, 2)]
    [InlineData(10, 10)]
    [InlineData(9999, 120)]
    public void TimeoutsAreBounded(int configured, int expected)
    {
        var config = new StandaloneConfig { HttpTimeoutSeconds = configured };
        config.Normalize();
        Assert.Equal(TimeSpan.FromSeconds(expected), config.HttpTimeout);
    }
}
