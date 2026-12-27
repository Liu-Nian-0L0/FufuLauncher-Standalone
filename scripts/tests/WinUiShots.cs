/*
MIT License. This partial is only included in the opt-in WinUI smoke build.
*/
using System.Diagnostics;
using FufuLauncher.Helpers;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;

namespace FufuLauncher;

public sealed partial class MainWindow
{
    private async Task CapturePage(string name)
    {
        await Task.Delay(700);
        Content.UpdateLayout();
        await Picture(Content, name);
    }

    private async Task CapturePrimaryAsync(bool sections)
    {
        if (!sections)
        {
            await CapturePage("Main");
            foreach (var name in new[] { "ControlPanel", "GameSettings", "Account", "Other",
                                          "PluginStore", "Help" })
            {
                var tag = "FufuLauncher.ViewModels." + name + "ViewModel";
                var item = GetAllNavItems().FirstOrDefault(i => i.Tag as string == tag);
                if (item == null || item.Visibility == Visibility.Collapsed)
                {
                    Report("omitted " + name);
                    continue;
                }
                var page = await SelectPage(name, name);
                Report($"layout {name} h={page.ActualHeight} w={page.ActualWidth}");
                await CapturePage(name);
                if (name == "Account")
                {
                    var card = page.FindName("TimeView") as FrameworkElement;
                    if (card?.FindName("PlayTimeFilter") is ComboBox combo)
                    {
                        foreach (var n in new[] { 1, 2, 3 })
                        {
                            combo.SelectedIndex = n;
                            await CapturePage("Account-" + n);
                        }
                        combo.SelectedIndex = 0;
                    }
                }
            }
        }
        var settings = await SelectPage("Settings", "Settings");
        await CapturePage("Settings");
        if (!sections) return;
        var nav = (NavigationView)settings.FindName("SettingsNavigationView");
        foreach (var item in nav.MenuItems.OfType<NavigationViewItem>().ToArray())
        {
            if (item.Visibility != Visibility.Visible || !item.IsEnabled || item.Tag is not string tag) continue;
            nav.SelectedItem = item;
            await Task.Delay(560);
            var section = settings.FindName(tag) as FrameworkElement;
            Verify(section?.ActualHeight > 0, "Section missing " + tag);
            await CapturePage("Settings-" + tag);
        }
    }

    private async Task CaptureSecondaryAsync(string mode)
    {
        string[] names = mode switch
        {
            "offline" => new[] { "About", "AdvancedServerSwitch", "VerifyGame", "GameAnnouncementContent", "Hidden", "EasterEgg" },
            "online" => new[] { "Announcement", "GameAnnouncementList", "Data", "CycleChallenge", "Map" },
            _ => new[] { mode }
        };
        foreach (var name in names)
        {
            var type = typeof(App).Assembly.GetType("FufuLauncher.Views." + name + "Page");
            if (type == null) { Report("omitted " + name); continue; }
            Report("enter " + name);
            if (!ContentFrame.Navigate(type)) throw new InvalidOperationException("Cannot navigate to " + name);
            await Task.Delay(1150);
            Verify(ContentFrame.Content.GetType() == type, "Unexpected navigation " + name);
            await CapturePage(name);
        }
    }

    private async Task CaptureOfficialAsync()
    {
        var page = (Views.MainPage)ContentFrame.Content;
        var vm = page.ViewModel;
        var watch = Stopwatch.StartNew();
        var current = (Image)page.FindName("BannerCurrentImage");
        var menu = (NavigationView)page.FindName("InfoCardNavView");
        while (watch.Elapsed < TimeSpan.FromSeconds(45) &&
            (vm.IsBackgroundLoading || vm.Banners.Count == 0 || current.Source is not BitmapImage { PixelWidth: > 0 }))
            await Task.Delay(250);
        var width = (current.Source as BitmapImage)?.PixelWidth ?? 0;
        Report($"official banners={vm.Banners.Count} bannerPixels={width} events={vm.ActivityPosts.Count} announcements={vm.AnnouncementPosts.Count} info={vm.InfoPosts.Count} bg={vm.BackgroundImageSource?.GetType().Name} in={watch.ElapsedMilliseconds}ms");
        ClearAllNotifications_Click(this, null!);
        await Task.Delay(900);
        string[] names = { "Events", "Announcements", "News" };
        int[] counts = { vm.ActivityPosts.Count, vm.AnnouncementPosts.Count, vm.InfoPosts.Count };
        for (int i = 0; i < 3; ++i)
        {
            menu.SelectedItem = menu.MenuItems[i];
            await CapturePage("Official-" + names[i]);
            var list = (ListView)page.FindName(names[i] + "ListView");
            Verify(list.Items.Count == counts[i], names[i] + " binding");
        }
        Verify(vm.Banners.Count > 0 && counts.Sum() > 0 && width > 0, "No official content or banner pixels");
    }

