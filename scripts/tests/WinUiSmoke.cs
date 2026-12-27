/*
MIT License. A partial compiled only with -p:FufuUiSmoke=true.
Run against an isolated test profile. No input to other windows or OS settings.
*/
using System.Diagnostics;
using System.Runtime.InteropServices.WindowsRuntime;
using FufuLauncher.Constants;
using FufuLauncher.Helpers;
using FufuLauncher.Models;
using FufuLauncher.Services;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Graphics.Imaging;

namespace FufuLauncher;

public sealed partial class MainWindow
{
    private bool _smokeStarted;
    partial void OnMainContentReadyForTests()
    {
        if (_smokeStarted || string.IsNullOrEmpty(Environment.GetEnvironmentVariable("FUFU_STANDALONE_INSTANCE_KEY"))
            || Environment.GetEnvironmentVariable("FUFU_STANDALONE_DATA_DIR") != AppPaths.RootDir
            || !File.Exists(Path.Combine(AppPaths.RootDir, ".ui-smoke"))) return;
        _smokeStarted = true;
        var mode = File.ReadAllText(Path.Combine(AppPaths.RootDir, ".ui-smoke")).Trim();
        _ = mode is "gallery" or "sections" or "offline" or "online" or "official" or "overseas" or "switch-feed" or "tools" or "intro"
            ? RunGalleryAsync() : RunSmokeAsync();
    }

    private async Task<Page> SelectPage(string vm, string page)
    {
        var item = GetAllNavItems().Single(i => i.Tag as string == "FufuLauncher.ViewModels." + vm + "ViewModel");
        var watch = Stopwatch.StartNew();
        NavigationView.SelectedItem = item;
        while ((ContentFrame.Content is not Page { IsLoaded: true } current ||
                current.GetType().Name != page + "Page") && watch.Elapsed < TimeSpan.FromSeconds(8))
            await Task.Delay(50);
        var result = (Page)ContentFrame.Content;
        Verify(result.GetType().Name == page + "Page" && result.IsLoaded, "Navigation failed: " + page);
        await Task.Delay(160);
        result.UpdateLayout();
        Verify(result.ActualWidth > 0 && result.ActualHeight > 0, page + " did not lay out");
        Report($"page {page} {watch.ElapsedMilliseconds}ms");
        return result;
    }

    private async Task StoreAndHelp(int round)
    {
        foreach (var name in new[] { "PluginStore", "Help" })
        {
            var page = await SelectPage(name, name);
            if (name == "PluginStore")
            {
                var explanation = page.FindName("StoreExplanation") as TextBlock;
                Verify(explanation?.Text == "Store_UnavailableBody".GetLocalized() && explanation.ActualHeight > 0,
                    "Original store layout must explain why the catalog is disabled");
                Verify(page.FindName("SearchBox") is AutoSuggestBox { IsEnabled: false }, "Store search active");
            }
            else
            {
                var info = page.Content as InfoBar;
                Verify(info is { IsOpen: true, IsClosable: false, ActualHeight: > 0 }
                    && !string.IsNullOrWhiteSpace(info.Message) && !info.Title.Contains('_'), name + " unavailable message");
            }
            if (round == 0)
            {
                await Task.Delay(450);
                await Picture(Content, name);
            }
        }
    }

    private async Task CheckTimeCard(string mode)
    {
        var page = (Views.AccountPage)await SelectPage("Account", "Account");
        await Task.Delay(1000);
        var card = (Views.PlayTimeCard)page.FindName("TimeView");
        await ProbeTimeCard(card, App.GetService<GamePlayTimeStore>(), mode);
    }

    private static async Task CheckSettings(Page page)
    {
        var nav = (NavigationView)page.FindName("SettingsNavigationView");
        var passed = 0;
        foreach (var item in nav.MenuItems.OfType<NavigationViewItem>().ToArray())
        {
            if (item.Visibility != Visibility.Visible || !item.IsEnabled || item.Tag is not string tag) continue;
            nav.SelectedItem = item;
            await Task.Delay(720);
            var section = page.FindName(tag) as FrameworkElement;
            Report($"section {tag} height={section?.ActualHeight}");
            Verify(section?.ActualHeight > 0, "Missing settings section " + tag);
            passed++;
        }
        Verify(passed >= 10, "Unexpected number of settings sections");
        Report("settings count=" + passed);
    }

    private async Task RunSmokeAsync()
    {
        try
        {
            var mode = File.ReadAllText(Path.Combine(AppPaths.RootDir, ".ui-smoke")).Trim();
            Report($"start mode={mode} version={typeof(App).Assembly.GetName().Version}");
            await Task.Delay(2000);
            if (IsAgreementShowing)
            {
                Verify(AgreementFrame.Content is Views.LanguageSelectionPage, "Language page missing");
                await Picture(Content, "Language");
                AgreementFrame.Navigate(typeof(Views.AgreementPage));
                await Task.Delay(4200);
                var agreement = (Views.AgreementPage)AgreementFrame.Content;
                var body = (TextBlock)agreement.FindName("AgreementBody");
                Report("agreement chars=" + body.Text.Length);
                Verify(body.Text.Length > 80, "Offline agreement not loaded");
                await Picture(Content, "Agreement");
            }
            else
            {
                Verify(ContentFrame.Content is Views.MainPage, "Missing home");
                await StoreAndHelp(0);
                await CheckTimeCard(mode);
                if (mode == "full")
                {
                    await SelectPage("Main", "Main");
                    await SelectPage("ControlPanel", "ControlPanel");
                    await SelectPage("GameSettings", "GameSettings");
                    await SelectPage("Other", "Other");
                    var settings = await SelectPage("Settings", "Settings");
                    await CheckSettings(settings);
                    await SelectPage("Main", "Main");
                    for (var i = 1; i <= 12; i++)
                    {
                        ((FrameworkElement)Content).RequestedTheme = i % 2 == 0 ? ElementTheme.Dark : ElementTheme.Light;
                        await StoreAndHelp(i);
                        if (i % 3 == 0)
                        {
                            Verify(ContentFrame.BackStackDepth == 0, "Root backstack grew");
                            GC.Collect();
                            GC.WaitForPendingFinalizers();
                            using var self = Process.GetCurrentProcess();
                            Report($"round={i} managed={GC.GetTotalMemory(true)} private={self.PrivateMemorySize64} handles={self.HandleCount} backstack={ContentFrame.BackStackDepth}");
                        }
                    }
                    await SelectPage("Main", "Main");
                    await CheckTimeCard(mode);
                }
                await SelectPage("Main", "Main");
            }
            Report("PASS");
        }
        catch (Exception ex)
        {
            Report($"FAIL {ex.GetType().Name} {ex.Message} {ex.StackTrace}");
        }
        finally { ExitApplication(); }
    }
}
