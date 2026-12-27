/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace FufuLauncher.Views;

// Keep the original header, card, toolbar, animations and empty state. There is
// no catalog on the standalone server, so no network view model is resolved.
public sealed partial class PluginStorePage : Page
{
    public PluginStorePage() => InitializeComponent();

    private void Page_Loaded(object sender, RoutedEventArgs e) => EntranceStoryboard.Begin();

    private void OnContentScrollViewerSizeChanged(object sender, SizeChangedEventArgs e)
    {
        var horizontalMargin = ContentPanel.Margin.Left + ContentPanel.Margin.Right;
        var available = e.NewSize.Width - horizontalMargin;

        ContentPanel.Width = Math.Max(320, Math.Min(ContentPanel.MaxWidth, available));
    }
}
