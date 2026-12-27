using System.Reflection;
using FufuLauncher.Helpers;
using Xunit;

namespace FufuLauncher.Tests;

public sealed class ProfileSafetyTests : IDisposable
{
    private readonly string _root = Directory.CreateTempSubdirectory("fufu-profile-").FullName;
    public void Dispose() => Directory.Delete(_root, recursive: true);

    [Fact]
    public void DestinationCannotOverlapTheProfileOrContainAnotherHistory()
    {
        var a = Directory.CreateDirectory(Path.Combine(_root, "data")).FullName;
        var b = Directory.CreateDirectory(Path.Combine(_root, "cache")).FullName;
        var dest = Directory.CreateDirectory(Path.Combine(_root, "new")).FullName;
        AppPaths.CheckNewProfileDirectory(dest, a, b);
        File.WriteAllText(Path.Combine(dest, "game_play_time.json"), "retained");
        Assert.Throws<IOException>(() => AppPaths.CheckNewProfileDirectory(dest, a, b));
        Assert.Throws<IOException>(() => AppPaths.CheckNewProfileDirectory(Path.Combine(a, "sub"), a, b));
        Assert.Throws<IOException>(() => AppPaths.CheckNewProfileDirectory(_root, a, b));
        Assert.Equal("retained", File.ReadAllText(Path.Combine(dest, "game_play_time.json")));
    }

    [Fact]
    public void MigrationMustNotDeleteEitherVersionOfACollidingFile()
    {
        var a = Directory.CreateDirectory(Path.Combine(_root, "a")).FullName;
        var b = Directory.CreateDirectory(Path.Combine(_root, "b")).FullName;
        const string name = "game_play_time.json";
        File.WriteAllText(Path.Combine(a, name), "source");
        File.WriteAllText(Path.Combine(b, name), "destination");
        var migrate = typeof(AppPaths).GetMethod("MoveDirectoryContents", BindingFlags.Static | BindingFlags.NonPublic)!;
        var moved = (bool)migrate.Invoke(null, new object[] { a, b })!;
        Assert.True(File.Exists(Path.Combine(a, name)));
        Assert.False(moved);
        Assert.Equal("source", File.ReadAllText(Path.Combine(a, name)));
        Assert.Equal("destination", File.ReadAllText(Path.Combine(b, name)));
    }
}
