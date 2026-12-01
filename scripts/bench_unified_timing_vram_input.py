"""Grade-A Pure-Software Cross-Engine Metrology Suite (Datasets 2, 3, 4):
  - Dataset 2: Unified-boundary CPU/GPU frame time, Cold & Scene First-Frame time,
               Hall-Switch time, and GPU Valid Sample Rate (%) across WebXR & Native Unity.
  - Dataset 3: Synchronized real hardware GPU VRAM (Windows WDDM Dedicated & Shared Usage
               per exact process tree PID) at identical scene checkpoints (Hall 1 / 2 / 3 & Peak).
  - Dataset 4: Unified-boundary Software Input-Response Latency (20 alternating real-raycast
               Pick/Release events x 3 reps = 60 samples per condition, identical start & end).
"""
import argparse
import csv
import gzip
import json
import math
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import bench_chrome as bc  # noqa: E402
import run_hmd_sim as hmd  # noqa: E402
from stats_analysis import mann_whitney_u  # noqa: E402

OUT_DIR = ROOT / 'results' / 'grade-a'
EXE = ROOT / 'unity' / 'Build' / 'NocturneMuseum.exe'
PROF = hmd.PROFILES['quest3-native']


def get_process_tree_pids(root_pid: int) -> set[int]:
    """Return root_pid plus all descendant PIDs on Windows using PowerShell CIM."""
    ps = (
        f"$all = Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId;"
        f"$set = New-Object System.Collections.Generic.HashSet[int];"
        f"[void]$set.Add({root_pid});"
        f"$changed = $true;"
        f"while($changed){{$changed=$false; foreach($p in $all){{ if($set.Contains([int]$p.ParentProcessId) -and -not $set.Contains([int]$p.ProcessId)){{[void]$set.Add([int]$p.ProcessId);$changed=$true}} }}}};"
        f"$set -join ','"
    )
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=10)
    pids = set()
    for tok in r.stdout.strip().split(','):
        if tok.strip().isdigit():
            pids.add(int(tok.strip()))
    return pids or {root_pid}


def query_wddm_vram_mib(pids: set[int]) -> dict:
    """Query exact per-PID WDDM Dedicated & Shared GPU VRAM (MiB) via Windows Performance Counters."""
    pid_list = ','.join(str(p) for p in sorted(pids))
    ps = (
        f"$pids = @({pid_list});"
        f"$ded = 0.0; $shr = 0.0; $matched = @();"
        f"$c1 = (Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples;"
        f"$c2 = (Get-Counter '\\GPU Process Memory(*)\\Shared Usage' -ErrorAction SilentlyContinue).CounterSamples;"
        f"foreach($s in $c1){{ if($s.Path -match 'pid_(\\d+)_'){{ $id=[int]$Matches[1]; if($pids -contains $id){{ $ded += $s.CookedValue; $matched += $id }} }} }};"
        f"foreach($s in $c2){{ if($s.Path -match 'pid_(\\d+)_'){{ $id=[int]$Matches[1]; if($pids -contains $id){{ $shr += $s.CookedValue }} }} }};"
        f"Write-Output (([math]::Round($ded/1048576,2)).ToString() + ',' + ([math]::Round($shr/1048576,2)).ToString() + ',' + (($matched | Select-Object -Unique) -join ';'))"
    )
    r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=15)
    parts = r.stdout.strip().splitlines()[-1].split(',') if r.stdout.strip() else ['0', '0', '']
    return {
        'dedicated_mib': float(parts[0]) if parts[0] else 0.0,
        'shared_mib': float(parts[1]) if len(parts) > 1 and parts[1] else 0.0,
        'matched_pids': [int(x) for x in parts[2].split(';') if x.isdigit()] if len(parts) > 2 else [],
    }


def med(vals):
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    return statistics.median(vals) if vals else None


def p95(vals):
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    return float(np.percentile(vals, 95)) if vals else None


