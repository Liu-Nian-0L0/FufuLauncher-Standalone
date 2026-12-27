"""Exercise real process polling without a game or test code in the application.

Start only a build under bin/win-x64 or a freshly extracted local validation package.
A uniquely named sleep-only process is selected in the disposable profile. The
normal program dispatches no launch request. Only children owned by this test
are closed or terminated. Run sequentially.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
import uuid

from run_winui_smoke import LocalFailures, make_profile


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def eventually(fn, timeout, name):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if fn():
            return
        time.sleep(.2)
    raise RuntimeError("Timed out waiting for " + name)


def exercise(exe, out, server, fixture, ready_only):
    profile = out / 'profile'
    make_profile(profile, 'empty', None)
    (profile / '.ui-smoke').rename(profile / '.unattended-profile')
    data = profile / 'Data'
    with sqlite3.connect(data / 'LocalSettings.db') as db:
        db.execute('INSERT OR REPLACE INTO Settings VALUES (?,?)', ('CustomGameExeName', json.dumps(fixture.name)))
        db.execute('INSERT OR REPLACE INTO Settings VALUES (?,?)', ('IsMemoryReleaseEnabled', 'false'))
    url = 'http://127.0.0.1:' + str(server.server_port)
    config = profile / 'standalone.json'
    config.write_text(json.dumps(dict(ServerBaseUrl=url, HttpTimeoutSeconds=2, HelpDocs=False,
                                       Telemetry=False, CloudSync=False, PluginStore=False)), encoding='utf-8')
    env = os.environ.copy()
    env.update(FUFU_STANDALONE_DATA_DIR=str(profile),
               FUFU_STANDALONE_CONFIG=str(config), FUFU_STANDALONE_INSTANCE_KEY='Clock-' + uuid.uuid4().hex,
               WEBVIEW2_USER_DATA_FOLDER=str(profile / 'webview'),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--proxy-server={url} --disable-background-networking',
               HTTP_PROXY=url, HTTPS_PROXY=url, ALL_PROXY=url, NO_PROXY="127.0.0.1,localhost")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    children, records = [], []
    history = data / 'game_play_time.json'

    def log(event, **kw):
        item = dict(stage=event, at=dt.datetime.now().astimezone().isoformat(timespec='seconds'), **kw)
        records.append(item)
        print(json.dumps(item), flush=True)
        (out / 'clock.json').write_text(json.dumps(records, indent=2), encoding='utf-8')

    def start(path):
        child = subprocess.Popen([path], cwd=path.parent, env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, startupinfo=startup)
        children.append(child)
        return child

    def times():
        if not history.exists():
            return 0, []
        doc = json.loads(history.read_text(encoding='utf-8-sig'))
        intervals = doc.get('segments', [])
        total = sum(doc['dailyPlayTimeSeconds'].values())
        check(sum(span['end'] - span['start'] for span in intervals) == total, "History drift")
        check(all(x['end'] < y['start'] for x, y in zip(intervals, intervals[1:])), "Overlapping periods")
        return total, intervals

    def close_app(child):
        check(child in children and child.poll() is None, "Test client already exited")
        # WM_CLOSE via System.Diagnostics for this test's exact child process only.
        ps = ('$p = Get-Process -Id ' + str(child.pid) + ' -ErrorAction Stop; '
              'if($p.Path -ne $env:CLOCK_TEST_CLIENT -or !$p.Responding -or !$p.CloseMainWindow()){exit 3}')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden',
                                 '-Command', ps], env=dict(os.environ, CLOCK_TEST_CLIENT=str(exe)),
                                stdin=subprocess.DEVNULL, capture_output=True, startupinfo=startup, timeout=15)
        check(result.returncode == 0, "Window close request failed")
        check(child.wait(25) == 0, "Unclean client exit")

    try:
        first = start(exe)
        eventually(lambda: len(server.events) > 0 or first.poll() is not None, 35, "home startup")
        time.sleep(3)
        check(first.poll() is None, "Client startup failed")
        duplicate = start(exe)
        check(duplicate.wait(18) == 0 and first.poll() is None, "Duplicate activation")
        check(times()[0] == 0, "Phantom time while idle")
        log("cold-start-and-duplicate", seconds=0)
        if not ready_only:
            fixture1 = start(fixture)
            fixture2 = start(fixture)
            eventually(lambda: times()[0] >= 5, 40, "first checkpoint")
            a, spans = times()
            check(4 <= a <= 8 and len(spans) == 1, "Two processes must count once")
            check(fixture1.poll() is None and fixture2.poll() is None, "Fixture unexpectedly exited")
            log("two-simultaneous-processes", seconds=a)
            first.kill()
            first.wait(12)
            before = times()[0]
            time.sleep(6.5)
            check(times()[0] == before, "Data mutated during downtime")
            first = start(exe)
            eventually(lambda: times()[0] > before, 40, "post-crash checkpoint")
            b, spans = times()
            check(len(spans) == 2 and 4 <= b - before <= 8, "Downtime billed after restart")
            check(spans[1]['start'] - spans[0]['end'] >= 6, "Missing restart gap")
            log("abrupt-stop-and-restart", seconds=b, gap=spans[1]['start'] - spans[0]['end'])
            for proc in (fixture1, fixture2):
                proc.kill()
                proc.wait(8)
            stopped = int(time.time())
            time.sleep(6)
            c, spans = times()
            check(spans[-1]['end'] <= stopped + 1, "Counted time after exit")
            time.sleep(5.3)
            check(times()[0] == c, "Clock still running after process ended")
            log("process-exit", seconds=c, trailingLoss=stopped - spans[-1]['end'])
            fixture3 = start(fixture)
            eventually(lambda: times()[0] > c, 30, "third checkpoint")
            time.sleep(2)
            before_exit = times()[0]
            close_app(first)
            after_exit = times()[0]
            check(after_exit >= before_exit, "Clock went backwards on close")
            check(len(times()[1]) == 3, "Unexpected session merge")
            check((data / 'game_play_time.json.bak').is_file(), "Missing prior checkpoint")
            log("graceful-stop", seconds=after_exit, finalFlush=after_exit - before_exit)
            fixture3.kill()
            fixture3.wait(10)
            first = start(exe)
            time.sleep(8)
            check(first.poll() is None and times()[0] == after_exit, "Unexpected new session on relaunch")
        close_app(first)
        check('store' not in server.events and not (profile / 'CrashLog.txt').exists(), "Network or error log")
        log("PASS", seconds=times()[0])
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait(10)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('binary', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--startup-only', action='store_true')
    args = p.parse_args()
    exe, out = args.binary.resolve(), args.output.resolve()
    if exe.name != 'FufuLauncher.exe' or not exe.exists() or (
            not ('win-x64' in exe.parts and 'bin' in exe.parts) and 'package-checks' not in exe.parts):
        p.error('Expected a local test build or extracted acceptance package')
    out.mkdir(parents=True, exist_ok=False)
    fixture = out / ('FufuClock' + uuid.uuid4().hex[:10] + '.exe')
    if not args.startup_only:
        src = out / 'Idle.cs'
        src.write_text('class Idle { static void Main() { System.Threading.Thread.Sleep(150000); } }')
        csc = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc, '/nologo', '/target:winexe', '/out:' + str(fixture), src], check=True)
    with ThreadingHTTPServer(('127.0.0.1', 0), LocalFailures) as server:
        server.events = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            exercise(exe, out, server, fixture, args.startup_only)
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
