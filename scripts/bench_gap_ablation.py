"""Dataset 5: Single-Optimization Impact on Cross-Platform Gap (Fixed Unity Baseline vs. WebXR One-by-One Ablation).
Fixes Native Unity (-museumOpt) as the reference baseline under Quest 3 3664x1920 Stereo + OS symmetric 2-core / 2.0% CPU hard-cap,
toggles each WebXR optimization independently, and quantifies exactly which single optimization narrows the FPS & FT P95 cross-platform gap most!
Also generates a clean horizontal contribution bar chart (results/grade-a/gap-ablation.png) + CSV + JSON.
"""
import argparse
import csv
import gzip
import json
import math
import statistics
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import bench_chrome as bc  # noqa: E402
import run_hmd_sim as hmd  # noqa: E402

OUT_DIR = ROOT / 'results' / 'grade-a' / 'gap-ablation'
EXE = ROOT / 'unity' / 'Build' / 'NocturneMuseum.exe'
PROF = hmd.PROFILES['quest3-native']


def _font(size: int):
    for p in (r'C:\Windows\Fonts\msyh.ttc', r'C:\Windows\Fonts\simhei.ttf', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def summarize_frames(frames, cpu_key='cpu'):
    dts = [f['dt'] for f in frames if f.get('dt') and f['dt'] > 0]
    arr = np.array(dts, dtype=float)
    fps_arr = 1000.0 / arr
    cpus = [f[cpu_key] for f in frames if f.get(cpu_key) is not None and math.isfinite(f[cpu_key]) and f[cpu_key] >= 0]
    gpus = [f['gpu'] for f in frames if f.get('gpu') is not None and math.isfinite(f['gpu']) and f['gpu'] > 0]
    draws = [f['draws'] for f in frames if f.get('draws') is not None]
    tris = [f['tris'] for f in frames if f.get('tris') is not None]
    return {
        'fps': 1000.0 / float(np.mean(arr)),
        'fps_p90': float(np.percentile(fps_arr, 10)),
        'ft_p95_ms': float(np.percentile(arr, 95)),
        'over_72hz_pct': float(100.0 * np.mean(arr > 1000.0 / 72.0)),
        'cpu_ms': float(np.mean(cpus)) if cpus else None,
        'gpu_ms': float(np.mean(gpus)) if gpus else None,
        'gpu_valid_rate_pct': 100.0 * len(gpus) / len(frames) if frames else 0.0,
        'draws': float(np.mean(draws)) if draws else None,
        'tris': float(np.mean(tris)) if tris else None,
    }


def draw_ablation_chart(out_png: Path, unity_ref: dict, web_full: dict, items: list[dict], profile_label: str):
    """Dual-panel horizontal chart: Left = Mean FPS & Gap vs Fixed Unity; Right = FT P95 ms & Gap vs Fixed Unity."""
    S = 2
    row_h = 34 * S
    n_rows = len(items) + 2  # Unity ref + Web full + all ablation rows
    W = 1560 * S
    H = 150 * S + n_rows * row_h + 40 * S
    bg = (250, 248, 242); ink = (37, 50, 46); muted = (110, 118, 112); grid = (224, 228, 220)
    c_unity = (181, 141, 69); c_full = (56, 114, 103); c_worse = (186, 86, 72); c_better = (64, 128, 168)

    img = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(img)
    ft = _font(20 * S); fsub = _font(13 * S); fa = _font(14 * S); fs = _font(12 * S)
    d.text((50 * S, 18 * S), '单项 WebXR 优化对跨端性能差距的影响（固定原生 Unity 改进后为基线）', fill=ink, font=ft)
    d.text((50 * S, 48 * S), f'测试条件：{profile_label}', fill=muted, font=fsub)

    all_rows = [
        {'label': '固定基线 · 原生 Unity (-museumOpt)', 'fps': unity_ref['fps'], 'ft_p95_ms': unity_ref['ft_p95_ms'], 'kind': 'unity'},
        {'label': 'Web 全开基准 (opt, 同像素 1.0x)', 'fps': web_full['fps'], 'ft_p95_ms': web_full['ft_p95_ms'], 'kind': 'full'},
        *items,
    ]

    # Left panel: FPS (higher is closer to Unity)
    lx0, ly0, lx1 = 310 * S, 106 * S, 845 * S
    d.text((lx0, 78 * S), '平均帧率 FPS（越接近金色基线，跨端差距越小）', fill=ink, font=fa)
    fps_max = max(r['fps'] for r in all_rows) * 1.18
    for idx, r in enumerate(all_rows):
        cy = ly0 + idx * row_h + row_h // 2
        d.line([(lx0, cy + row_h // 2), (lx1, cy + row_h // 2)], fill=grid, width=S)
        lbl = r['label']
        lb = d.textbbox((0, 0), lbl, font=fs)
        d.text((lx0 - (lb[2] - lb[0]) - 12 * S, cy - 8 * S), lbl, fill=ink, font=fs)
        bw = int((lx1 - lx0) * (r['fps'] / fps_max))
        col = c_unity if r.get('kind') == 'unity' else c_full if r.get('kind') == 'full' else (c_better if r['fps'] >= web_full['fps'] else c_worse)
        d.rectangle([lx0, cy - 10 * S, lx0 + bw, cy + 10 * S], fill=col)
        gap_pct = 100.0 * (r['fps'] - unity_ref['fps']) / unity_ref['fps']
        tag = f"{r['fps']:.1f}" if r.get('kind') == 'unity' else f"{r['fps']:.1f} ({gap_pct:+.1f}%)"
        d.text((lx0 + bw + 8 * S, cy - 8 * S), tag, fill=ink, font=fs)
    # Unity vertical reference line
    ux = lx0 + int((lx1 - lx0) * (unity_ref['fps'] / fps_max))
    for yy in range(ly0, ly0 + n_rows * row_h, 10 * S):
        d.line([(ux, yy), (ux, min(ly0 + n_rows * row_h, yy + 6 * S))], fill=c_unity, width=2 * S)

    # Right panel: FT P95 ms (lower is closer to Unity)
    rx0, ry0, rx1 = 960 * S, 106 * S, 1480 * S
    d.text((rx0, 78 * S), '慢帧间隔 FT P95 ms（越低越接近原生 Unity）', fill=ink, font=fa)
    p95_max = max(r['ft_p95_ms'] for r in all_rows) * 1.22
    for idx, r in enumerate(all_rows):
        cy = ry0 + idx * row_h + row_h // 2
        d.line([(rx0, cy + row_h // 2), (rx1, cy + row_h // 2)], fill=grid, width=S)
        bw = int((rx1 - rx0) * (r['ft_p95_ms'] / p95_max))
        col = c_unity if r.get('kind') == 'unity' else c_full if r.get('kind') == 'full' else (c_better if r['ft_p95_ms'] <= web_full['ft_p95_ms'] else c_worse)
        d.rectangle([rx0, cy - 10 * S, rx0 + bw, cy + 10 * S], fill=col)
        diff_ms = r['ft_p95_ms'] - unity_ref['ft_p95_ms']
        tag = f"{r['ft_p95_ms']:.2f}ms" if r.get('kind') == 'unity' else f"{r['ft_p95_ms']:.2f}ms ({diff_ms:+.1f})"
        d.text((rx0 + bw + 8 * S, cy - 8 * S), tag, fill=ink, font=fs)
    # 72Hz (13.89ms) vertical reference line
    if 13.89 <= p95_max:
        x72 = rx0 + int((rx1 - rx0) * (13.89 / p95_max))
        for yy in range(ry0, ry0 + n_rows * row_h, 10 * S):
            d.line([(x72, yy), (x72, min(ry0 + n_rows * row_h, yy + 6 * S))], fill=(196, 68, 60), width=2 * S)
        d.text((x72 + 4 * S, ry0 + n_rows * row_h + 6 * S), '72Hz (13.9ms)', fill=(196, 68, 60), font=fs)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.resize((W // S, H // S), Image.Resampling.LANCZOS).save(out_png)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--reps', type=int, default=2)
    p.add_argument('--seconds', type=int, default=16)
    p.add_argument('--cpu-cores', type=int, default=2)
    p.add_argument('--cpu-cap-pct', type=float, default=2.0)
    a = p.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    label = f"Quest 3 原生双目 (3664×1920 Stereo) · OS对称{a.cpu_cores}核亲和, CPU硬上限{a.cpu_cap_pct}%"
    print(f'=== [Dataset 5] 单项优化对跨端差距影响消融 ({a.reps} 轮 × {a.seconds}s) ===\n  {label}', flush=True)

    limiter = hmd.WindowsCpuLimiter(a.cpu_cores, a.cpu_cap_pct)
    browser = bc.find_browser()
    srv, port = hmd.start_dir_server(ROOT / 'web')
    base_url = f'http://127.0.0.1:{port}/'

    def run_unity_ref():
        runs = []
        for r in range(1, a.reps + 1):
            f = OUT_DIR / f'unity-opt-{r}.json'
            hmd.run_unity_trial(EXE, 'UnityRef', ['-museumOpt'], PROF, a.seconds, f, limiter)
            d = json.loads(f.read_text(encoding='utf-8-sig'))
            runs.append(summarize_frames(d['frames'], cpu_key='cpu_submit_ms'))
        return {k: round(statistics.median([x[k] for x in runs if x[k] is not None]), 3) for k in runs[0] if any(x[k] is not None for x in runs)}

    def run_web_cfg(slug, q):
        runs = []
        for r in range(1, a.reps + 1):
            f = OUT_DIR / f'web-{slug}-{r}.json.gz'
            hmd.run_web_trial(base_url, browser, slug[:11], q, PROF, a.seconds, f, limiter)
            d = json.loads(gzip.decompress(f.read_bytes()).decode('utf-8'))
            runs.append(summarize_frames(d['frames'], cpu_key='cpu'))
        return {k: round(statistics.median([x[k] for x in runs if x[k] is not None]), 3) for k in runs[0] if any(x[k] is not None for x in runs)}

    try:
        unity_ref = run_unity_ref()
        web_full = run_web_cfg('full', 'preset=opt&via=0')

        ablations = [
            ('base', '关闭全部优化 (preset=base)', 'preset=base'),
            ('no_instances', '关建筑实例化 (instances=0)', 'preset=opt&via=0&instances=0'),
            ('no_lod', '关展品距离 LOD (lod=0)', 'preset=opt&via=0&lod=0'),
            ('no_cull', '关视锥体剔除 (cull=0)', 'preset=opt&via=0&cull=0'),
            ('no_ktx', '关 KTX2 改 PNG (ktx=0)', 'preset=opt&via=0&ktx=0'),
            ('no_materials', '关材质复用排序 (materials=0)', 'preset=opt&via=0&materials=0'),
            ('no_lazy', '关按需加载全厅预载 (lazy=0)', 'preset=opt&via=0&lazy=0'),
            ('no_prefetch', '关通道预取 (prefetch=0)', 'preset=opt&via=0&prefetch=0'),
            ('no_worker', '关 Worker 主线程解码 (worker=0)', 'preset=opt&via=0&worker=0'),
            ('no_pool_reuse', '关对象池与向量复用', 'preset=opt&via=0&pool=0&reuse=0'),
            ('with_res07', '额外开启 0.7x 帧缓冲缩放', 'preset=opt&via=0&resolution=1'),
        ]

        rows = []
        for slug, desc, q in ablations:
            m = run_web_cfg(slug, q)
            # Gap relative to fixed Unity baseline
            fps_gap = m['fps'] - unity_ref['fps']
            fps_gap_pct = 100.0 * fps_gap / unity_ref['fps']
            p95_gap = m['ft_p95_ms'] - unity_ref['ft_p95_ms']
            # Impact vs Web full: positive delta_fps_vs_full means turning off hurt (so the opt HELPS narrow gap)
            opt_fps_gain = web_full['fps'] - m['fps']
            opt_p95_save = m['ft_p95_ms'] - web_full['ft_p95_ms']
            opt_cpu_save = (m['cpu_ms'] - web_full['cpu_ms']) if (m.get('cpu_ms') and web_full.get('cpu_ms')) else None
            opt_gpu_save = (m['gpu_ms'] - web_full['gpu_ms']) if (m.get('gpu_ms') and web_full.get('gpu_ms')) else None
            rec = {
                'slug': slug, 'label': desc, 'query': q, **m,
                'fps_gap_vs_unity': round(fps_gap, 2),
                'fps_gap_pct_vs_unity': round(fps_gap_pct, 2),
                'p95_gap_ms_vs_unity': round(p95_gap, 2),
                'delta_fps_from_full': round(m['fps'] - web_full['fps'], 2),
                'delta_p95_from_full': round(m['ft_p95_ms'] - web_full['ft_p95_ms'], 2),
                'opt_narrow_fps_gap': round(opt_fps_gain, 2),
                'opt_narrow_p95_gap_ms': round(opt_p95_save, 2),
                'opt_cpu_save_ms': round(opt_cpu_save, 3) if opt_cpu_save is not None else None,
                'opt_gpu_save_ms': round(opt_gpu_save, 3) if opt_gpu_save is not None else None,
            }
            rows.append(rec)

        # Sort display rows by P95 gap narrowing (descending) for clarity
        rows_sorted = sorted(rows, key=lambda x: x['ft_p95_ms'])
        draw_ablation_chart(ROOT / 'results' / 'grade-a' / 'gap-ablation.png', unity_ref, web_full, rows_sorted, label)

        payload = {
            'profile': label, 'reps': a.reps, 'seconds': a.seconds,
            'unity_baseline': unity_ref, 'web_full': web_full, 'ablations': rows
        }
        (ROOT / 'results' / 'grade-a' / 'dataset5-gap-ablation.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        with (ROOT / 'results' / 'grade-a' / 'dataset5-gap-ablation.csv').open('w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['配置', '平均FPS', 'P90 FPS', 'FT P95(ms)', 'CPU(ms)', 'GPU(ms)', 'GPU有效率(%)', 'Draws', '相对Unity FPS差距(%)', '相对Unity P95差距(ms)', '相对Web全开 ΔFPS', '相对Web全开 ΔP95(ms)'])
            w.writerow(['原生 Unity 基线 (-museumOpt)', unity_ref['fps'], unity_ref['fps_p90'], unity_ref['ft_p95_ms'], unity_ref['cpu_ms'], unity_ref['gpu_ms'], unity_ref['gpu_valid_rate_pct'], '—', '0.0%', '0.00', '—', '—'])
            w.writerow(['Web 全开基准 (opt, 1.0x)', web_full['fps'], web_full['fps_p90'], web_full['ft_p95_ms'], web_full['cpu_ms'], web_full['gpu_ms'], web_full['gpu_valid_rate_pct'], web_full['draws'], f"{100*(web_full['fps']-unity_ref['fps'])/unity_ref['fps']:+.1f}%", f"{web_full['ft_p95_ms']-unity_ref['ft_p95_ms']:+.2f}", '0.00', '0.00'])
            for r in rows:
                w.writerow([r['label'], r['fps'], r['fps_p90'], r['ft_p95_ms'], r['cpu_ms'], r['gpu_ms'], r['gpu_valid_rate_pct'], r['draws'], f"{r['fps_gap_pct_vs_unity']:+.1f}%", f"{r['p95_gap_ms_vs_unity']:+.2f}", f"{r['delta_fps_from_full']:+.2f}", f"{r['delta_p95_from_full']:+.2f}"])
        print(f"\nWrote Dataset 5 results & chart -> {ROOT / 'results' / 'grade-a' / 'gap-ablation.png'}")
    finally:
        srv.shutdown()
        limiter.close()


if __name__ == '__main__':
    main()
