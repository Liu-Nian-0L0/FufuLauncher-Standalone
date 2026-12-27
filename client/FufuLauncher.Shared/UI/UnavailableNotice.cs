/*
Copyright (c) FufuLauncher Dev Team and standalone contributors.
Licensed under the MIT License.
*/
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace FufuLauncher.Helpers;

internal static class UnavailableNotice
{
    public static InfoBar UnavailablePage(string titleKey, string bodyKey) => new()
    {
        Name = "StandaloneUnavailable",
        IsOpen = true,
        IsClosable = false,
        Title = titleKey.GetLocalized(),
        Message = bodyKey.GetLocalized(),
        Severity = InfoBarSeverity.Informational,
        MaxWidth = 560,
        Margin = new Thickness(24),
        VerticalAlignment = VerticalAlignment.Center,
        HorizontalAlignment = HorizontalAlignment.Center
    };
}
