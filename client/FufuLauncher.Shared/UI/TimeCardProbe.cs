/*
MIT License. Compiled only into opt-in WinUI test builds.
*/
using System.Runtime.InteropServices.WindowsRuntime;
using FufuLauncher.Helpers;
using FufuLauncher.Models;
using FufuLauncher.Services;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Graphics.Imaging;

namespace FufuLauncher;

public sealed partial class MainWindow
{
    private static void Verify(bool ok, string what)
    {
        if (!ok) throw new InvalidOperationException(what);
    }

    private static void Report(string text) => File.AppendAllText(Path.Combine(AppPaths.RootDir, "ui.log"),
        $"{DateTimeOffset.Now:HH:mm:ss.fff} {text}\n");

    private async Task Picture(UIElement target, string name)
    {
        var bitmap = new RenderTargetBitmap();
        await bitmap.RenderAsync(target);
        var pixels = await bitmap.GetPixelsAsync();
        using var file = File.Create(Path.Combine(AppPaths.RootDir, name + ".png"));
        using var stream = file.AsRandomAccessStream();
        var encoder = await BitmapEncoder.CreateAsync(BitmapEncoder.PngEncoderId, stream);
        encoder.SetPixelData(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Premultiplied, (uint)bitmap.PixelWidth,
            (uint)bitmap.PixelHeight, 96, 96, pixels.ToArray());
        // The visual tree also contains flyouts outside the window. Encode its visible client area only.
        var scale = target.XamlRoot.RasterizationScale;
        var size = target.XamlRoot.Size;
        var width = Math.Min((uint)bitmap.PixelWidth, (uint)Math.Round(size.Width * scale));
        var height = Math.Min((uint)bitmap.PixelHeight, (uint)Math.Round(size.Height * scale));
        if (width == 0 || height == 0) throw new InvalidOperationException("No window bounds: " + name);
        // RenderTargetBitmap starts at the top of the background's negative margin, above the client area.
        var top = ReferenceEquals(target, Content)
            ? Math.Min((uint)bitmap.PixelHeight - height, (uint)Math.Round(Math.Max(0, -GlobalBackgroundImage.Margin.Top) * scale))
            : 0u;
        encoder.BitmapTransform.Bounds = new BitmapBounds { X = 0, Y = top, Width = width, Height = height };
        await encoder.FlushAsync();
        Report($"render {name} {width}x{height}");
    }

    private async Task ProbeTimeCard(Views.PlayTimeCard card, GamePlayTimeStore store, string mode)
    {
        var vm = card.Controller;
        var stats = vm.PlayTimeStats;
        var combo = (ComboBox)card.FindName("PlayTimeFilter");
        var from = (CalendarDatePicker)card.FindName("PlayTimeFrom");
        var to = (CalendarDatePicker)card.FindName("PlayTimeTo");
        var list = (ListView)card.FindName("PlayTimeList");
        var total = (TextBlock)card.FindName("PlayTimeTotal");
        Verify(combo.SelectedIndex == 0 && combo.ActualWidth > 0 && total.ActualHeight > 0, "All-time default");
        var daily = store.GetDailyPlayTimeSnapshot();
        if (mode == "corrupt")
            Verify(vm.HasPlayTimeWarning && daily.Count == 0, "Corrupt profile did not warn");
        if (mode == "recovered")
            Verify(vm.HasPlayTimeWarning && store.RecoveredFromBackup && daily.Count > 0, "Missing backup warning");
        if (mode == "empty") Verify(daily.Count == 0 && !vm.HasPlayTimeWarning, "Empty profile failed");
        if (mode == "full") Verify(daily.Count > 0, "Missing history fixture");

        void VisibleTotal(string label, DateTime? begin = null, DateTime? end = null)
        {
            var expected = daily.Where(kv =>
            {
                var day = DateTime.ParseExact(kv.Key, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture);
                return day >= (begin ?? DateTime.MinValue) && day <= (end ?? DateTime.Today);
            }).ToArray();
            var seconds = expected.Sum(kv => kv.Value);
            Verify(stats.TotalSeconds == seconds && list.Items.Count == expected.Length, label + " data mismatch");
            Verify(total.Text == GamePlayTimeStats.FormatDuration(seconds), label + " total binding");
            Verify(((TextBlock)card.FindName("PlayTimeAverage")).Text == stats.AverageHoursFormatted, "average binding");
            Verify(((TextBlock)card.FindName("PlayTimeSince")).Text == stats.FirstRecordText, "first date binding");
            Report($"filter {label} days={expected.Length} seconds={seconds} total={total.Text} warning={vm.HasPlayTimeWarning}");
        }

        VisibleTotal("all");
        await Picture(Content, "All");
        combo.SelectedIndex = 1;
        await Task.Delay(240);
        VisibleTotal("week", DateTime.Today.AddDays(-6));
        await Picture(Content, "Week");
        combo.SelectedIndex = 2;
        await Task.Delay(240);
        VisibleTotal("month", DateTime.Today.AddDays(-29));
        await Picture(Content, "Month");
        combo.SelectedIndex = 3;
        var first = stats.FirstRecordedDay?.ToDateTime(TimeOnly.MinValue) ?? DateTime.Today.AddDays(-100);
        from.Date = first;
        to.Date = first;
        await Task.Delay(300);
        VisibleTotal("custom-day", first, first);
        Verify(from.ActualWidth > 0 && to.ActualWidth > 0, "No date inputs");
        await Picture(Content, "Custom");
        from.Date = DateTime.Today;
        to.Date = DateTime.Today.AddDays(-1);
        await Task.Delay(100);
        Verify(((TextBlock)card.FindName("PlayTimeDateError")).Visibility == Visibility.Visible &&
            ((Grid)card.FindName("PlayTimeSummary")).Visibility == Visibility.Collapsed, "Reverse range");
        from.Date = null;
        await Task.Delay(100);
        Verify(((TextBlock)card.FindName("PlayTimeDateError")).Visibility == Visibility.Visible, "Missing date");
        combo.SelectedIndex = 0;
        await Task.Delay(180);
        VisibleTotal("reset");
        Verify(((Grid)card.FindName("PlayTimeSummary")).Visibility == Visibility.Visible, "Summary not restored");
    }

}
