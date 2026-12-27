using FufuLauncher.Helpers;
using Xunit;

namespace FufuLauncher.Tests;

public sealed class ProfileStartupTests
{
    [Fact]
    public void FirstStartAndRestartDoNotTruncateUserFiles()
    {
        var root = Directory.CreateTempSubdirectory("fufu-start-");
        try
        {
            string settings = Path.Combine(root.FullName, "Settings");
            void Prepare() => ProfileStartup.RequireWritableDirectory(settings);
            Assert.True(ProfileStartup.TryPrepare(Prepare, out string message));
            Assert.Empty(message);
            Assert.Empty(Directory.GetFileSystemEntries(settings));
            string preexisting = Path.Combine(settings, $".write_test_{Environment.ProcessId}.tmp");
            File.WriteAllText(preexisting, "unchanged");
            Assert.True(ProfileStartup.TryPrepare(Prepare, out _));
            Assert.Equal("unchanged", File.ReadAllText(preexisting));
            Assert.Single(Directory.GetFileSystemEntries(settings));
        }
        finally { root.Delete(recursive: true); }
    }

    [Fact]
    public void AccessDeniedReportsTheWindowsCodeWithoutExposingThePath()
    {
        Assert.False(ProfileStartup.TryPrepare(
            () => throw new UnauthorizedAccessException("private-profile-path"), out string message));
        Assert.Contains("0x80070005", message);
        Assert.DoesNotContain("private-profile-path", message);
    }

    [Fact]
    public void FileBlockingSettingsIsPreserved()
    {
        var root = Directory.CreateTempSubdirectory("fufu-start-");
        try
        {
            var path = Path.Combine(root.FullName, "Settings");
            File.WriteAllText(path, "keep");
            Assert.False(ProfileStartup.TryPrepare(() => ProfileStartup.RequireWritableDirectory(path), out var error));
            Assert.Contains("0x", error);
            Assert.Equal("keep", File.ReadAllText(path));
        }
        finally { root.Delete(recursive: true); }
    }

    [Fact]
    public void UnexpectedCodeErrorsAreNotReportedAsProfileFailures()
    {
        Assert.Throws<InvalidOperationException>(() =>
            ProfileStartup.TryPrepare(() => throw new InvalidOperationException(), out _));
    }
}
