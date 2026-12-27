using System.ComponentModel;
using FufuLauncher.Helpers;
using FufuLauncher.Services;
using Xunit;

namespace FufuLauncher.Tests;

public sealed class GameProcessTests
{
    [Fact]
    public void IsProcessAlive_TreatsAccessDeniedWin32ExceptionAsRunning()
    {
        Assert.True(GameProcessHelper.IsProcessAlive(() => throw new Win32Exception(5)));
    }

    [Fact]
    public void IsProcessAlive_HandlesNormalExitAndOtherErrors()
    {
        Assert.True(GameProcessHelper.IsProcessAlive(() => false));
        Assert.False(GameProcessHelper.IsProcessAlive(() => true));
        Assert.False(GameProcessHelper.IsProcessAlive(() => throw new InvalidOperationException()));
        Assert.False(GameProcessHelper.IsProcessAlive(() => throw new Win32Exception(87)));
    }
}
