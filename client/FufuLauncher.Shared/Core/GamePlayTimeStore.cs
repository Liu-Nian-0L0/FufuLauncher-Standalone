/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Text;
using System.Text.Json;
using FufuLauncher.Helpers;
using FufuLauncher.Models;

namespace FufuLauncher.Services;

public sealed partial class GamePlayTimeStore
{
    public const int CurrentSchemaVersion = 2;
    public const string StorageIdentifier = "fufu.game-play-time";

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        PropertyNameCaseInsensitive = true
    };

    private readonly object _sync = new();
    private readonly SemaphoreSlim _writeLock = new(1, 1);
    private readonly Dictionary<string, long> _dailyPlayTimeSeconds = new(StringComparer.Ordinal);
    private readonly Dictionary<string, long> _legacyDailySeconds = new(StringComparer.Ordinal);
    private readonly List<PlayTimeSegment> _segments = new();
    private string? _lastPlayDate;
    private readonly string? _dataDir;
    private string StoragePath => _dataDir is null ? AppPaths.GamePlayTimeFile : Path.Combine(_dataDir, "game_play_time.json");
    private string LegacyPath => _dataDir is null ? AppPaths.LegacyFufuConfigFile : Path.Combine(_dataDir, "FufuConfig.cfg");
    public bool RecoveredFromBackup { get; private set; }
    private bool _replacingCorruptFile;

    public GamePlayTimeStore() { }
    internal GamePlayTimeStore(string dataDir) => _dataDir = dataDir;
    private bool _isLoaded;

    public event EventHandler? PlayTimeChanged;

    public IReadOnlyDictionary<string, long> GetDailyPlayTimeSnapshot()
    {
        lock (_sync)
        {
            return new Dictionary<string, long>(_dailyPlayTimeSeconds, StringComparer.Ordinal);
        }
    }

    public async Task EnsureInitializedAsync(CancellationToken cancellationToken = default)
    {
        lock (_sync)
        {
            if (_isLoaded) return;
        }

        await _writeLock.WaitAsync(cancellationToken);
        try
        {
            lock (_sync)
            {
                if (_isLoaded) return;
            }

            await LoadCoreAsync(cancellationToken);
        }
        finally
        {
            _writeLock.Release();
        }
    }

    public async Task<PlayTimeLocalSummary> GetSummaryAsync(CancellationToken cancellationToken = default)
    {
        await EnsureInitializedAsync(cancellationToken);
        lock (_sync)
        {
            var segSeconds = SumSegmentSeconds(_segments);
            var totalSeconds = _dailyPlayTimeSeconds.Values.Sum();
            var legacySeconds = _legacyDailySeconds.Values.Sum();
            var activeDays = _dailyPlayTimeSeconds.Count(kv => kv.Value > 0);
            return new PlayTimeLocalSummary
            {
                TotalDays = activeDays,
                TotalSeconds = totalSeconds,
                SegmentCount = _segments.Count,
                SegmentedSeconds = segSeconds,
                LegacySeconds = legacySeconds
            };
        }
    }

    public async Task LoadAsync(CancellationToken cancellationToken = default)
    {
        await _writeLock.WaitAsync(cancellationToken);
        try
        {
            await LoadCoreAsync(cancellationToken);
        }
        finally
        {
            _writeLock.Release();
        }

        PlayTimeChanged?.Invoke(this, EventArgs.Empty);
    }

    private async Task LoadCoreAsync(CancellationToken cancellationToken)
    {
        // Revoking the previous successful read is important after an explicit reload.
        // A failed reload must never leave SaveAsync authorized to replace the file.
        lock (_sync) _isLoaded = false;
        var path = StoragePath;
        var backup = path + ".bak";
        var pending = path + ".tmp";
        var hasPrimary = File.Exists(path);
        var loaded = hasPrimary && await TryLoadAsync(path, cancellationToken);
        _replacingCorruptFile = false;
        RecoveredFromBackup = false;

        if (!loaded)
        {
            // IO failures and unknown schema versions propagate. Never start
            // writing an empty document over a locked or newer data file.
            var hasBackup = File.Exists(backup);
            var hasPending = File.Exists(pending);
            var usable = hasBackup && await TryLoadAsync(backup, cancellationToken);
            if (!usable && hasPending && await TryLoadAsync(pending, cancellationToken))
            {
                // Keep the recovered snapshot before the next save reuses the staging name.
                if (hasBackup) File.Copy(backup, $"{path}.corrupt.{Guid.NewGuid():N}.bak");
                File.Copy(pending, backup, overwrite: hasBackup);
                usable = true;
            }
            if (usable)
            {
                if (hasPrimary)
                {
                    File.Copy(path, $"{path}.corrupt.{Guid.NewGuid():N}.bak");
                    _replacingCorruptFile = true;
                }
                RecoveredFromBackup = true;
            }
            else if (hasPrimary || hasBackup || hasPending)
            {
                throw new InvalidDataException("No readable play time snapshot; original files retained.");
            }
        }

        await MigrateLegacyCoreAsync(cancellationToken);
        lock (_sync) _isLoaded = true;
    }

    public void AddPlayTime(DateTime localDate, long secondsToAdd)
    {
        if (secondsToAdd <= 0) return;

        var endUnix = ToDateTimeOffset(localDate).ToUnixTimeSeconds();
        if (endUnix < secondsToAdd) return;
        var startUnix = endUnix - secondsToAdd;

        lock (_sync)
        {
            // Half-open UTC intervals. Only extend the tail if the interval
            // really touches it. A gap, even a short one, is not play time.
            if (_segments.Count > 0 && startUnix >= _segments[^1].Start && startUnix <= _segments[^1].End)
            {
                if (endUnix <= _segments[^1].End) return;
                _segments[^1].End = endUnix;
            }
            else
            {
                var outOfOrder = _segments.Count > 0 && startUnix < _segments[^1].End;
                _segments.Add(new PlayTimeSegment { Start = startUnix, End = endUnix });
                if (outOfOrder) ReplaceSegmentsNormalizedLocked(_segments);
            }

            RecalculateDailyTotalsLocked(beforeDailyFloor: null);
        }
    }

    public async Task SaveAsync(CancellationToken cancellationToken = default)
    {
        await _writeLock.WaitAsync(cancellationToken);
        try
        {
            if (!IsLoadedFlag()) throw new InvalidOperationException("Load play time before saving.");
            var document = BuildDocumentSnapshot();
            await SaveDocumentCoreAsync(document, cancellationToken);
        }
        finally
        {
            _writeLock.Release();
        }
    }

    private GamePlayTimeDocument BuildDocumentSnapshot()
    {
        lock (_sync)
        {
            return new GamePlayTimeDocument
            {
                SchemaVersion = CurrentSchemaVersion,
                StorageKey = StorageIdentifier,
                LastPlayDate = _lastPlayDate,
                UpdatedAt = DateTimeOffset.Now,
                DailyPlayTimeSeconds = new Dictionary<string, long>(_dailyPlayTimeSeconds, StringComparer.Ordinal),
                LegacyDailySeconds = new Dictionary<string, long>(_legacyDailySeconds, StringComparer.Ordinal),
                Segments = _segments.Select(s => new PlayTimeSegment { Start = s.Start, End = s.End }).ToList()
            };
        }
    }

    private async Task SaveDocumentCoreAsync(GamePlayTimeDocument document, CancellationToken cancellationToken)
    {
        var json = JsonSerializer.Serialize(document, JsonOptions);
        await WriteAtomicallyAsync(StoragePath, json, cancellationToken);
    }

    private bool IsLoadedFlag()
    {
        lock (_sync)
        {
            return _isLoaded;
        }
    }

    private async Task<bool> TryLoadAsync(string path, CancellationToken cancellationToken)
    {
        try
        {
            var json = await File.ReadAllTextAsync(path, cancellationToken);
            var document = JsonSerializer.Deserialize<GamePlayTimeDocument>(json, JsonOptions);
            if (document == null) return false;
            if (document.SchemaVersion is < 0 or > CurrentSchemaVersion ||
                (!string.IsNullOrEmpty(document.StorageKey) && document.StorageKey != StorageIdentifier))
                throw new NotSupportedException("Unknown play time file. It will not be overwritten.");

            if (document.DailyPlayTimeSeconds == null ||
                (document.DailyPlayTimeSeconds.Count == 0 && document.Segments is not { Count: > 0 }
                    && document.LegacyDailySeconds is not { Count: > 0 } && document.StorageKey != StorageIdentifier) ||
                document.Segments?.Any(s => s == null || !IsValidSegment(s)) == true ||
                !ValidDailyTotals(document.DailyPlayTimeSeconds) ||
                (document.LegacyDailySeconds != null && !ValidDailyTotals(document.LegacyDailySeconds)))
                return false;

            var dailySeconds = document.DailyPlayTimeSeconds;
            lock (_sync)
            {
                _dailyPlayTimeSeconds.Clear();
                _legacyDailySeconds.Clear();
                _segments.Clear();

                if (document.Segments != null)
                {
                    ReplaceSegmentsNormalizedLocked(document.Segments);
                }

                var segDaily = ComputeSegmentDailySeconds(_segments);
                if (document.LegacyDailySeconds != null)
                {
                    foreach (var entry in document.LegacyDailySeconds)
                    {
                        if (!IsValidDateKey(entry.Key) || entry.Value <= 0) continue;
                        _legacyDailySeconds[entry.Key] = entry.Value;
                    }
                }

                var loadedDaily = new Dictionary<string, long>(StringComparer.Ordinal);
                if (dailySeconds != null)
                {
                    foreach (var entry in dailySeconds)
                    {
                        if (!IsValidDateKey(entry.Key) || entry.Value < 0) continue;
                        loadedDaily[entry.Key] = entry.Value;

                        var segCovered = segDaily.GetValueOrDefault(entry.Key);
                        if (entry.Value > segCovered && document.LegacyDailySeconds == null)
                        {
                            _legacyDailySeconds[entry.Key] = Math.Max(
                                _legacyDailySeconds.GetValueOrDefault(entry.Key),
                                entry.Value - segCovered);
                        }
                    }
                }

                // V2 already stores both components. The daily cache may have
                // been computed in a different time zone, so do not sum it twice.
                var represented = _legacyDailySeconds.Values.Sum() + SumSegmentSeconds(_segments);
                RecalculateDailyTotalsLocked(loadedDaily.Values.Sum() > represented ? loadedDaily : null);
            }

            return true;
        }
        catch (JsonException ex)
        {
            DebugLog.Info("GamePlayTimeStore",
                $"Failed to load {Path.GetFileName(path)}: {ex.Message}");
            return false;
        }
    }

    // Guard sums and TimeSpan conversion against corrupt counters. This is
    // deliberately above even an unusually long local day after a clock change.
    private static bool ValidDailyTotals(Dictionary<string, long> totals) =>
        totals.All(kv => IsValidDateKey(kv.Key) && kv.Value is >= 0 and <= 172800);

    private async Task WriteAtomicallyAsync(string path, string json,
        CancellationToken cancellationToken)
    {
        var directory = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);

        var tempPath = path + ".tmp";
        await File.WriteAllTextAsync(tempPath, json, Encoding.UTF8, cancellationToken);
        cancellationToken.ThrowIfCancellationRequested();
        if (File.Exists(path) && !_replacingCorruptFile)
            File.Replace(tempPath, path, path + ".bak");
        else
            File.Move(tempPath, path, overwrite: true);
        _replacingCorruptFile = false;
    }
}

internal sealed class GamePlayTimeDocument
{
    public int SchemaVersion
    {
        get;
        set;
    }

    public string StorageKey
    {
        get;
        set;
    } = string.Empty;

    public string? LastPlayDate
    {
        get;
        set;
    }

    public DateTimeOffset UpdatedAt
    {
        get;
        set;
    }

    public Dictionary<string, long> DailyPlayTimeSeconds
    {
        get;
        set;
    } = new();

    public Dictionary<string, long>? LegacyDailySeconds
    {
        get;
        set;
    }

    public List<PlayTimeSegment>? Segments
    {
        get;
        set;
    }
}

internal sealed class LegacyGamePlayTimeConfig
{
    public Dictionary<string, long>? GamePlayTimeData
    {
        get;
        set;
    }

    public string? LastPlayDate
    {
        get;
        set;
    }
}