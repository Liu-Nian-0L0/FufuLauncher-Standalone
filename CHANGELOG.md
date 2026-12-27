# 更新记录 / Changelog

## 1.7.3.3 · 启动修复 / Startup fix

- 在 WinUI 启动前检查配置、数据和缓存目录的可写性。不能写入时显示提示及错误码，避免启动闪退。保留用户已有文件。
- 文件属性标明独立维护版本和原作版权。本次本地候选包未使用受信任的发布证书签名。
- Check profile access before WinUI initialization. Show a diagnostic when storage is unavailable. Credit the original project in the file metadata. This local build is unsigned.

## 1.7.3.2 · 本地候选版 / Local release candidate

### 界面和可用性

- 继续使用原有 WinUI 3 窗口、侧边导航、主题和设置。保留普通启动、账号、本地历史、游戏资源和常用工具。
- 游戏资讯支持匿名加载。返回首页时按所选区服重新判定缓存，空缓存会重试。
- 商城保留原布局，在页面内提示服务不可用。关闭在线帮助后显示说明。处理退出中的迟到回调，限制导航回退栈增长。

- 手动构建脚本检查所有编译后的 XAML 资源。修复自定义输出目录缺少页面文件导致的启动异常。

### 数据与隔离

- 本地时长默认累计，支持近 7 天、30 天和自定义起止日，展示最早已保存日期。
- 按进程状态采样，处理跨天、重叠、异常重启、暂存文件和旧版历史。迁移前检查路径与已有数据。
- 使用独立资料目录、进程实例和启动项。公开构建不含游戏注入模块、插件安装服务及自动下载通路。
- 可选自托管服务采用回环示例地址，在线更新默认关闭。保留离线协议和本地帮助配置。

This candidate retains the original WinUI pages, adds lifetime play time and date filters, refreshes official content on region changes and handles unavailable services in place. It uses an independent profile and excludes game injection and add-on installation. No release has been published.
