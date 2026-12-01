"""One-command symmetric HMD-simulation benchmark runner for 6-group matrix:
  Web (Unoptimized Base / Before bc232de / After main)
    vs.
  Native Unity (Unoptimized -museumUnopt / Before default / After -museumOpt)

Applies identical HMD rendering conditions (Quest 3 3664x1920 Stereo 2-eye IPD=0.064m,
unthrottled VSync) AND identical OS-kernel Windows Job Object CPU affinity & hard-cap
to BOTH NocturneMuseum.exe and Chrome (including all renderer/GPU child processes).
"""
import argparse
import ctypes
import functools
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from ctypes import wintypes
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import bench_chrome as bc  # noqa: E402

PROFILES = {
    'quest3-balanced': dict(label='Quest 3 均衡双目 (2880×1620 Stereo)', width=2880, height=1620, css_w=960, css_h=540, dpr=3, stereo=True, unthrottled=True),
    'quest3-native': dict(label='Quest 3 原生双目 (3664×1920 Stereo)', width=3664, height=1920, css_w=916, css_h=480, dpr=4, stereo=True, unthrottled=True),
    'desktop': dict(label='桌面基准 (960×540 Mono)', width=960, height=540, css_w=960, css_h=540, dpr=1, stereo=False, unthrottled=False),
}


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('PerProcessUserTimeLimit', ctypes.c_int64),
        ('PerJobUserTimeLimit', ctypes.c_int64),
        ('LimitFlags', wintypes.DWORD),
        ('MinimumWorkingSetSize', ctypes.c_size_t),
        ('MaximumWorkingSetSize', ctypes.c_size_t),
        ('ActiveProcessLimit', wintypes.DWORD),
        ('Affinity', ctypes.c_size_t),
        ('PriorityClass', wintypes.DWORD),
        ('SchedulingClass', wintypes.DWORD),
    ]


class _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('ControlFlags', wintypes.DWORD),
        ('CpuRate', wintypes.DWORD),  # 1..10000 => 0.01%..100% of total logical cores
    ]


