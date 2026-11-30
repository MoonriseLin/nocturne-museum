"""One-command symmetric HMD-simulation benchmark runner for Native Unity vs. WebXR on Windows.
Supports:
  1. HMD Rendering Simulation: Stereo 2-eye rendering (IPD 0.064m), exact Quest 3 pixel budgets
     (2880x1620 or 3664x1920), and unthrottled VSync for measuring true frame-budget headroom.
  2. Symmetric HMD Performance Simulation (Windows Job Object):
     Applies identical OS-kernel CPU core affinity (--cpu-cores) and CPU hard-cap percentage
     (--cpu-cap-pct) to BOTH NocturneMuseum.exe and Chrome (including all child GPU/renderer
     processes), simulating mobile XR SoC limits fairly across both engines.

Examples:
  # Verify Web HMD-sim before Unity is built:
  python scripts/run_hmd_sim.py --web-only --profile quest3-native --reps 1 --seconds 8

  # Full Native Unity vs. WebXR comparison (Quest 3 native stereo + 4-core 35% mobile CPU cap):
  python scripts/run_hmd_sim.py --unity-exe unity/Build/NocturneMuseum.exe --profile quest3-native --cpu-cores 4 --cpu-cap-pct 35 --reps 3
"""
import argparse
import ctypes
import gzip
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import bench_chrome as bc  # noqa: E402

PROFILES = {
    # Exact drawingBuffer = css_w * dpr x css_h * dpr (fits inside 1440x960 headless window)
    'quest3-balanced': dict(label='Quest 3 均衡双目 (2880×1620 Stereo)', width=2880, height=1620, css_w=960, css_h=540, dpr=3, stereo=True, unthrottled=True),
    'quest3-native': dict(label='Quest 3 原生双目 (3664×1920 Stereo)', width=3664, height=1920, css_w=916, css_h=480, dpr=4, stereo=True, unthrottled=True),
    'desktop': dict(label='桌面基准 (960×540 Mono)', width=960, height=540, css_w=960, css_h=540, dpr=1, stereo=False, unthrottled=False),
}


# --- Windows Job Object for symmetric OS-level CPU affinity & CPU hard-cap ---
class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount', 'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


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
        ('CpuRate', wintypes.DWORD),  # 1..10000 => 0.01%..100%
    ]


class WindowsCpuLimiter:
    """Assigns any spawned process tree (Unity or Chrome) to identical CPU core count & hard cap."""

    def __init__(self, cpu_cores: int | None = None, cpu_cap_pct: int | None = None):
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
            # JobObjectBasicLimitInformation = 2, JOB_OBJECT_LIMIT_AFFINITY = 0x10
            info = _JOBOBJECT_BASIC_LIMIT_INFORMATION()
            info.LimitFlags = 0x10
            info.Affinity = (1 << cpu_cores) - 1
            if not k32.SetInformationJobObject(h, 2, ctypes.byref(info), ctypes.sizeof(info)):
                raise OSError(f'SetInformationJobObject(Affinity) failed: {ctypes.get_last_error()}')
        if cpu_cap_pct and 1 <= cpu_cap_pct <= 100:
            # JobObjectCpuRateControlInformation = 15, ENABLE (0x1) | HARD_CAP (0x4)
            rate = _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
            rate.ControlFlags = 0x1 | 0x4
            rate.CpuRate = int(cpu_cap_pct * 100)
            if not k32.SetInformationJobObject(h, 15, ctypes.byref(rate), ctypes.sizeof(rate)):
                raise OSError(f'SetInformationJobObject(CpuRate) failed: {ctypes.get_last_error()}')

    def assign(self, pid: int):
        if not self.enabled or not self.handle:
            return
        k32 = ctypes.windll.kernel32
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_TERMINATE = 0x0001
        ph = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if ph:
            try:
                k32.AssignProcessToJobObject(self.handle, ph)
            finally:
                k32.CloseHandle(ph)

    def close(self):
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def run_unity_trial(exe: Path, prof: dict, seconds: int, out_file: Path, limiter: WindowsCpuLimiter):
    cmd = [
        str(exe),
        '-museumBench',
        '-screen-width', '960',
        '-screen-height', '540',
        '-screen-fullscreen', '0',
        '-museumRes', f"{prof['width']}x{prof['height']}",
        '-museumDuration', str(seconds),
        '-museumOut', str(out_file),
    ]
    if prof['stereo']:
        cmd.append('-museumStereo')
    if prof['unthrottled']:
        cmd.append('-museumUnthrottled')
    proc = subprocess.Popen(cmd)
    limiter.assign(proc.pid)
    ret = proc.wait(timeout=seconds + 90)
    if ret != 0 or not out_file.exists():
        raise RuntimeError(f'Unity trial failed (exit={ret}, out={out_file})')
    data = json.loads(out_file.read_text(encoding='utf-8-sig'))
    dts = [f['dt'] for f in data['frames'] if f.get('dt', 0) > 0]
    fps = 1000.0 / (sum(dts) / len(dts))
    over72 = 100.0 * sum(1 for x in dts if x > 1000.0 / 72.0) / len(dts)
    print(f"  Unity [{out_file.name}] {data['width']}x{data['height']} stereo={data.get('stereo')} | frames={len(dts)} FPS={fps:.2f} over72Hz={over72:.1f}%")


