/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Globalization;
using System.Runtime.InteropServices;
using System.Security;

namespace FufuLauncher.Helpers;

internal static class ProfileStartup
{
    // This runs before the XAML dispatcher. A storage error must not escape a WinRT callback.
    internal static bool TryPrepare(Action prepare, out string error)
    {
        try
        {
            prepare();
            error = string.Empty;
            return true;
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException or SecurityException)
        {
            bool chinese = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh";
            bool denied = ex is UnauthorizedAccessException or SecurityException;
            string reason = chinese
                ? (denied ? "无法写入启动器的用户目录。Windows 拒绝了访问。" : "启动器无法创建或使用设置、数据或缓存目录。")
                : (denied ? "Windows denied access to the launcher profile." : "Unable to prepare the settings, data or cache folder.");
            string hint = chinese
                ? "请检查用户目录的写入权限和磁盘空间。如果程序位于受限制的目录，请将完整的已验证安装包解压到当前用户的普通本地文件夹，再启动。请保留原有数据。"
                : "Check write permissions and free space. If the app is in a restricted folder, extract the complete verified package to a normal folder in your user profile and start it there. Keep your existing data.";
            error = $"{reason}\n\n{hint}\n\n0x{ex.HResult:X8}";
            return false;
        }
    }

    internal static void RequireWritableDirectory(string directory)
    {
        Directory.CreateDirectory(directory);
        // Never truncate or delete an existing file, even after a PID is reused.
        var path = Path.Combine(directory, $".fufu-check-{Guid.NewGuid():N}.tmp");
        using var probe = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None,
            1, FileOptions.DeleteOnClose);
        probe.WriteByte(1);
    }

    internal static void ShowFailure(string error)
        => MessageBoxW(IntPtr.Zero, error, "FufuLauncher", 0x10);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int MessageBoxW(IntPtr window, string text, string caption, uint type);
}