class WindowsCpuLimiter:
    """Assigns any spawned process tree (Unity or Chrome) to identical CPU core count & hard cap."""

    def __init__(self, cpu_cores: int | None = None, cpu_cap_pct: float | None = None):
        self.enabled = (sys.platform == 'win32') and bool(cpu_cores or cpu_cap_pct)
        self.handle = None
        if not self.enabled:
            return
        k32 = ctypes.windll.kernel32
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        h = k32.CreateJobObjectW(None, None)
        if not h:
            raise OSError('CreateJobObjectW failed')
        self.handle = h
        if cpu_cores and cpu_cores > 0:
            info = _JOBOBJECT_BASIC_LIMIT_INFORMATION()
            info.LimitFlags = 0x10  # JOB_OBJECT_LIMIT_AFFINITY
            info.Affinity = (1 << cpu_cores) - 1
            if not k32.SetInformationJobObject(h, 2, ctypes.byref(info), ctypes.sizeof(info)):
                raise OSError(f'SetInformationJobObject(Affinity) failed: {ctypes.get_last_error()}')
        if cpu_cap_pct and 0.1 <= cpu_cap_pct <= 100.0:
            rate = _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
            rate.ControlFlags = 0x1 | 0x4  # ENABLE | HARD_CAP
            rate.CpuRate = max(1, min(10000, int(round(cpu_cap_pct * 100))))
            if not k32.SetInformationJobObject(h, 15, ctypes.byref(rate), ctypes.sizeof(rate)):
                raise OSError(f'SetInformationJobObject(CpuRate) failed: {ctypes.get_last_error()}')

    def assign(self, pid: int):
        if not self.enabled or not self.handle:
            return
        k32 = ctypes.windll.kernel32
        ph = k32.OpenProcess(0x0100 | 0x0001, False, pid)
        if ph:
            try:
                k32.AssignProcessToJobObject(self.handle, ph)
            finally:
                k32.CloseHandle(ph)

    def close(self):
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_dir_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def extract_before_web(commit: str = 'bc232de') -> Path:
    """Extract original commit's web/ folder and inject ONLY stereo/viewport measurement hooks."""
    tmp = Path(tempfile.mkdtemp(prefix='nocturne-before-'))
    tar_proc = subprocess.run(
        ['git', '-C', str(ROOT), 'archive', commit, 'web'],
        stdout=subprocess.PIPE, check=True
    )
    subprocess.run(['tar', '-xf', '-', '-C', str(tmp)], input=tar_proc.stdout, check=True)
    main_js = tmp / 'web' / 'src' / 'main.js'
    src = main_js.read_text(encoding='utf-8')

    s1 = "renderer.setPixelRatio(query.has('bench')?1:Math.min(devicePixelRatio,1.6));"
    r1 = "renderer.setPixelRatio(Number(query.get('dpr'))||(query.has('bench')?1:Math.min(devicePixelRatio,1.6)));"
    s2 = "if(query.has('bench')){stage.style.width='960px';stage.style.height='540px';}"
    r2 = "if(query.has('bench')){stage.style.width=(query.get('w')||'960')+'px';stage.style.height=(query.get('h')||'540')+'px';}"
    s3 = "const scene=new T.Scene(),rig=new T.Group(),cam=new T.PerspectiveCamera(42,1,.04,80);"
    r3 = s3 + "\n  const _stereo=query.get('stereo')==='1',_scam=new T.StereoCamera();_scam.eyeSep=0.064;"
    s4 = "gpu.begin(row);renderer.render(scene,cam);gpu.end();"
    r4 = (
        "gpu.begin(row);if(_stereo&&!renderer.xr.isPresenting){"
        "const _w=canvas.clientWidth,_h=canvas.clientHeight,_hw=Math.floor(_w/2);"
        "cam.updateMatrixWorld();_scam.aspect=_hw/Math.max(1,_h);_scam.update(cam);"
        "renderer.setScissorTest(true);"
        "renderer.setScissor(0,0,_hw,_h);renderer.setViewport(0,0,_hw,_h);renderer.render(scene,_scam.cameraL);"
        "renderer.setScissor(_hw,0,_w-_hw,_h);renderer.setViewport(_hw,0,_w-_hw,_h);renderer.render(scene,_scam.cameraR);"
        "renderer.setScissorTest(false);renderer.setViewport(0,0,_w,_h);"
        "}else renderer.render(scene,cam);gpu.end();"
    )
    for old, new in ((s1, r1), (s2, r2), (s3, r3), (s4, r4)):
        assert old in src, f'Expected hook not found in {commit}:web/src/main.js: {old}'
        src = src.replace(old, new, 1)
    main_js.write_text(src, encoding='utf-8')
    return tmp


def run_unity_trial(exe: Path, label: str, extra_args: list[str], prof: dict, seconds: int, out_file: Path, limiter: WindowsCpuLimiter):
    cmd = [
        str(exe),
        '-museumBench',
        '-screen-width', '960',
        '-screen-height', '540',
        '-screen-fullscreen', '0',
        '-museumRes', f"{prof['width']}x{prof['height']}",
        '-museumDuration', str(seconds),
        '-museumOut', str(out_file),
        *extra_args,
    ]
    if prof['stereo']:
        cmd.append('-museumStereo')
    if prof['unthrottled']:
        cmd.append('-museumUnthrottled')
    proc = subprocess.Popen(cmd)
    limiter.assign(proc.pid)
    ret = proc.wait(timeout=seconds + 120)
    if ret != 0 or not out_file.exists():
        raise RuntimeError(f'Unity trial failed (exit={ret}, out={out_file})')
    data = json.loads(out_file.read_text(encoding='utf-8-sig'))
    dts = [f['dt'] for f in data['frames'] if f.get('dt', 0) > 0]
    fps = 1000.0 / (sum(dts) / len(dts))
    over72 = 100.0 * sum(1 for x in dts if x > 1000.0 / 72.0) / len(dts)
    cpus = [f['cpu'] for f in data['frames'] if f.get('cpu', -1) >= 0]
    gpus = [f['gpu'] for f in data['frames'] if f.get('gpu', -1) >= 0]
    c_avg = sum(cpus) / len(cpus) if cpus else -1
    g_avg = sum(gpus) / len(gpus) if gpus else -1
    print(f"  {label:11s} [{out_file.name}] {data['width']}x{data['height']} stereo={data.get('stereo')} | frames={len(dts)} FPS={fps:.2f} over72Hz={over72:.1f}% CPU={c_avg:.2f}ms GPU={g_avg:.2f}ms", flush=True)