def run_web_trial(base_url: str, browser: str, preset: str, prof: dict, seconds: int, out_file: Path, limiter: WindowsCpuLimiter):
    q = f"preset={preset}&via=0&bench=1&w={prof['css_w']}&h={prof['css_h']}&dpr={prof['dpr']}&stereo={1 if prof['stereo'] else 0}"
    # Patch subprocess.Popen temporarily so Chrome enters the same Windows Job Object!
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
        val['condition'] = preset
        val['profile'] = prof['label']
        val['duration_s'] = seconds
        out_file.write_bytes(gzip.compress(json.dumps(val).encode('utf-8')))
        s = val['summary']
        print(
            f"  Web-{preset:4s} [{out_file.name}] {val['width']}x{val['height']} stereo={val['flags']['stereo']} | "
            f"frames={s['frames']} FPS={s['fps']:.2f} (P90={s['fps_p90']:.2f}) FT_P95={s['ft_p95_ms']:.2f}ms "
            f"over72Hz={s['over_72hz_pct']:.1f}% CPU={s['cpu_ms']:.2f}ms GPU={s['gpu_ms'] or 0:.2f}ms"
        )
    finally:
        cleanup()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--profile', choices=list(PROFILES.keys()), default='quest3-native')
    p.add_argument('--unity-exe', type=Path, default=ROOT / 'unity/Build/NocturneMuseum.exe')
    p.add_argument('--web-only', action='store_true')
    p.add_argument('--reps', type=int, default=3)
    p.add_argument('--seconds', type=int, default=24)
    p.add_argument('--cpu-cores', type=int, default=None, help='Symmetric OS CPU core limit for BOTH Unity and Chrome (e.g. 2 or 4)')
    p.add_argument('--cpu-cap-pct', type=int, default=None, help='Symmetric OS CPU hard-cap %% for BOTH Unity and Chrome (e.g. 35)')
    p.add_argument('--out-dir', type=Path, default=None)
    a = p.parse_args()

    prof = PROFILES[a.profile]
    tag = a.profile + (f'-c{a.cpu_cores}' if a.cpu_cores else '') + (f'-cap{a.cpu_cap_pct}' if a.cpu_cap_pct else '')
    out_dir = a.out_dir or (ROOT / 'results' / 'hmd-sim' / tag)
    out_dir.mkdir(parents=True, exist_ok=True)

    cap_desc = []
    if a.cpu_cores:
        cap_desc.append(f'CPU={a.cpu_cores}核亲和')
    if a.cpu_cap_pct:
        cap_desc.append(f'CPU上限={a.cpu_cap_pct}%')
    label = prof['label'] + (' · ' + ', '.join(cap_desc) if cap_desc else '')
    print(f'=== 模拟头显基准评测: {label} ({a.reps} 轮 × {a.seconds}s) ===')

    if not a.web_only and not a.unity_exe.exists():
        raise SystemExit(
            f'未找到 Unity Player: {a.unity_exe}\n'
            '请先在 Unity 中打开 unity/ 目录并执行菜单 Museum → Build Desktop Player，或传入 --web-only 先测 Web 端。'
        )

    limiter = WindowsCpuLimiter(a.cpu_cores, a.cpu_cap_pct)
    browser = bc.find_browser()
    server, port = bc.start_server()
    base_url = f'http://127.0.0.1:{port}/'
    unity_files, web_full_files, web_base_files = [], [], []
    try:
        for rep in range(1, a.reps + 1):
            print(f'\n--- 第 {rep}/{a.reps} 轮 ---')
            wf = out_dir / f'web-full-{rep}.json.gz'
            run_web_trial(base_url, browser, 'opt', prof, a.seconds, wf, limiter)
            web_full_files.append(wf)

            wb = out_dir / f'web-base-{rep}.json.gz'
            run_web_trial(base_url, browser, 'base', prof, a.seconds, wb, limiter)
            web_base_files.append(wb)

            if not a.web_only:
                uf = out_dir / f'unity-{rep}.json'
                run_unity_trial(a.unity_exe, prof, a.seconds, uf, limiter)
                unity_files.append(uf)
    finally:
        server.shutdown()
        limiter.close()

    if unity_files:
        cmd = [
            sys.executable, str(ROOT / 'scripts' / 'compare_native.py'),
            *[str(x) for x in unity_files],
            '--web', *[str(x) for x in web_full_files],
            '--web-base', *[str(x) for x in web_base_files],
            '--out', str(out_dir / 'hmd-comparison.csv'),
            '--report', str(ROOT / 'docs' / '原生Unity与WebXR模拟头显对比报告.md'),
            '--profile-label', label,
        ]
        subprocess.run(cmd, check=True)
    else:
        print(f'\nWeb-only 模拟头显采样完成，结果保存于: {out_dir}')


if __name__ == '__main__':
    main()
