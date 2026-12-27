using FufuLauncher.Constants;
using FufuLauncher.Services;
using Xunit;

namespace FufuLauncher.Tests;

public class MaintenanceRegressionTests
{
    [Fact]
    public void StaleConfigCannotEnableAnUnimplementedStore()
    {
        var config = new StandaloneConfig { PluginStore = true, Telemetry = true };
        config.Normalize();
        Assert.False(config.PluginStore);
        Assert.False(config.Telemetry);
    }

    [Fact]
    public void InvalidServerWarningDoesNotEchoCredentials()
    {
        var config = new StandaloneConfig { ServerBaseUrl = "https://demo:sample@invalid.example/api?password=sample" };
        config.Normalize();
        Assert.Equal(StandaloneConfig.DefaultServerBaseUrl, config.ServerBaseUrl);
        Assert.NotNull(config.LoadWarning);
        Assert.DoesNotContain("sample", config.LoadWarning);
    }

    [Fact]
    public void RepeatedAndOverlappingSamplesContributeOnlyTheirUnion()
    {
        var store = new GamePlayTimeStore();
        var end = new DateTime(2026, 7, 1, 12, 0, 0, DateTimeKind.Local);
        store.AddPlayTime(end, 20);
        store.AddPlayTime(end, 20);
        store.AddPlayTime(end.AddSeconds(10), 20);
        Assert.Equal(30L, store.GetDailyPlayTimeSnapshot().Values.Sum());
    }

    [Fact]
    public void SmallGapAcrossMidnightStaysOnCorrectDays()
    {
        var store = new GamePlayTimeStore();
        var midnight = new DateTime(2026, 12, 1, 0, 0, 0, DateTimeKind.Local);
        store.AddPlayTime(midnight.AddSeconds(-8), 10);
        store.AddPlayTime(midnight.AddSeconds(12), 10);
        var days = store.GetDailyPlayTimeSnapshot();
        Assert.Equal(10L, days["2026-11-30"]);
        Assert.Equal(10L, days["2026-12-01"]);
    }
}
