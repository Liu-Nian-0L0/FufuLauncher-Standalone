/*
Copyright (c) FufuLauncher Dev Team. All rights reserved.
Licensed under the MIT License.
*/

using System.Diagnostics;
using System.Runtime.InteropServices;
using FufuLauncher.Services;
using FufuLauncher.Constants;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;
using Microsoft.Windows.AppLifecycle;
using FufuLauncher.Helpers;

namespace FufuLauncher
{
    public static class Program
    {
        [STAThread]
        static void Main(string[] args)
        {
            var key = ResolveInstanceKey();

            if (args.Length > 0 && string.Equals(args[0], "restart", StringComparison.OrdinalIgnoreCase))
            {
                const int maxRetries = 50;
                const int retryDelayMs = 100;
                for (int i = 0; i < maxRetries; i++)
                {
                    var instance = AppInstance.FindOrRegisterForKey(key);
                    if (instance.IsCurrent)
                    {
                        goto startApp;
                    }

                    instance.UnregisterKey();
                    Thread.Sleep(retryDelayMs);
                }
            }

            var mainInstance = AppInstance.FindOrRegisterForKey(key);

            if (!mainInstance.IsCurrent)
            {
                var activationArgs = AppInstance.GetCurrent().GetActivatedEventArgs();
                var task = mainInstance.RedirectActivationToAsync(activationArgs).AsTask();
                task.Wait();
                return;
            }

            startApp:
            if (!ProfileStartup.TryPrepare(AppPaths.EnsureDirectories, out var profileError))
            {
                ProfileStartup.ShowFailure(profileError);
                Environment.ExitCode = 5;
                return;
            }

            Application.Start((p) =>
            {
                var context = new DispatcherQueueSynchronizationContext(
                    DispatcherQueue.GetForCurrentThread());
                SynchronizationContext.SetSynchronizationContext(context);
                new App();
            });
        }

        private static string ResolveInstanceKey()
        {
            // A distinct key allows an isolated test/profile instance to coexist
            // with the installed launcher without receiving its activations.
            var overrideKey = Environment.GetEnvironmentVariable("FUFU_STANDALONE_INSTANCE_KEY");
            return !string.IsNullOrWhiteSpace(overrideKey)
                ? overrideKey.Trim()
                : "FufuLauncher-Public";
        }

    }
}