def run_web_trial(base_url: str, browser: str, tag_label: str, query_str: str, prof: dict, seconds: int, out_file: Path, limiter: WindowsCpuLimiter):
    q = f"{query_str}&bench=1&w={prof['css_w']}&h={prof['css_h']}&dpr={prof['dpr']}&stereo={1 if prof['stereo'] else 0}"
    orig_popen = subprocess.Popen

    def limited_popen(*args, **kwargs):
        p = orig_popen(*args, **kwargs)
        limiter.assign(p.pid)
        return p

    subprocess.Popen = limited_popen
    try:
        cdp, cleanup = bc.run_browser_session(base_url + '?' + q, browser, unthrottled=prof['unthrottled'])
    finally:
        subprocess.Popen = orig_popen

    try:
        val = cdp.eval(f'museum.begin({seconds})')
        val['condition'] = tag_label
        val['profile'] = prof['label']
        val['duration_s'] = seconds
        val.setdefault('flags', {})['stereo'] = prof['stereo']
        out_file.write_bytes(gzip.compress(json.dumps(val).encode('utf-8')))
        s = val['summary']
        dts = [f['dt'] for f in val['frames'] if f.get('dt', 0) > 0]
        over72 = 100.0 * sum(1 for x in dts if x > 1000.0 / 72.0) / len(dts)
        print(
            f"  {tag_label:11s} [{out_file.name}] {val['width']}x{val['height']} stereo={prof['stereo']} | "
            f"frames={len(dts)} FPS={s['fps']:.2f} over72Hz={over72:.1f}% CPU={s['cpu_ms']:.2f}ms GPU={s['gpu_ms'] or 0:.2f}ms draws={s['draws']:.1f}",
            flush=True
        )
    finally:
        cleanup()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--profile', choices=list(PROFILES.keys()), default='quest3-native')
    p.add_argument('--unity-exe', type=Path, default=ROOT / 'unity/Build/NocturneMuseum.exe')
    p.add_argument('--web-only', action='store_true')
    p.add_argument('--include-before', action='store_true', help='Benchmark full 6-group matrix (Unopt / Before / After for BOTH Web and Unity)')
    p.add_argument('--reps', type=int, default=3)
    p.add_argument('--seconds', type=int, default=24)
    p.add_argument('--cpu-cores', type=int, default=None, help='Symmetric OS CPU core affinity for BOTH Unity and Chrome')
    p.add_argument('--cpu-cap-pct', type=float, default=None, help='Symmetric OS CPU hard-cap %% of total logical cores')
    p.add_argument('--out-dir', type=Path, default=None)
    p.add_argument('--report', type=Path, default=None)
    a = p.parse_args()

    prof = PROFILES[a.profile]
    tag = a.profile + (f'-c{a.cpu_cores}' if a.cpu_cores else '') + (f'-cap{str(a.cpu_cap_pct).replace(".", "p")}' if a.cpu_cap_pct else '')
    out_dir = a.out_dir or (ROOT / 'results' / 'hmd-sim' / tag)
    out_dir.mkdir(parents=True, exist_ok=True)

    cap_desc = []
    if a.cpu_cores:
        cap_desc.append(f'OS对称{a.cpu_cores}核亲和')
    if a.cpu_cap_pct:
        cap_desc.append(f'OS对称CPU硬上限{a.cpu_cap_pct}%')
    label = prof['label'] + (' · ' + ', '.join(cap_desc) if cap_desc else '')
    print(f'=== 模拟头显基准评测: {label} ({a.reps} 轮 × {a.seconds}s) ===', flush=True)

    if not a.web_only and not a.unity_exe.exists():
        raise SystemExit(f'未找到 Unity Player: {a.unity_exe}')

    limiter = WindowsCpuLimiter(a.cpu_cores, a.cpu_cap_pct)
    browser = bc.find_browser()
    srv_after, port_after = start_dir_server(ROOT / 'web')
    url_after = f'http://127.0.0.1:{port_after}/'
    before_tmp = None
    srv_before = None
    url_before = None
    if a.include_before:
        before_tmp = extract_before_web('bc232de')
        srv_before, port_before = start_dir_server(before_tmp / 'web')
        url_before = f'http://127.0.0.1:{port_before}/'

    buckets = {
        'web_base': [], 'web_before': [], 'web_after': [],
        'unity_base': [], 'unity_before': [], 'unity_after': [],
    }
    try:
        for rep in range(1, a.reps + 1):
            print(f'\n--- 第 {rep}/{a.reps} 轮 ---', flush=True)
            if a.include_before:
                f_wb = out_dir / f'web-base-{rep}.json.gz'
                run_web_trial(url_before, browser, 'WebBase', 'preset=base', prof, a.seconds, f_wb, limiter)
                buckets['web_base'].append(f_wb)

                f_wbf = out_dir / f'web-before-{rep}.json.gz'
                run_web_trial(url_before, browser, 'WebBefore', 'preset=opt', prof, a.seconds, f_wbf, limiter)
                buckets['web_before'].append(f_wbf)

            f_wa = out_dir / f'web-after-{rep}.json.gz'
            run_web_trial(url_after, browser, 'WebAfter', 'preset=opt&via=0', prof, a.seconds, f_wa, limiter)
            buckets['web_after'].append(f_wa)

            if not a.web_only:
                if a.include_before:
                    f_ub = out_dir / f'unity-base-{rep}.json'
                    run_unity_trial(a.unity_exe, 'UnityBase', ['-museumUnopt'], prof, a.seconds, f_ub, limiter)
                    buckets['unity_base'].append(f_ub)

                    f_ubf = out_dir / f'unity-before-{rep}.json'
                    run_unity_trial(a.unity_exe, 'UnityBefore', [], prof, a.seconds, f_ubf, limiter)
                    buckets['unity_before'].append(f_ubf)

                f_ua = out_dir / f'unity-after-{rep}.json'
                run_unity_trial(a.unity_exe, 'UnityAfter', ['-museumOpt'], prof, a.seconds, f_ua, limiter)
                buckets['unity_after'].append(f_ua)
    finally:
        srv_after.shutdown()
        if srv_before:
            srv_before.shutdown()
        if before_tmp:
            shutil.rmtree(before_tmp, ignore_errors=True)
        limiter.close()

    if buckets['unity_after']:
        cmd = [
            sys.executable, str(ROOT / 'scripts' / 'compare_native.py'),
            *[str(x) for x in buckets['unity_after']],
            '--web', *[str(x) for x in buckets['web_after']],
            '--out', str(out_dir / 'hmd-comparison.csv'),
            '--report', str(a.report or (ROOT / 'docs' / '原生Unity与WebXR模拟头显对比报告.md')),
            '--chart', str(out_dir / 'hmd-comparison.png'),
            '--profile-label', label,
        ]
        if buckets['web_base']:
            cmd.extend(['--web-base', *[str(x) for x in buckets['web_base']]])
        if buckets['web_before']:
            cmd.extend(['--web-before', *[str(x) for x in buckets['web_before']]])
        if buckets['unity_base']:
            cmd.extend(['--unity-base', *[str(x) for x in buckets['unity_base']]])
        if buckets['unity_before']:
            cmd.extend(['--unity-before', *[str(x) for x in buckets['unity_before']]])
        subprocess.run(cmd, check=True)
    else:
        print(f'\nWeb-only 模拟头显采样完成，结果保存于: {out_dir}')


if __name__ == '__main__':
    main()