def run_dataset2_timing(browser: str, base_url: str, reps: int = 3, seconds: int = 16):
    """Dataset 2: Unified-boundary CPU/GPU frame time, Cold & Scene First-Frame, Switch, GPU valid rate."""
    print('\n=== [Dataset 2] 同口径跨端计时与 GPU 有效采样率 (Quest 3 3664×1920 Stereo) ===', flush=True)
    d2_dir = OUT_DIR / 'timing'
    d2_dir.mkdir(parents=True, exist_ok=True)
    limiter_none = hmd.WindowsCpuLimiter(None, None)
    limiter_mob = hmd.WindowsCpuLimiter(2, 2.0)

    summary_rows = []
    for regime, lim in [('unthrottled', limiter_none), ('mobile_cpu2pct', limiter_mob)]:
        print(f'\n--- 工况: {regime} ({reps} 轮 × {seconds}s) ---', flush=True)
        configs = [
            ('Web 基础版', 'web', 'preset=base'),
            ('Web 改进后', 'web', 'preset=opt&via=0'),
            ('Unity 改进前', 'unity', []),
            ('Unity 改进后', 'unity', ['-museumOpt']),
        ]
        for name, eng, arg in configs:
            trials = []
            for r in range(1, reps + 1):
                if eng == 'web':
                    f = d2_dir / f'{regime}-web-{("base" if "base" in arg else "after")}-{r}.json.gz'
                    hmd.run_web_trial(base_url, browser, name, arg, PROF, seconds, f, lim)
                    d = json.loads(gzip.decompress(f.read_bytes()).decode('utf-8'))
                    frames = d['frames']
                    total = len(frames)
                    g_vals = [x['gpu'] for x in frames if x.get('gpu') is not None and math.isfinite(x['gpu']) and x['gpu'] >= 0]
                    c_vals = [x['cpu'] for x in frames if x.get('cpu') is not None and math.isfinite(x['cpu']) and x['cpu'] >= 0]
                    dt_vals = [x['dt'] for x in frames if x.get('dt') and x['dt'] > 0]
                    sw_vals = [s['interactive_ms'] for s in d.get('switches', []) if s.get('interactive_ms') is not None]
                    trials.append({
                        'fps': 1000.0 / (sum(dt_vals) / len(dt_vals)),
                        'ft_p95_ms': p95(dt_vals),
                        'cpu_submit_ms': statistics.mean(c_vals) if c_vals else None,
                        'cpu_engine_ms': statistics.mean(c_vals) if c_vals else None,
                        'gpu_ms': statistics.mean(g_vals) if g_vals else None,
                        'gpu_valid_frames': len(g_vals),
                        'total_frames': total,
                        'gpu_valid_rate_pct': 100.0 * len(g_vals) / total if total else 0.0,
                        'cold_first_ms': d.get('first_ms'),
                        'scene_first_ms': d.get('scene_first_ms'),
                        'switch_ms': statistics.mean(sw_vals) if sw_vals else None,
                    })
                else:
                    tag = 'after' if arg else 'before'
                    f = d2_dir / f'{regime}-unity-{tag}-{r}.json'
                    hmd.run_unity_trial(EXE, name, arg, PROF, seconds, f, lim)
                    d = json.loads(f.read_text(encoding='utf-8-sig'))
                    frames = d['frames']
                    total = len(frames)
                    g_vals = [x['gpu'] for x in frames if x.get('gpu', -1) > 0]
                    c_sub = [x['cpu_submit_ms'] for x in frames if x.get('cpu_submit_ms', -1) >= 0]
                    c_eng = [x['cpu'] for x in frames if x.get('cpu', -1) > 0]
                    dt_vals = [x['dt'] for x in frames if x.get('dt', 0) > 0]
                    sw_vals = [s['interactive_ms'] for s in d.get('switches', []) if s.get('interactive_ms', -1) >= 0]
                    trials.append({
                        'fps': 1000.0 / (sum(dt_vals) / len(dt_vals)),
                        'ft_p95_ms': p95(dt_vals),
                        'cpu_submit_ms': statistics.mean(c_sub) if c_sub else None,
                        'cpu_engine_ms': statistics.mean(c_eng) if c_eng else None,
                        'gpu_ms': statistics.mean(g_vals) if g_vals else None,
                        'gpu_valid_frames': len(g_vals),
                        'total_frames': total,
                        'gpu_valid_rate_pct': 100.0 * len(g_vals) / total if total else 0.0,
                        'cold_first_ms': d.get('first_ms'),
                        'scene_first_ms': d.get('scene_first_ms'),
                        'switch_ms': statistics.mean(sw_vals) if sw_vals else None,
                    })
            row = {
                'regime': regime, 'group': name, 'engine': eng, 'reps': reps,
                'fps': round(med([t['fps'] for t in trials]), 2),
                'ft_p95_ms': round(med([t['ft_p95_ms'] for t in trials]), 2),
                'cpu_submit_ms': round(med([t['cpu_submit_ms'] for t in trials]), 3),
                'cpu_engine_ms': round(med([t['cpu_engine_ms'] for t in trials]), 3),
                'gpu_ms': round(med([t['gpu_ms'] for t in trials]), 3) if med([t['gpu_ms'] for t in trials]) is not None else None,
                'gpu_valid_rate_pct': round(med([t['gpu_valid_rate_pct'] for t in trials]), 2),
                'gpu_valid_frames_med': int(med([t['gpu_valid_frames'] for t in trials])),
                'total_frames_med': int(med([t['total_frames'] for t in trials])),
                'cold_first_ms': round(med([t['cold_first_ms'] for t in trials]), 1) if med([t['cold_first_ms'] for t in trials]) else None,
                'scene_first_ms': round(med([t['scene_first_ms'] for t in trials]), 1) if med([t['scene_first_ms'] for t in trials]) else None,
                'switch_ms': round(med([t['switch_ms'] for t in trials]), 1) if med([t['switch_ms'] for t in trials]) else None,
            }
            summary_rows.append(row)
            print(
                f"  => {regime:14s} | {name:10s} | FPS={row['fps']} | CPU(update+submit)={row['cpu_submit_ms']}ms "
                f"| GPU={row['gpu_ms']}ms (有效采样率={row['gpu_valid_rate_pct']}%) | 首屏(场景/冷启)={row['scene_first_ms']}/{row['cold_first_ms']}ms | 切厅={row['switch_ms']}ms",
                flush=True
            )
    limiter_none.close()
    limiter_mob.close()
    (OUT_DIR / 'dataset2-unified-timing.json').write_text(json.dumps(summary_rows, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary_rows


def run_dataset3_vram(browser: str, base_url: str):
    """Dataset 3: Synchronized real hardware WDDM GPU VRAM across WebXR & Unity at identical checkpoints."""
    print('\n=== [Dataset 3] 同场景同时点实际硬件 GPU 显存占用 (Windows WDDM Dedicated & Shared VRAM) ===', flush=True)
    vram_dir = OUT_DIR / 'vram'
    vram_dir.mkdir(parents=True, exist_ok=True)
    results = []

    def sample_timeline(get_root_pid, duration_s=24):
        """Sample WDDM VRAM at synchronized tour checkpoints: Hall 1 (t=5s), Hall 2 (t=13s), Hall 3 (t=21s)."""
        checkpoints = [('hall1_t5s', 5.0), ('hall2_t13s', 13.0), ('hall3_t21s', 21.0)]
        t_start = time.time()
        samples = {}
        peak_ded = 0.0
        peak_shr = 0.0
        for label, target_t in checkpoints:
            rem = target_t - (time.time() - t_start)
            if rem > 0:
                time.sleep(rem)
            rpid = get_root_pid()
            if rpid:
                pids = get_process_tree_pids(rpid)
                v = query_wddm_vram_mib(pids)
                samples[label] = v
                peak_ded = max(peak_ded, v['dedicated_mib'])
                peak_shr = max(peak_shr, v['shared_mib'])
        return samples, round(peak_ded, 2), round(peak_shr, 2)

    web_cases = [
        ('Web 基础版 (PNG RGBA8)', 'preset=base'),
        ('Web 改进后 (KTX2 BC7)', 'preset=opt&via=0'),
        ('Web 改进后-关KTX2 (PNG)', 'preset=opt&via=0&ktx=0'),
    ]
    for label, q in web_cases:
        chrome_pid = [None]
        orig_popen = subprocess.Popen

        def track_popen(*args, **kwargs):
            p = orig_popen(*args, **kwargs)
            chrome_pid[0] = p.pid
            return p

        url = f"{base_url}?{q}&bench=1&w={PROF['css_w']}&h={PROF['css_h']}&dpr={PROF['dpr']}&stereo=1"
        subprocess.Popen = track_popen
        try:
            cdp, cleanup = bc.run_browser_session(url, browser, unthrottled=True)
        finally:
            subprocess.Popen = orig_popen

        try:
            holder = {}

            def run_tour():
                holder['val'] = cdp.eval('museum.begin(24)')

            th = threading.Thread(target=run_tour)
            th.start()
            samples, peak_ded, peak_shr = sample_timeline(lambda: chrome_pid[0], 24)
            th.join(timeout=60)
            rec = {
                'group': label, 'engine': 'web', 'resolution': '3664x1920 Stereo',
                'hall1_dedicated_mib': samples['hall1_t5s']['dedicated_mib'],
                'hall2_dedicated_mib': samples['hall2_t13s']['dedicated_mib'],
                'hall3_dedicated_mib': samples['hall3_t21s']['dedicated_mib'],
                'peak_dedicated_mib': peak_ded,
                'peak_shared_mib': peak_shr,
                'hall3_shared_mib': samples['hall3_t21s']['shared_mib'],
                'js_heap_mib': round((holder['val']['summary'].get('heap_end') or 0) / 1048576.0, 2),
                'raw': samples,
            }
            results.append(rec)
            print(
                f"  {label:26s} | Hall1={rec['hall1_dedicated_mib']:6.1f} | Hall2={rec['hall2_dedicated_mib']:6.1f} "
                f"| Hall3={rec['hall3_dedicated_mib']:6.1f} | Peak Dedicated={rec['peak_dedicated_mib']:6.1f} MiB "
                f"(Shared={rec['peak_shared_mib']:5.1f} MiB)",
                flush=True
            )
        finally:
            cleanup()

    unity_cases = [
        ('Unity 基础版 (-museumUnopt, 4xMSAA)', ['-museumUnopt']),
        ('Unity 改进前 (默认, 4xMSAA)', []),
        ('Unity 改进后 (-museumOpt, 2xMSAA)', ['-museumOpt']),
    ]
    for label, extra in unity_cases:
        out_f = vram_dir / f"unity-{len(results)}.json"
        cmd = [
            str(EXE), '-museumBench', '-screen-width', '960', '-screen-height', '540', '-screen-fullscreen', '0',
            '-museumRes', '3664x1920', '-museumStereo', '-museumUnthrottled',
            '-museumDuration', '24', '-museumOut', str(out_f), *extra,
        ]
        proc = subprocess.Popen(cmd)
        # Unity AutoBench waits 1.0s before starting 24s tour -> wait 1.2s so checkpoints match Web t=5/13/21s
        time.sleep(1.2)
        samples, peak_ded, peak_shr = sample_timeline(lambda: proc.pid, 24)
        proc.wait(timeout=60)
        d = json.loads(out_f.read_text(encoding='utf-8-sig'))
        rec = {
            'group': label, 'engine': 'unity', 'resolution': '3664x1920 Stereo',
            'hall1_dedicated_mib': samples['hall1_t5s']['dedicated_mib'],
            'hall2_dedicated_mib': samples['hall2_t13s']['dedicated_mib'],
            'hall3_dedicated_mib': samples['hall3_t21s']['dedicated_mib'],
            'peak_dedicated_mib': peak_ded,
            'peak_shared_mib': peak_shr,
            'hall3_shared_mib': samples['hall3_t21s']['shared_mib'],
            'managed_heap_mib': round(d['frames'][-1]['managedMB'], 2),
            'raw': samples,
        }
        results.append(rec)
        print(
            f"  {label:36s} | Hall1={rec['hall1_dedicated_mib']:6.1f} | Hall2={rec['hall2_dedicated_mib']:6.1f} "
            f"| Hall3={rec['hall3_dedicated_mib']:6.1f} | Peak Dedicated={rec['peak_dedicated_mib']:6.1f} MiB "
            f"(Shared={rec['peak_shared_mib']:5.1f} MiB)",
            flush=True
        )

    (OUT_DIR / 'dataset3-gpu-vram.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    return results


def run_dataset4_input_latency(browser: str, base_url: str, reps: int = 3):
    """Dataset 4: Unified-boundary Software Input-Response Latency (20 events x 3 reps = 60 samples/group)."""
    print('\n=== [Dataset 4] 统一边界软件交互响应时间 (每组 3 轮 × 20 次真实射线拾取/放下 = 60 样本) ===', flush=True)
    d4_dir = OUT_DIR / 'input-latency'
    d4_dir.mkdir(parents=True, exist_ok=True)
    limiter_none = hmd.WindowsCpuLimiter(None, None)
    limiter_mob = hmd.WindowsCpuLimiter(2, 2.0)

    summary = []
    for regime, lim in [('unthrottled', limiter_none), ('mobile_cpu2pct', limiter_mob)]:
        print(f'\n--- 工况: {regime} ---', flush=True)
        raw_by_group = {}
        configs = [
            ('Web 基础版', 'web', 'preset=base'),
            ('Web 改进后', 'web', 'preset=opt&via=0'),
            ('Unity 改进前', 'unity', []),
            ('Unity 改进后', 'unity', ['-museumOpt']),
        ]
        for name, eng, arg in configs:
            all_samples = []
            for r in range(1, reps + 1):
                if eng == 'web':
                    q = f"{arg}&bench=1&w={PROF['css_w']}&h={PROF['css_h']}&dpr={PROF['dpr']}&stereo=1"
                    orig_popen = subprocess.Popen

                    def lim_popen(*a, **kw):
                        p = orig_popen(*a, **kw)
                        lim.assign(p.pid)
                        return p

                    subprocess.Popen = lim_popen
                    try:
                        cdp, cleanup = bc.run_browser_session(base_url + '?' + q, browser, unthrottled=True)
                    finally:
                        subprocess.Popen = orig_popen
                    try:
                        val = cdp.eval('museum.beginInputLatency(20, 350)')
                        out_f = d4_dir / f'{regime}-web-{("base" if "base" in arg else "after")}-{r}.json.gz'
                        out_f.write_bytes(gzip.compress(json.dumps(val).encode('utf-8')))
                        all_samples.extend(val['input_samples'])
                    finally:
                        cleanup()
                else:
                    tag = 'after' if arg else 'before'
                    out_f = d4_dir / f'{regime}-unity-{tag}-{r}.json'
                    cmd = [
                        str(EXE), '-museumInputBench', '-screen-width', '960', '-screen-height', '540', '-screen-fullscreen', '0',
                        '-museumRes', '3664x1920', '-museumStereo', '-museumUnthrottled', '-museumOut', str(out_f), *arg,
                    ]
                    proc = subprocess.Popen(cmd)
                    lim.assign(proc.pid)
                    ret = proc.wait(timeout=60)
                    if ret != 0 or not out_f.exists():
                        raise RuntimeError(f'Unity input bench failed: {ret}')
                    d = json.loads(out_f.read_text(encoding='utf-8-sig'))
                    all_samples.extend(d['input_samples'])

            hits = sum(1 for s in all_samples if s['hit'])
            ray_ms = [s['raycast_ms'] for s in all_samples]
            h2s = [s['handler_to_submit_ms'] for s in all_samples]
            e2s = [s['event_to_submit_ms'] for s in all_samples]
            raw_by_group[name] = {'h2s': h2s, 'e2s': e2s}
            rec = {
                'regime': regime, 'group': name, 'n': len(all_samples), 'hit_rate_pct': round(100.0 * hits / len(all_samples), 1),
                'raycast_med_ms': round(statistics.median(ray_ms), 3),
                'handler_to_submit_med_ms': round(statistics.median(h2s), 3),
                'handler_to_submit_p95_ms': round(p95(h2s), 3),
                'handler_to_submit_mean_ms': round(statistics.mean(h2s), 3),
                'event_to_submit_med_ms': round(statistics.median(e2s), 3),
                'event_to_submit_p95_ms': round(p95(e2s), 3),
            }
            summary.append(rec)
            print(
                f"  {regime:14s} | {name:10s} | n={rec['n']} hit={rec['hit_rate_pct']}% | "
                f"ray={rec['raycast_med_ms']:.3f}ms | handler->submit 中位={rec['handler_to_submit_med_ms']:.3f}ms (P95={rec['handler_to_submit_p95_ms']:.3f}ms) | "
                f"event->submit 中位={rec['event_to_submit_med_ms']:.3f}ms (P95={rec['event_to_submit_p95_ms']:.3f}ms)",
                flush=True
            )
        # Mann-Whitney U on Unity 改进后 vs Web 改进后 (handler->submit & event->submit)
        mw_h = mann_whitney_u(np.array(raw_by_group['Unity 改进后']['h2s']), np.array(raw_by_group['Web 改进后']['h2s']))
        mw_e = mann_whitney_u(np.array(raw_by_group['Unity 改进后']['e2s']), np.array(raw_by_group['Web 改进后']['e2s']))
        summary.append({
            'regime': regime, 'stat_test': 'Unity 改进后 vs. Web 改进后',
            'handler_to_submit_mw': mw_h, 'event_to_submit_mw': mw_e,
        })
        print(f"  [统计检验 {regime}] Unity改进后 vs Web改进后: handler->submit p={mw_h['p_raw']:.3g} (A={mw_h['vda']:.2f}); event->submit p={mw_e['p_raw']:.3g} (A={mw_e['vda']:.2f})", flush=True)

    limiter_none.close()
    limiter_mob.close()
    (OUT_DIR / 'dataset4-input-latency.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--only', choices=['all', 'd2', 'd3', 'd4'], default='all')
    p.add_argument('--reps', type=int, default=3)
    a = p.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    browser = bc.find_browser()
    srv, port = hmd.start_dir_server(ROOT / 'web')
    base_url = f'http://127.0.0.1:{port}/'
    try:
        if a.only in ('all', 'd2'):
            run_dataset2_timing(browser, base_url, reps=a.reps, seconds=16)
        if a.only in ('all', 'd3'):
            run_dataset3_vram(browser, base_url)
        if a.only in ('all', 'd4'):
            run_dataset4_input_latency(browser, base_url, reps=a.reps)
    finally:
        srv.shutdown()


if __name__ == '__main__':
    main()
