# 自托管服务 / Self-hosted service

## 只在本机验证

在仓库根目录执行。公开客户端的默认服务地址为 `http://127.0.0.1:8765`，无需为官方首页部署服务。

```powershell
$env:FUFU_BIND_HOST = '127.0.0.1'
$env:FUFU_BIND_PORT = '8765'
$env:FUFU_PUBLIC_BASE_URL = 'http://127.0.0.1:8765'
Push-Location server
python -m fufu_server
Pop-Location
```

在另一个终端执行 `Invoke-RestMethod http://127.0.0.1:8765/healthz`。服务应返回 `status=ok`。按 Ctrl+C 停止。服务只读取指定的数据目录。可使用 `FUFU_DATA_DIR` 指定位置，默认在 `deploy/data`。本地测试请使用独立空目录。

## 可选 Docker Compose

使用自己的域名和已获授权的独立主机。示例名称只用于说明。需要 Docker Compose、可用的 DNS 解析与可达的 443/TCP。443/UDP 供 HTTP/3 使用。API 的 8080 端口只在容器网络内暴露。

```sh
cd deploy
mkdir -p data/public/downloads
cp -n .env.example .env
# Set FUFU_DOMAIN in .env to your own DNS hostname.
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

在域名对应的 HTTPS 站点核对 `/healthz`、`/announcement.json` 和 `/support.html`。在客户端旁的 `standalone.json` 填写自己的 `ServerBaseUrl`，需要自托管公告时启用 `Announcements`，帮助使用 `HelpDocs`。重启客户端加载配置。仅接受 HTTPS 或本机回环 HTTP，地址不包含凭据、查询串或片段。不要把密钥和私人数据写入公开目录。

`data/site.json` 可覆盖站点文案，具体字段见 `server/fufu_server/config.py` 的 `default_site()`。`data/public/downloads` 是可选的公开只读目录。自托管服务不提供插件列表、注入文件或自动安装。保留上一个镜像版本、配置、数据及证书卷。需要回滚时恢复原镜像和配置，重建对应服务。`docker compose down` 保留命名卷。

For a local trial, run the PowerShell block above and check `/healthz`. For an optional HTTPS deployment, set your own host name in the untracked `.env`, verify the Compose model and use a separate host. Back up data and certificate volumes before replacing any active service. Do not place private content in public directories.
