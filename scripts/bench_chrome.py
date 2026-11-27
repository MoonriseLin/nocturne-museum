"""Zero-dependency Chrome/Edge CDP verifier and throttled/stress benchmark runner.
Works on Windows/Linux/macOS with Python standard library + local Chrome or Edge (no Node.js required).
Starts an internal loopback HTTP server for web/ so it runs self-contained in one command.

Examples:
  python scripts/bench_chrome.py --mode verify
  python scripts/bench_chrome.py --mode interact --seconds 8
  python scripts/bench_chrome.py --mode stress --cpu-throttle 6 --unthrottled --seconds 8
"""
import argparse
import base64
import functools
import gzip
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / 'web'
OUT_DIR = ROOT / 'results'


def find_browser() -> str:
    env = os.environ.get('CHROME') or os.environ.get('EDGE')
    if env and Path(env).exists():
        return env
    candidates = [
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        '/usr/bin/microsoft-edge',
        '/usr/bin/google-chrome',
        '/usr/bin/chromium',
    ]
    for p in candidates:
        if Path(p).exists():
            return p
    for name in ('chrome', 'msedge', 'google-chrome', 'chromium'):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError('Could not locate Chrome or Edge executable. Set CHROME or EDGE env var.')


class MinimalCDP:
    """Minimal RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str):
        assert ws_url.startswith('ws://')
        rest = ws_url[5:]
        host_port, path = rest.split('/', 1)
        host, port = host_port.split(':')
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f'GET /{path} HTTP/1.1\r\n'
            f'Host: {host_port}\r\n'
            f'Upgrade: websocket\r\n'
            f'Connection: Upgrade\r\n'
            f'Sec-WebSocket-Key: {key}\r\n'
            f'Sec-WebSocket-Version: 13\r\n\r\n'
        )
        self.sock.sendall(req.encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            buf += self.sock.recv(4096)
        assert b'101' in buf.split(b'\r\n', 1)[0], f'WebSocket handshake failed: {buf[:200]}'
        self._buf = buf.split(b'\r\n\r\n', 1)[1]
        self._id = 0
        self.console_errors: list[str] = []

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError('CDP socket closed')
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_text(self, text: str):
        payload = text.encode('utf-8')
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack('!H', length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack('!Q', length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_frame(self) -> str:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack('!H', self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack('!Q', self._recv_exact(8))[0]
            payload = self._recv_exact(length)
            if opcode == 0x8:
                raise EOFError('CDP closed')
            if opcode == 0x9:  # ping -> pong
                self.sock.sendall(bytes([0x8A, 0x80]) + b'\x00\x00\x00\x00')
                continue
            if opcode in (0x1, 0x0):
                return payload.decode('utf-8')

    def send(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        self._send_text(json.dumps({'id': cid, 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(self._recv_frame())
            if msg.get('method') == 'Runtime.exceptionThrown':
                self.console_errors.append(str(msg.get('params', {}).get('exceptionDetails', {}).get('text', 'exception')))
            if msg.get('method') == 'Log.entryAdded':
                entry = msg.get('params', {}).get('entry', {})
                if entry.get('level') == 'error':
                    self.console_errors.append(entry.get('text', 'log error'))
            if msg.get('id') == cid:
                if 'error' in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get('result', {})

    def eval(self, expr: str, await_promise: bool = True):
        res = self.send('Runtime.evaluate', {
            'expression': expr,
            'returnByValue': True,
            'awaitPromise': await_promise
        })
        if 'exceptionDetails' in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get('result', {}).get('value')

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(WEB_DIR))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def run_browser_session(url: str, browser_path: str, cpu_throttle: int = 1, net_profile: str = '', unthrottled: bool = False):
    user_dir = tempfile.mkdtemp(prefix='nocturne-cdp-')
    # Pick a free debugging port
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        dbg_port = s.getsockname()[1]

    args = [
        browser_path,
        '--headless=new',
        f'--remote-debugging-port={dbg_port}',
        '--remote-allow-origins=*',
        f'--user-data-dir={user_dir}',
        '--window-size=1440,960',
        '--no-first-run',
        '--no-default-browser-check',
        '--enable-precise-memory-info',
        '--disable-background-timer-throttling',
        '--disable-renderer-backgrounding',
        '--autoplay-policy=no-user-gesture-required',
    ]
    if unthrottled:
        args.extend(['--disable-frame-rate-limit', '--disable-gpu-vsync'])
    args.append('about:blank')

    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws_url = None
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{dbg_port}/json/list', timeout=1) as r:
                tabs = json.loads(r.read().decode())
            page_tabs = [t for t in tabs if t.get('type') == 'page' and 'webSocketDebuggerUrl' in t]
            if page_tabs:
                ws_url = page_tabs[0]['webSocketDebuggerUrl']
                break
        except Exception:
            time.sleep(0.2)
    if not ws_url:
        proc.terminate()
        raise RuntimeError('Chrome CDP failed to start within 15s')

    cdp = MinimalCDP(ws_url)
    cdp.send('Page.enable')
    cdp.send('Runtime.enable')
    cdp.send('Network.enable')
    cdp.send('Network.setCacheDisabled', {'cacheDisabled': True})
    if cpu_throttle > 1:
        cdp.send('Emulation.setCPUThrottlingRate', {'rate': cpu_throttle})
    if net_profile == 'fast3g':
        cdp.send('Network.emulateNetworkConditions', {
            'offline': False, 'latency': 150,
            'downloadThroughput': int(1.6 * 1024 * 1024 / 8),
            'uploadThroughput': int(750 * 1024 / 8)
        })
    elif net_profile == 'mobile10m':
        cdp.send('Network.emulateNetworkConditions', {
            'offline': False, 'latency': 40,
            'downloadThroughput': int(10 * 1024 * 1024 / 8),
            'uploadThroughput': int(5 * 1024 * 1024 / 8)
        })
    cdp.send('Page.navigate', {'url': url})

    # Wait for museum.ready
    t0 = time.time()
    while time.time() - t0 < 25:
        ready = cdp.eval('Boolean(window.museum && (window.museum.ready || window.museum.errors.length))', False)
        if ready:
            break
        time.sleep(0.15)
    errs = cdp.eval('window.museum ? window.museum.errors : ["museum missing"]', False)
    if errs:
        raise RuntimeError(f'Museum runtime errors: {errs}')

    def cleanup():
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)

    return cdp, cleanup


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--mode', choices=['verify', 'interact', 'stress'], default='verify')
    p.add_argument('--seconds', type=int, default=8)
    p.add_argument('--cpu-throttle', type=int, default=1)
    p.add_argument('--net', choices=['', 'fast3g', 'mobile10m'], default='')
    p.add_argument('--unthrottled', action='store_true')
    p.add_argument('--save', action='store_true')
    a = p.parse_args()

    browser = find_browser()
    server, port = start_server()
    base = f'http://127.0.0.1:{port}/'
    try:
        if a.mode == 'verify':
            cdp, cleanup = run_browser_session(base + '?preset=opt&bench=1', browser)
            try:
                st0 = cdp.eval('museum.state()', False)
                assert st0['hall'] == 0 and not st0['held'], f'Initial state unexpected: {st0}'
                # 1. Pick Celestial Orrery -> plinth Socket preview must light up
                cdp.eval('document.getElementById("inspect").click()', False)
                time.sleep(0.25)
                st1 = cdp.eval('museum.state()', False)
                assert st1['held'] and st1['socketActive'], f'Expected held + plinth socketActive: {st1}'
                # 2. Release -> snaps back
                cdp.eval('document.getElementById("inspect").click()', False)
                time.sleep(0.35)
                st2 = cdp.eval('museum.state()', False)
                assert not st2['held'], f'Expected released: {st2}'
                # 3. Activate Ring Assembly mode -> outer ring detached & ring socket glows
                cdp.eval('museum.setRingMode(true)')
                time.sleep(0.25)
                st3 = cdp.eval('museum.state()', False)
                assert st3['ringMode'] and st3['socketActive'], f'Expected ringMode + ring socketActive: {st3}'
                # 4. Run real-picking interaction benchmark (5s)
                cdp.eval('museum.setRingMode(false, true)')
                res = cdp.eval(f'museum.beginInteraction({a.seconds})')
                it = res['interaction']
                s = res['summary']
                assert it['pick_hits'] == 2 and it['pick_misses'] == 0, f'Pick verification failed: {it}'
                assert it['snap_count'] == 2 and it['ring_pick_hit'] and it['ring_snap_ok'], f'Snap/ring failed: {it}'
                print(
                    f"VERIFY PASS | frames={s['frames']} fps={s['fps']:.2f} ft_p95={s['ft_p95_ms']:.2f}ms "
                    f"cpu={s['cpu_ms']:.2f}ms | picks={it['pick_hits']}/{it['pick_attempts']} misses={it['pick_misses']} "
                    f"snaps={it['snap_count']} pick_eval={it['pick_eval_ms_mean']:.2f}ms"
                )
            finally:
                cleanup()

            # 5. Also verify stereo + 2x DPR stress mode boots cleanly
            cdp2, cleanup2 = run_browser_session(base + '?preset=opt&bench=1&stress=1&stereo=1', browser)
            try:
                env = cdp2.eval('museum.environment', False)
                assert env['stereo'] and env['stress'] and env['pixelRatio'] == 2, f'Stress env mismatch: {env}'
                print(f"STRESS BOOT PASS | pixelRatio={env['pixelRatio']} stereo={env['stereo']} gpu={env['gpu']}")
            finally:
                cleanup2()
            return

        if a.mode in ('interact', 'stress'):
            cases = [('base', 'preset=base'), ('full', 'preset=opt')]
            extra = '&stress=1&stereo=1' if a.mode == 'stress' else ''
            for name, q in cases:
                cdp, cleanup = run_browser_session(
                    base + '?' + q + '&bench=1' + extra,
                    browser,
                    cpu_throttle=a.cpu_throttle,
                    net_profile=a.net,
                    unthrottled=a.unthrottled
                )
                try:
                    if a.mode == 'interact':
                        val = cdp.eval(f'museum.beginInteraction({a.seconds})')
                    else:
                        val = cdp.eval(f'museum.begin({a.seconds})')
                    val['condition'] = name
                    val['cpu_throttle'] = a.cpu_throttle
                    val['net_profile'] = a.net or 'loopback'
                    val['unthrottled'] = a.unthrottled
                    s = val['summary']
                    extra_txt = ''
                    if 'interaction' in val:
                        it = val['interaction']
                        extra_txt = f" | picks={it['pick_hits']}/{it['pick_attempts']} misses={it['pick_misses']} snaps={it['snap_count']} pick={it['pick_eval_ms_mean']:.2f}ms"
                    print(
                        f"{a.mode.upper()} [{name:4s}] cpu_x{a.cpu_throttle} | "
                        f"FPS={s['fps']:.2f} (P90={s['fps_p90']:.2f}) | FT_P95={s['ft_p95_ms']:.2f}ms | "
                        f"over72Hz={s['over_72hz_pct']:.1f}% | CPU={s['cpu_ms']:.2f}ms | draws={s['draws']:.1f} | tris={s['triangles']:.0f}{extra_txt}"
                    )
                    if a.save:
                        tag = f"{a.mode}-{name}" + (f"-cpu{a.cpu_throttle}" if a.cpu_throttle > 1 else '')
                        out_path = OUT_DIR / f'{tag}.json.gz'
                        out_path.write_bytes(gzip.compress(json.dumps(val).encode('utf-8')))
                        print(f'  saved -> {out_path}')
                finally:
                    cleanup()
    finally:
        server.shutdown()


if __name__ == '__main__':
    main()
