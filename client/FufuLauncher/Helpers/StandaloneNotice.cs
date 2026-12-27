/*
Copyright (c) FufuLauncher Dev Team and standalone contributors.
Licensed under the MIT License.
*/

using CommunityToolkit.Mvvm.Messaging;
using FufuLauncher.Messages;
using FufuLauncher.Constants;

namespace FufuLauncher.Helpers;

/// <summary>
/// Explains features that intentionally have no server-side replacement in the
/// standalone build. A disabled feature must say so instead of silently failing.
/// </summary>
internal static class StandaloneNotice
{
    // Never run a nested Win32 message loop in XAML events (notably Loaded).
    public static void Show(string feature, string explanation)
    {
        App.MainWindow?.DispatcherQueue.TryEnqueue(() =>
            WeakReferenceMessenger.Default.Send(new NotificationMessage(
                $"{feature}在当前独立版中已停用", explanation, NotificationType.Information, 8000)));
    }

    public static bool Require(bool enabled, string feature, string explanation)
    {
        if (enabled)
            return true;

        Show(feature, explanation);
        return false;
    }

    public static bool RequireUpdateFeed()
    {
        return Require(StandaloneConfig.Current.UpdateFeed, "启动器在线更新",
            "原更新器依赖原开发者的版本清单、CDN 与 GitHub 发布仓库；这些资源已不可用。"
            + "当前版本请从自有服务器或项目归档获取新安装包后覆盖安装。");
    }
}
