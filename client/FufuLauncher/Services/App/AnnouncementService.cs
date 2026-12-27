/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using FufuLauncher.Constants;
using FufuLauncher.Contracts.Services;
using FufuLauncher.Helpers;

namespace FufuLauncher.Services;

public class AnnouncementService : IAnnouncementService, IDisposable
{
    private readonly AnnouncementClient _client = new();
    private readonly ILocalSettingsService _localSettingsService;
    private readonly SemaphoreSlim _checkGate = new(1, 1);

    public AnnouncementService(ILocalSettingsService localSettingsService)
    {
        _localSettingsService = localSettingsService;
    }

    public void Dispose() => _client.Dispose();

    public Task<string?> GetCurrentAnnouncementUrlAsync()
    {
        var config = StandaloneConfig.Current;
        return config.Announcements && !App.ShutdownToken.IsCancellationRequested
            ? _client.ReadAsync(config.ServerBaseUrl, config.HttpTimeoutSeconds, App.ShutdownToken)
            : Task.FromResult<string?>(null);
    }

    public async Task<string?> CheckForNewAnnouncementAsync()
    {
        await _checkGate.WaitAsync();
        try
        {
            var remoteUrl = await GetCurrentAnnouncementUrlAsync();

            if (string.IsNullOrEmpty(remoteUrl))
            {
                return null;
            }

            string localUrl = string.Empty;
            var cachedUrlObj =
                await _localSettingsService.ReadSettingAsync(LocalSettingsService.LastAnnouncementUrlKey);
            if (cachedUrlObj is string cachedUrl)
            {
                localUrl = cachedUrl;
            }

            if (string.Equals(remoteUrl, localUrl, StringComparison.OrdinalIgnoreCase))
            {
                return null;
            }

            if (await ShouldSuppressDuringGameAsync())
            {
                return null;
            }

            await _localSettingsService.SaveSettingAsync(LocalSettingsService.LastAnnouncementUrlKey, remoteUrl);
            return remoteUrl;
        }
        catch (Exception ex)
        {
            DebugLog.Info("AnnouncementService",
                $"[AnnouncementService] Error in announcement update check: {ex.Message}");
            return null;
        }
        finally
        {
            _checkGate.Release();
        }
    }

    private async Task<bool> ShouldSuppressDuringGameAsync()
    {
        try
        {
            var settingObj =
                await _localSettingsService.ReadSettingAsync(LocalSettingsService.SuppressAnnouncementInGameKey);
            bool isEnabled = settingObj == null || Convert.ToBoolean(settingObj);

            if (!isEnabled)
            {
                return false;
            }

            return await GameProcessHelper.IsGameRunningAsync();
        }
        catch (Exception ex)
        {
            DebugLog.Info("AnnouncementService",
                $"[AnnouncementService] Error checking game running state: {ex.Message}");
            return false;
        }
    }
}