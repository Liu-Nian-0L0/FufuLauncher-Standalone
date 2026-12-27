/*
Copyright (c) FufuLauncher Dev Team and standalone contributors.
Licensed under the MIT License.
*/

using System.ComponentModel;
using System.Diagnostics;
using FufuLauncher.Helpers;

namespace FufuLauncher.Services;

/// <summary>Count only observed intervals. Never backfill time before launch or across a suspension.</summary>
internal sealed class PlayTimeSampler
{
    public const int PollSeconds = 5;
    private int? _previousId;
    private long _previousUnix;
    private long _previousTicks;

    public int Sample(int? processId, long unixSeconds, long monotonicMs, long? previousExitUnix = null)
    {
        var elapsed = unixSeconds - _previousUnix;
        var monotonic = monotonicMs - _previousTicks;
        var sameProcess = processId == _previousId;
        var seconds = 0;
        if (_previousId != null && elapsed > 0 && elapsed <= PollSeconds * 3 && monotonic > 0
            && Math.Abs(elapsed * 1000 - monotonic) <= 1500)
        {
            var end = sameProcess ? unixSeconds : previousExitUnix;
            if (end.HasValue && end > _previousUnix && end <= unixSeconds)
                seconds = (int)(end.Value - _previousUnix);
        }
        _previousId = processId;
        _previousUnix = unixSeconds;
        _previousTicks = monotonicMs;
        return seconds;
    }
}

/// <summary>Ordinary OS process status only. Own at most one process handle, even for multiple clients.</summary>
internal sealed class GamePlayTimeMonitor : IDisposable
{
    private readonly PlayTimeSampler _sampler = new();
    private Process? _process;
    public bool IsRunning => _process != null;

    public async Task<bool> PollAsync(GamePlayTimeStore store)
    {
        long? exit = null;
        if (_process != null)
        {
            try
            {
                if (_process.HasExited)
                {
                    exit = new DateTimeOffset(_process.ExitTime).ToUnixTimeSeconds();
                    Dispose();
                }
            }
            catch (Win32Exception)
            {
                // Some elevated processes deny HasExited. Recheck their PID by name.
                var previous = _process.Id;
                Dispose();
                _process = FindProcess(await GameExeManager.GetExeNamesAsync(), previous);
            }
            catch (InvalidOperationException) { Dispose(); }
        }

        _process ??= FindProcess(await GameExeManager.GetExeNamesAsync());
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var id = _process?.Id;
        var seconds = _sampler.Sample(id, now, Environment.TickCount64, exit);
        if (seconds == 0) return false;
        store.AddPlayTime(DateTimeOffset.FromUnixTimeSeconds(exit ?? now).UtcDateTime, seconds);
        return true;
    }

    internal static Process? FindProcess(IEnumerable<string> executableNames, int? wantedId = null)
    {
        foreach (var executable in executableNames)
        {
            var name = Path.GetFileNameWithoutExtension(executable);
            if (string.IsNullOrWhiteSpace(name)) continue;
            var matches = Process.GetProcessesByName(name);
            Process? selected = null;
            foreach (var process in matches)
            {
                if (selected == null && (!wantedId.HasValue || process.Id == wantedId.Value)
                    && GameProcessHelper.IsProcessAlive(() => process.HasExited))
                    selected = process;
                else
                    process.Dispose();
            }
            if (selected != null) return selected;
        }
        return null;
    }

    public void Dispose()
    {
        _process?.Dispose();
        _process = null;
    }
}
