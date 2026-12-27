# FufuLauncher · Public desktop edition

[中文](README.md) · [Architecture](docs/ARCHITECTURE.md) · [Self-hosting](deploy/README.md) · [Notices](docs/THIRD_PARTY.md)

Local acceptance build 1.7.3.3 for Windows 11 x64. This independent fork retains the original WinUI 3 interface, themes, controls, game management, account tools and settings. It has no official relationship with the game publisher or the original team.

See the [original MIT attribution](LICENSE). This candidate is unsigned. File properties do not establish a verified publisher. Verify the source and SHA-256 before use. For 0x80070005, check profile write access and avoid running from a restricted build directory. Use a normal local folder under your user profile. Keep existing data intact. Normal startup does not require administrative privileges.

Extract the full archive into a new directory and run `FufuLauncher.exe`. Review the language and agreement screens. Select a game path in settings. The default profile is `%LOCALAPPDATA%\FufuLauncher-Public`. The launcher does not copy accounts or history from another installation.

Official banners and news work without signing in. If the first request failed, restore connectivity and revisit Home. Account-specific tools require authorization. The account page offers all-time, seven-day, thirty-day and custom date ranges. The first known record is the lower bound of the available history. Counting is based on observed game processes while the launcher runs.

The optional self-hosted origin in `standalone.json` defaults to loopback. The store retains its familiar page with an availability notice. This edition does not install add-ons or download injection components.

## Build and verify

On Windows x64 use the Windows 10.0.26100 SDK, WinUI tools, a .NET SDK (validated with 10.0.116), .NET 8 runtime and WebView2. Use Python 3.11 or newer. From the repository root run `.\scripts\Build-Windows.ps1` in PowerShell with a new output directory, or follow the [build and test commands](README.md#编译和测试). The build script verifies each compiled XAML file against a list derived from the active project. The server uses the Python standard library. Use the smoke flag only in a separate build. The gallery and mock cases run with isolated profiles. The explicit `official`, `overseas` and `switch-feed` cases require live public feeds.

[MIT license](client/LICENSE). Copyright (c) 2025 Dev. CodeCubist. Original notices remain in the sources. Fonts, artwork, game assets, helpers and dependencies require separate review before redistribution. Gacha history analysis and manual import are retained. The optional external capture executable is not distributed by this source tree. See [changes](CHANGELOG.md), [contributing](CONTRIBUTING.md) and [security](SECURITY.md).
