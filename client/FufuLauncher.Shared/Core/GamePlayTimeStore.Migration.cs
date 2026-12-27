/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Text.Json;
using FufuLauncher.Helpers;

namespace FufuLauncher.Services;

public sealed partial class GamePlayTimeStore
{
    private async Task MigrateLegacyCoreAsync(CancellationToken cancellationToken)
    {
        var path = LegacyPath;
        if (!File.Exists(path)) return;

        LegacyGamePlayTimeConfig? legacy;
        try
        {
            var json = await File.ReadAllTextAsync(path, cancellationToken);
            legacy = JsonSerializer.Deserialize<LegacyGamePlayTimeConfig>(json, JsonOptions);
        }
        catch (Exception ex) when (ex is JsonException or IOException or UnauthorizedAccessException)
        {
            DebugLog.Info("GamePlayTimeStore", $"Legacy config retained: {ex.GetType().Name}");
            return;
        }

        if (legacy?.GamePlayTimeData is not { Count: > 0 } daily || !ValidDailyTotals(daily)) return;

        // Legacy totals have no timestamps. Use the greater of the two totals
        // per day as a floor, never add two potentially overlapping histories.
        lock (_sync)
        {
            if (!daily.Any(kv => kv.Value > _dailyPlayTimeSeconds.GetValueOrDefault(kv.Key))) return;
            RecalculateDailyTotalsLocked(daily);
        }

        // Keep the original cfg even after migration. Re-reading is idempotent.
        await SaveDocumentCoreAsync(BuildDocumentSnapshot(), cancellationToken);
    }
}
