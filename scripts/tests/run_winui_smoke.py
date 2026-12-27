"""WinUI integration tests for a build compiled with -p:FufuUiSmoke=true.
The app runs its own controls. No OS input, account data or live install is required.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import time
from urllib.parse import urlsplit
import uuid


class LocalFailures(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self):
        path = urlsplit(self.path).path.split('?')[0] if self.command != "CONNECT" else ""
        category = ("store" if "/api/v1/plugins" in path else
                    "announcement" if "announcement" in path else
                    "agreement" if "agreement" in path else
                    "other-local" if path else "blocked-connect")
        self.server.events.append(category)
        if path.startswith('/timeout/'):
            time.sleep(7)
        invalid = path.startswith('/bad/')
        self.send_response(200 if invalid else 503)
        self.end_headers()
        if invalid:
            try:
                self.wfile.write(b'{broken-json')
            except OSError:
                pass

    do_GET = do_HEAD = do_CONNECT = do_POST = respond


def make_profile(root: Path, mode: str, history: Path | None):
    data = root / "Data"
    data.mkdir(parents=True)
    (root / ".ui-smoke").write_text(mode, encoding="utf-8")
    if mode in {"first","intro"}:
        return
    with sqlite3.connect(data / "LocalSettings.db") as db:
        db.execute('CREATE TABLE "Settings" ("Key" TEXT NOT NULL PRIMARY KEY, "Value" TEXT)')
        db.execute('CREATE TABLE __EFMigrationsHistory (MigrationId TEXT PRIMARY KEY, ProductVersion TEXT)')
        db.execute("INSERT INTO __EFMigrationsHistory VALUES ('20240716000000_InitialCreate', '8.0.28')")
        fixture = dict(AppLanguage=1, UserAgreementAccepted=True, IsThemeInitialized=True,
                       IsTelemetryEnabled=False, IsTelemetryOptInConfirmed=False, AppBackgroundRequestedTheme='Dark',
                       FirstLaunchDate=dt.datetime.now().astimezone().isoformat(), LastAppVersion='1.7.3.2',
                       IsRedeemCodeNotificationEnabled=False, MinimizeToTray=False)
        if mode == "overseas":
            fixture["BackgroundServer"] = 1
        db.executemany('INSERT INTO Settings VALUES (?,?)', [(k, json.dumps(v)) for k, v in fixture.items()])
    if mode == 'empty':
        return
    dest = data / 'game_play_time.json'
    if mode == 'full' and history is not None:
        shutil.copyfile(history, dest)
    else:
        days = {(dt.date.today() - dt.timedelta(days=i)).isoformat(): 600 + i for i in range(123)}
        document = dict(storageKey='fufu.game-play-time', schemaVersion=2, dailyPlayTimeSeconds=days,
                        legacyDailySeconds=days, segments=[])
        dest.write_text(json.dumps(document), encoding='utf-8')
    if mode == 'recovered':
        shutil.copyfile(dest, dest.with_suffix('.json.bak'))
    if mode in {'corrupt', 'recovered'}:
        dest.write_text('{broken', encoding='utf-8')
    if mode == 'bad':
        (root / 'Settings').mkdir(exist_ok=True)
        (root / 'Settings' / 'paths.json').write_text('{broken', encoding='utf-8')


def run_case(exe: Path, root: Path, server: ThreadingHTTPServer, mode: str, history: Path | None):
    make_profile(root, mode, history)
    config = root / 'standalone.json'
    endpoint = f'http://127.0.0.1:{server.server_port}'
    settings = dict(ServerBaseUrl=f'{endpoint}/{mode}', HttpTimeoutSeconds=2,
                    PluginStore=True, HelpDocs=False, Telemetry=True, CloudSync=False)
    if mode == 'corrupt-config':
        config.write_text('{"broken', encoding='utf-8')
    elif mode != 'missing-config':
        config.write_text(json.dumps(settings), encoding='utf-8')
    env = os.environ.copy()
    env.update(FUFU_STANDALONE_DATA_DIR=str(root), FUFU_STANDALONE_CONFIG=str(config),
               FUFU_STANDALONE_INSTANCE_KEY=f'FufuTest-{uuid.uuid4().hex}',
               WEBVIEW2_USER_DATA_FOLDER=str(root / 'webview'),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--proxy-server={endpoint} --disable-background-networking',
               HTTP_PROXY=endpoint, HTTPS_PROXY=endpoint, ALL_PROXY=endpoint, NO_PROXY="127.0.0.1,localhost")
    if mode in {"official","overseas","switch-feed"}:
        # Only the two public HYP endpoints and official static content domains.
        env["NO_PROXY"] += ",hyp-api.mihoyo.com,sg-hyp-api.hoyoverse.com,launcher-webstatic.mihoyo.com,fastcdn.hoyoverse.com,launcher-webstatic.hoyoverse.com"
    server.events.clear()
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    print('BEGIN', mode, root.name, flush=True)
    with (root / "stdout.log").open("wb") as out, (root / "stderr.log").open("wb") as err:
        def start():
            return subprocess.Popen([exe], env=env, cwd=exe.parent, startupinfo=startup, stdout=out, stderr=err)
        duplicate_ok = True
        with start() as app:
            try:
                if mode == 'full':
                    for _ in range(160):
                        if app.poll() is not None or (root / 'ui.log').exists():
                            break
                        time.sleep(.1)
                    if app.poll() is None:
                        with start() as second:
                            try:
                                code = second.wait(12)
                                duplicate_ok = code == 0 and app.poll() is None
                            except subprocess.TimeoutExpired:
                                second.kill()
                                duplicate_ok = False
                    else:
                        duplicate_ok = False
                code = app.wait(160 if mode in ('full','sections','official','overseas','switch-feed') else 80)
            except subprocess.TimeoutExpired:
                app.kill()
                code = 'timeout'
    log = root / 'ui.log'
    result = log.read_text(encoding='utf-8-sig') if log.exists() else ''
    events = {kind:server.events.count(kind) for kind in sorted(set(server.events))}
    passed = (code == 0 and ' PASS' in result and ' FAIL' not in result
              and 'store' not in events and not (root / 'CrashLog.txt').exists() and duplicate_ok)
    report = dict(mode=mode, exit=code, passed=passed, events=events,
                  duplicate=duplicate_ok if mode == 'full' else None)
    (root / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)
    return passed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--history', type=Path, help='Optional copy of game_play_time.json, used for full only')
    parser.add_argument('--modes', nargs='+', default=['full','first','empty','corrupt','recovered',
                                                    'bad','timeout','missing-config','corrupt-config'])
    args = parser.parse_args()
    out, exe = args.output.resolve(), args.binary.resolve()
    if exe.name != 'FufuLauncher.exe' or 'win-x64' not in exe.parts or 'bin' not in exe.parts:
        parser.error('Use the isolated win-x64 test build in bin, never an installed executable')
    out.mkdir(parents=True, exist_ok=False)
    passed = []
    with ThreadingHTTPServer(('127.0.0.1', 0), LocalFailures) as server:
        server.events = []
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            for mode in args.modes:
                if not mode.replace('-', '').isalpha():
                    parser.error('Invalid mode')
                passed.append(run_case(exe, out / mode, server, mode, args.history))
        finally:
            server.shutdown()
    raise SystemExit(0 if all(passed) else 1)


if __name__ == '__main__':
    main()
