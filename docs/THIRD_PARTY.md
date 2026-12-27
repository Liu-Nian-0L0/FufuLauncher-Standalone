# 第三方与原始声明

本清单用于 1.7.3.3 的本地工程审阅。仓库中的 [原始 MIT 许可](../client/LICENSE) 保留 Copyright (c) 2025 Dev. CodeCubist。各源文件的 FufuLauncher Dev Team、单独贡献者与原项目声明仍适用。分发涉及的代码或其重要部分时，应随附原始著作权和许可通知。[MIT 原文](https://opensource.org/license/mit)

## 已查材料

|对象|本地依据|结论与待办|
|---|---|---|
|客户端代码|`client/LICENSE` 与首次导入版本逐字节比较|保留 MIT 全文、头部说明和原作者。后续修改需标明维护方。|
|TeyvatGuide|[本地原文](../client/FufuLauncher/Licenses/TeyvatGuide.txt)|MIT，BTMuli。保留原引用修订和通知。|
|Fluent System Icons|[本地原文](../client/FufuLauncher/Licenses/FluentSystemIcons-LICENSE.txt)|MIT，Microsoft Corporation。此文件不涵盖系统字体 Segoe Fluent Icons。|
|桌面 NuGet 依赖|本次 `project.assets.json`、各包的 nuspec 与 LICENSE/NOTICE|125 个包，另计 5 个 x64 构建或运行时下载项。区分主动引用、传递依赖、构建工具与实际输出。|
|QuestPDF 2026.7.1|包内 LICENSE.md、Contributors 与外部依赖声明|按使用主体和适用情形确认社区版资格及分发条件。[官方许可选择说明](https://www.questpdf.com/license/guide.html)|
|ImageSharp 3.1.12|包内 LICENSE|Six Labors Split License 1.0。需依据实际使用者及分发方式复核。[对应版本许可](https://github.com/SixLabors/ImageSharp/blob/v3.1.12/LICENSE)|
|WebView2、Windows App SDK、.NET Runtime、Win2D|本地运行时、SDK 包与 NOTICE|逐项复核再分发范围、可再分发文件清单和随附协议。|
|InputSimulatorPlus、Markdown.ColorCode、SQLite、Lato|包内元数据、字体随附 OFL 等|分别保留许可及必要声明，旧框架兼容性警告另做回归。|
|界面字体、图标与游戏资源|`Assets/Fonts`、`zh-cn.ttf`、`zh-cn-l.ttf`、背景图、图标与游戏数据|复核 MiSans、Segoe Fluent Icons、icomoon、游戏衍生字体及图像的来源、嵌入权、署名和使用范围。用户设备上可用的字体仍需单独确认分发权。[Microsoft 字体说明](https://learn.microsoft.com/en-us/typography/fonts/font-faq)|

## 复核步骤

1. 在干净的还原后运行 `python scripts/tests/collect_licenses.py artifacts/third-party`。目的目录必须尚未存在。得到 `packages.json`、`THIRD_PARTY_NOTICES.md`、应用许可、包内可取得的声明。只有表达式或网址的包仍需人工补齐全文，并和最终压缩包核对。
2. 公开构建没有使用私有游戏模块或插件脚本运行时。未经确认的二进制辅助工具不能直接移入对外分发包。
3. 核对图标、美术、游戏文本、商标、隐私说明，以及内置协议是否对应之后的维护方。若无授权，在另行批准的发布分支处理，保留本地验收的原视觉版本。
4. 复核服务端与部署材料的权利来源。容器基础镜像、Caddy 和系统组件适用各自许可。客户端的 MIT 声明不能替代这些材料的逐项核实。
5. 以审核过的文件清单重新导出，排除版本控制历史、部署数据、机器配置与运行记录。当前工程审计没有给出可立即公开分发的法律结论。
