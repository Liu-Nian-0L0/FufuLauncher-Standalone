/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using FufuLauncher.Contracts.Services;
using FufuLauncher.Helpers;

namespace FufuLauncher.Services
{
    public static class TelemetryOptIn
    {
        public const string ConfirmedKey = LocalSettingsService.IsTelemetryOptInConfirmedKey;

        // Telemetry was not migrated to the standalone backend. Every read is
        // forced off, even if an older settings database opted in.
        public static Task<bool> ResolveEnabledAsync(ILocalSettingsService settings)
        {
            return Task.FromResult(false);
        }

        // Keep the existing settings UI functional without ever enabling upload.
        public static async Task SaveUserChoiceAsync(ILocalSettingsService settings, bool enabled)
        {
            try
            {
                await settings.TrySaveSettingAsync(LocalSettingsService.IsTelemetryEnabledKey, false);
                await settings.TrySaveSettingAsync(ConfirmedKey, false);
            }
            catch (Exception ex)
            {
                DebugLog.Info("TelemetryOptIn", $"[Telemetry] Failed to persist disabled choice: {ex.Message}");
            }
        }
    }
}