    private async Task CheckHomeRefreshAsync()
    {
        var vm = ((Views.MainPage)ContentFrame.Content).ViewModel;
        var watch = Stopwatch.StartNew();
        while ((!vm.IsNewsLoaded || vm.Banners.Count == 0) && watch.Elapsed < TimeSpan.FromSeconds(35))
            await Task.Delay(200);
        Verify(vm.Banners.Count > 0, "No CN content to start the region test");
        var original = vm.Banners[0];
        Report($"initial home feed: {vm.Banners.Count} banners");
        await SelectPage("Settings", "Settings");
        await Task.Delay(900);
        var settings = App.GetService<Contracts.Services.ILocalSettingsService>();
        await settings.SaveSettingAsync(Services.LocalSettingsService.BackgroundServerKey, 1);
        await SelectPage("Main", "Main");
        watch.Restart();
        while ((vm.Banners.Count == 0 || ReferenceEquals(original, vm.Banners[0])) &&
               watch.Elapsed < TimeSpan.FromSeconds(34)) await Task.Delay(200);
        Report($"region changed: {vm.Banners.Count} banners, posts={vm.ActivityPosts.Count + vm.InfoPosts.Count + vm.AnnouncementPosts.Count}");
        Verify(vm.Banners.Count > 0 && !ReferenceEquals(original, vm.Banners[0]), "The home page kept the old feed after a region switch");
        await CapturePage("AfterRegionChange");

        // Simulate the cache state after a failed first request, then use the real endpoint on return.
        await SelectPage("Settings", "Settings");
        vm.Banners.Clear();
        vm.CurrentBanner = null;
        vm.ActivityPosts.Clear();
        vm.AnnouncementPosts.Clear();
        vm.InfoPosts.Clear();
        await SelectPage("Main", "Main");
        watch.Restart();
        while (vm.Banners.Count == 0 && watch.Elapsed < TimeSpan.FromSeconds(34)) await Task.Delay(200);
        Verify(vm.Banners.Count > 0, "Returning to the home page did not retry an empty feed");
        Report($"empty feed recovered: {vm.Banners.Count} banners");
    }

    private async Task CaptureToolWindowsAsync()
    {
        var empty = Directory.CreateDirectory(Path.Combine(AppPaths.RootDir, "empty-screenshots")).FullName;
        (string Name, Func<Window> Open)[] cases =
        {
            ("ScreenshotGallery", () => new Views.ScreenshotGalleryWindow(empty, "")),
            ("Inventory", () => new Views.InventoryWindow()),
            ("DailyNote", () => new Views.DailyNoteWindow()),
            ("CheckinCalendar", () => new Views.CheckinCalendarWindow()),
            ("DataCenter", () => new Views.DataCenterWindow()),
            ("McpAudit", () => new Views.McpAuditWindow()),
            ("OfficialBackground", () => new Views.OfficialBackgroundWindow()),
            ("VideoResources", () => new Views.VideoResourcesWindow()),
            ("Achievement", () => new Views.AchievementWindow()),
            ("GachaAnalysis", () => new Views.GachaAnalysisWindow())
        };
        foreach (var item in cases)
        {
            Report("open window " + item.Name);
            Window window = item.Open();
            try
            {
                window.Activate();
                await Task.Delay(1450);
                if (window.Content is not FrameworkElement { IsLoaded: true, ActualWidth: > 0, ActualHeight: > 0 } body)
                    throw new InvalidOperationException("No visible content for " + item.Name);
                body.UpdateLayout();
                await Picture(body, "Window-" + item.Name);
            }
            finally { window.Close(); }
            await Task.Delay(380);
        }
    }

    private async Task RunGalleryAsync()
    {
        try
        {
            var mode = File.ReadAllText(Path.Combine(AppPaths.RootDir, ".ui-smoke")).Trim();
            Report($"start mode={mode} version={typeof(App).Assembly.GetName().Version}");
            await Task.Delay(2600);
            if (IsAgreementShowing)
            {
                Verify(mode == "intro", "Unexpected onboarding page");
                await Picture(Content, "LanguageSelection");
                AgreementFrame.Navigate(typeof(Views.AgreementPage));
                await Task.Delay(4200);
                await Picture(Content, "Agreement");
            }
            else if (mode is "official" or "overseas") await CaptureOfficialAsync();
            else if (mode == "switch-feed") await CheckHomeRefreshAsync();
            else if (mode == "tools") await CaptureToolWindowsAsync();
            else
            {
                ClearAllNotifications_Click(this, null!);
                await Task.Delay(500);
                if (mode is "gallery" or "sections") await CapturePrimaryAsync(mode == "sections");
                else await CaptureSecondaryAsync(mode);
            }
            Report("PASS");
        }
        catch (Exception ex) { Report($"FAIL {ex.GetType().Name} {ex.Message} {ex.StackTrace}"); }
        finally { ExitApplication(); }
    }
}
