# 芙芙启动器 · 完整界面公开版

[English](README.en.md) · [架构](docs/ARCHITECTURE.md) · [本地服务和 Docker](deploy/README.md) · [验收范围](PROJECT_STATUS.md) · [许可证](client/LICENSE)

本地验收构建 1.7.3.3，Windows 11 x64。基于 FufuLauncher 的原版 WinUI 3 客户端，保留角色主题、侧边导航、游戏管理、账号工具、设置及普通启动。未发布。与米哈游、HoYoverse 及原开发团队均无官方隶属关系。

## 目录与维护入口

|目录或文档|用途|
|---|---|
|[client](client)|Windows 客户端、共用统计逻辑和单元测试|
|[server](server) 与 [deploy](deploy)|可选的 Python 服务与容器配置|
|[scripts](scripts)|独立构建、界面回归、运行测试与许可清单工具|
|[更新记录](CHANGELOG.md) · [参与维护](CONTRIBUTING.md) · [安全说明](SECURITY.md)|版本变化、贡献要求与缺陷反馈|

## 运行

原作署名见 [MIT 许可](LICENSE)。文件属性中的作者与版权信息不能替代 Authenticode 数字签名。此验收包未签名。请核对来源及 SHA-256 后使用。若出现 0x80070005，请检查用户目录是否可写，以及程序是否位于受限的构建目录。使用当前用户的普通本地目录展开完整压缩包，保留原数据。日常启动无需管理员权限。

1. 把完整压缩包解到空目录，运行其中的 `FufuLauncher.exe`。请保留旁边的 DLL、PRI、字体和其他资源。
2. 首次选择语言，阅读协议。公开版默认使用 `%LOCALAPPDATA%\FufuLauncher-Public`，不会主动导入其他版本的账号或时长。先在设置里选择游戏路径。
3. 首页轮播、活动、公告和资讯由游戏官方提供，无需登录。首次离线时可在网络恢复后离开再返回首页。账号相关的签到、便笺等需要相应授权。
4. 账号页默认展示本地累计游玩时长，可选近 7 天、30 天及自定义日期。首次有记录的日期不代表首次游玩日期。计时需要启动器处于运行状态。
5. 自托管功能按需在 `standalone.json` 配置。示例地址只指向本机。商城保留原布局及不可用提示，不请求插件列表、不安装扩展。普通启动不向游戏写入代码，不拉取游戏注入组件。

祈愿分析保留本地导入与统计。未附带非开源的外部抓取辅助程序，未配置该程序时使用手动导入。没有自动下载该程序的路径。

## 编译和测试

推荐在 Windows 的 PowerShell 中运行以下命令，它依次还原依赖、运行客户端与服务端测试、生成本机 x64 构建并收集本地许可。使用 Python 3.11 或更新版本。目标目录必须尚未存在。

```powershell
.\scripts\Build-Windows.ps1 -OutputDirectory "$PWD\artifacts\public-win-x64"
```

脚本会从当前 XAML 源码逐项检查 99 个编译视图（包括时长卡），避免自定义输出路径漏掉 XBF 资源。以下为分步复现方式。在安装了 Windows SDK 10.0.26100、.NET SDK（本次为 10.0.116）及 .NET 8 运行时的 Windows x64 环境，从仓库根目录执行。使用支持 WinUI 的开发工具链及 WebView2 Runtime。

```powershell
$project = 'client/FufuLauncher/FufuLauncher.csproj'
dotnet restore $project -p:Platform=x64
dotnet build $project -c Release -r win-x64 --self-contained true --no-restore -p:Platform=x64 -p:PublishSingleFile=false -p:FufuUiSmoke=false -p:DebugType=none -p:DebugSymbols=false "-p:PathMap=$PWD=/_/src"
.\scripts\Copy-CompiledViews.ps1 -OutputDirectory .\client\FufuLauncher\bin\x64\Release\net8.0-windows10.0.26100.0\win-x64
dotnet test client/FufuLauncher.Tests/FufuLauncher.Tests.csproj -c Release -p:Platform=x64
python -m unittest discover -s server/tests -t server -v
```

可执行文件位于 `client/FufuLauncher/bin/x64/Release/net8.0-windows10.0.26100.0/win-x64`。界面测试请在独立副本中改用 `-p:FufuUiSmoke=true` 编译，然后执行下列命令，每次使用新的输出目录。

```powershell
$exe = 'client/FufuLauncher/bin/x64/Release/net8.0-windows10.0.26100.0/win-x64/FufuLauncher.exe'
python scripts/tests/run_winui_smoke.py $exe artifacts/smoke
python scripts/tests/run_winui_smoke.py $exe artifacts/gallery --modes gallery sections intro offline online
python scripts/tests/run_winui_smoke.py $exe artifacts/feeds --modes official overseas switch-feed
```

最后一组访问官方公开资讯与图片服务。其他测试默认通过本地代理模拟故障。测试截图、运行日志、配置和数据库均为本地资料。普通包需要重新干净编译，不能使用测试版产物。

## 署名与分发

保留 [MIT 原文](client/LICENSE) 和各文件原始声明。Copyright (c) 2025 Dev. CodeCubist。第三方字体、图案、游戏素材、外部程序及依赖分别适用各自条款。请先核对 [第三方清单](docs/THIRD_PARTY.md)。使用已审查的源码快照。发布前再次核对源码、许可与生成物，避免携带机器资料和运行档案。
