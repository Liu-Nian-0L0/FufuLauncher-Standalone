/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using CommunityToolkit.Mvvm.ComponentModel;
using FufuLauncher.Models;
using FufuLauncher.Helpers;
using FufuLauncher.Services;

namespace FufuLauncher.ViewModels;

public partial class PlayTimeController : ObservableObject
{
    private readonly GamePlayTimeStore _playTimeStore;
    private readonly CancellationTokenSource _stop = new();
    private Task? _monitorTask;
    private PlayTimeRange _range;
    private DateOnly? _from;
    private DateOnly? _to;

    public GamePlayTimeStats PlayTimeStats { get; } = new();
    private bool _isGameRunning;
    private string _playTimeWarning = string.Empty;
    public bool IsGameRunning
    {
        get => _isGameRunning;
        private set => SetProperty(ref _isGameRunning, value);
    }
    public string PlayTimeWarning
    {
        get => _playTimeWarning;
        private set
        {
            if (SetProperty(ref _playTimeWarning, value)) OnPropertyChanged(nameof(HasPlayTimeWarning));
        }
    }
    public bool HasPlayTimeWarning => !string.IsNullOrEmpty(PlayTimeWarning);

    public PlayTimeController(GamePlayTimeStore playTimeStore)
    {
        _playTimeStore = playTimeStore;
    }

    // Called when the main window is ready, even if AccountPage is never opened.
    public void StartMonitoring()
    {
        if (_monitorTask != null) return;
        _playTimeStore.PlayTimeChanged += OnPlayTimeStoreChanged;
        _monitorTask = Task.Run(() => MonitorAsync(_stop.Token));
    }

    public void SetPlayTimeRange(PlayTimeRange range, DateOnly? from = null, DateOnly? to = null)
    {
        _range = range;
        _from = from;
        _to = to;
        RefreshStats();
    }

    private void RefreshStats() => PlayTimeStats.Refresh(_playTimeStore.GetDailyPlayTimeSnapshot(),
        _range, DateOnly.FromDateTime(DateTime.Today), _from, _to);

    private void OnPlayTimeStoreChanged(object? sender, EventArgs e) =>
        App.MainWindow?.DispatcherQueue.TryEnqueue(RefreshStats);

    public async Task CleanupAsync()
    {
        _playTimeStore.PlayTimeChanged -= OnPlayTimeStoreChanged;
        if (_monitorTask == null || _stop.IsCancellationRequested) return;
        _stop.Cancel();
        try
        {
            await _monitorTask.WaitAsync(TimeSpan.FromSeconds(3));
        }
        catch (TimeoutException) { DebugLog.Warn("PlayTime", "Final flush timed out."); }
        finally { _stop.Dispose(); }
    }

    private async Task MonitorAsync(CancellationToken token)
    {
        try
        {
            await _playTimeStore.EnsureInitializedAsync(token);
        }
        catch (OperationCanceledException) when (token.IsCancellationRequested) { return; }
        catch (Exception ex)
        {
            DebugLog.Warn("PlayTime", $"Read failed: {ex.GetType().Name}");
            App.MainWindow?.DispatcherQueue.TryEnqueue(() => PlayTimeWarning = "PlayTime_ReadError".GetLocalized());
            return;
        }

        using var monitor = new GamePlayTimeMonitor();
        var dirty = false;
        DateTime? lastDay = null;
        bool? running = null;
        string? lastWarning = null;
        while (true)
        {
            var closing = token.IsCancellationRequested;
            var changed = false;
            var warning = _playTimeStore.RecoveredFromBackup ? "PlayTime_Recovered" : string.Empty;
            try
            {
                changed = await monitor.PollAsync(_playTimeStore);
                dirty |= changed;
            }
            catch (Exception ex)
            {
                DebugLog.Warn("PlayTime", $"Process status unavailable: {ex.GetType().Name}");
                warning = "PlayTime_ProcessError";
            }

            if (dirty)
            {
                try
                {
                    // A normal exit cancels the wait, never an in-flight atomic save.
                    await _playTimeStore.SaveAsync();
                    dirty = false;
                }
                catch (Exception ex)
                {
                    DebugLog.Warn("PlayTime", $"Save failed: {ex.GetType().Name}");
                    warning = "PlayTime_WriteError";
                }
            }

            if (closing) break;
            var today = DateTime.Today;
            var isRunning = monitor.IsRunning;
            if (changed || running != isRunning || lastDay != today || warning != lastWarning)
            {
                lastDay = today;
                running = isRunning;
                lastWarning = warning;
                App.MainWindow?.DispatcherQueue.TryEnqueue(() =>
                {
                    IsGameRunning = isRunning;
                    PlayTimeWarning = warning.Length == 0 ? string.Empty : warning.GetLocalized();
                    RefreshStats();
                });
            }

            try { await Task.Delay(TimeSpan.FromSeconds(PlayTimeSampler.PollSeconds), token); }
            catch (OperationCanceledException) when (token.IsCancellationRequested) { }
        }
    }

}
