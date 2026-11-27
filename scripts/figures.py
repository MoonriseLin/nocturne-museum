"""Figures use the per-trial summaries and raw frame distributions.
Uses Matplotlib when available, with a high-resolution 2x-supersampled Pillow renderer fallback
so plots regenerate cleanly even in minimal Python environments (NumPy + Pillow only).
"""
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    HAS_MPL = True
except ImportError:
    HAS_MPL = False


def _load_font(size: int):
    candidates = [
        r'C:\Windows\Fonts\msyh.ttc',
        r'C:\Windows\Fonts\msyhbd.ttc',
        r'C:\Windows\Fonts\simhei.ttf',
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _kde_density(samples: np.ndarray, grid: np.ndarray) -> np.ndarray:
    x = samples[np.isfinite(samples)]
    if len(x) < 2:
        return np.zeros_like(grid)
    sd = float(np.std(x, ddof=1))
    iqr = float(np.percentile(x, 75) - np.percentile(x, 25))
    sigma = min(sd, iqr / 1.34) if iqr > 0 else sd
    bw = max(0.04, 0.9 * sigma * (len(x) ** (-0.2)))
    # Subsample deterministically if very large to keep KDE fast
    if len(x) > 1500:
        x = x[np.linspace(0, len(x) - 1, 1500, dtype=int)]
    diff = (grid[:, None] - x[None, :]) / bw
    dens = np.exp(-0.5 * diff * diff).mean(axis=1)
    peak = float(np.max(dens))
    return dens / peak if peak > 0 else dens


def workload(rows, out):
    if HAS_MPL:
        local = next((p for p in font_manager.findSystemFonts() if 'NotoSansCJK-Regular' in p), None)
        if local:
            font_manager.fontManager.addfont(local)
            plt.rcParams['font.family'] = font_manager.FontProperties(fname=local).get_name()
        plt.rcParams['axes.unicode_minus'] = False
        fig, (left, right) = plt.subplots(1, 2, figsize=(9.4, 3.85), gridspec_kw={'width_ratios': [1.12, 1]})
        background = '#faf8f2'; text = '#25322e'; gold = '#b58d45'; green = '#387267'
        fig.patch.set_facecolor(background)
        def vals(c, k): return [r[k] for r in rows if r['condition'] == c]
        for ax in [left, right]:
            ax.set_facecolor(background); ax.tick_params(labelsize=9, colors=text, length=0, pad=6)
            ax.spines[['right', 'top', 'left']].set_visible(False); ax.spines['bottom'].set_color('#bfc7be'); ax.set_axisbelow(True)
        x = np.arange(4); width = 0.34
        for j, (key, title, color) in enumerate([('draws', '绘制调用', gold), ('triangles', '三角形', green)]):
            y = [100 * np.median(vals(c, key)) / np.median(vals('base', key)) for c in ['base', 'instances', 'lod', 'full']]
            left.bar(x + (j - 0.5) * width, y, width, color=color, label=title)
            left.set_ylim(0, max(116, left.get_ylim()[1]))
        left.set_xticks(x, ['基础版', '关实例化', '关 LOD', '全开版']); left.set_ylabel('相对基础版（%）', fontsize=9)
        left.grid(axis='y', color='#dfe3db', lw=0.65); left.legend(frameon=False, fontsize=9, loc='upper right')
        left.set_title('每帧提交的工作量', loc='left', fontsize=13, pad=14)
        for idx, (key, title) in enumerate([('cpu_ms', 'CPU 更新与提交'), ('gpu_ms', 'GPU 查询')]):
            for j, (case, color) in enumerate([('base', gold), ('full', green)]):
                seq = vals(case, key); cx = idx + (j - 0.5) * 0.32
                right.scatter(cx + np.linspace(-0.036, 0.036, len(seq)), seq, color=color, s=28, zorder=3, label=['基础版', '全开版'][j] if idx == 0 else None)
                right.hlines(np.median(seq), cx - 0.09, cx + 0.09, color=color, lw=2.3)
        right.set_xlim(-0.47, 1.47); right.set_ylim(bottom=0); right.set_xticks([0, 1], ['CPU 更新与提交', 'GPU 查询']); right.set_ylabel('平均耗时（ms/帧）', fontsize=9)
        right.grid(axis='y', color='#dfe3db', lw=0.65); right.legend(frameon=False, fontsize=9, loc='upper right')
        right.set_title('每次独立采样的平均帧耗时', loc='left', fontsize=13, pad=14)
        fig.subplots_adjust(left=0.08, bottom=0.17, right=0.98, top=0.84, wspace=0.34)
        fig.savefig(Path(out) / 'workload-trials.png', dpi=160, facecolor=background)
        plt.close(fig)
        return

    # Pillow fallback (1504 x 616 rendered at 2x then downsampled for crisp anti-aliasing)
    S = 2
    W, H = 1504 * S, 616 * S
    bg = (250, 248, 242); ink = (37, 50, 46); muted = (120, 130, 124); gridc = (223, 227, 219)
    gold = (181, 141, 69); green = (56, 114, 103)
    img = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(img)
    f_title = _load_font(22 * S); f_axis = _load_font(15 * S); f_small = _load_font(14 * S)
    def vals(c, k): return [r[k] for r in rows if r['condition'] == c]

    # Left panel: bars
    lx0, ly0, lx1, ly1 = 110 * S, 95 * S, 760 * S, 515 * S
    d.text((lx0, 32 * S), '每帧提交的工作量（相对基础版 %）', fill=ink, font=f_title)
    for tick in [0, 25, 50, 75, 100]:
        y = int(ly1 - (ly1 - ly0) * (tick / 115.0))
        d.line([(lx0, y), (lx1, y)], fill=gridc if tick > 0 else (191, 199, 190), width=S)
        d.text((lx0 - 46 * S, y - 9 * S), f'{tick}%', fill=muted, font=f_small)
    conds = [('base', '基础版'), ('instances', '关实例化'), ('lod', '关 LOD'), ('full', '全开版')]
    step = (lx1 - lx0) / len(conds)
    bw = int(step * 0.27)
    for idx, (c, lbl) in enumerate(conds):
        cx = int(lx0 + step * (idx + 0.5))
        for j, (key, color) in enumerate([('draws', gold), ('triangles', green)]):
            pct = 100.0 * np.median(vals(c, key)) / np.median(vals('base', key))
            h = int((ly1 - ly0) * (pct / 115.0))
            bx0 = cx - bw - 3 * S if j == 0 else cx + 3 * S
            d.rectangle([bx0, ly1 - h, bx0 + bw, ly1], fill=color)
        d.text((cx - 32 * S, ly1 + 14 * S), lbl, fill=ink, font=f_axis)
    # Legend left
    d.rectangle([lx1 - 210 * S, 42 * S, lx1 - 190 * S, 56 * S], fill=gold)
    d.text((lx1 - 182 * S, 37 * S), '绘制调用', fill=ink, font=f_small)
    d.rectangle([lx1 - 102 * S, 42 * S, lx1 - 82 * S, 56 * S], fill=green)
    d.text((lx1 - 74 * S, 37 * S), '三角形', fill=ink, font=f_small)

    # Right panel: per-trial scatter + median
    rx0, ry0, rx1, ry1 = 875 * S, 95 * S, 1455 * S, 515 * S
    d.text((rx0, 32 * S), '每次独立采样的平均帧耗时（ms/帧）', fill=ink, font=f_title)
    ymax = max(2.4, max(vals('base', 'cpu_ms')) * 1.18)
    for tick in [0.0, 0.5, 1.0, 1.5, 2.0]:
        y = int(ry1 - (ry1 - ry0) * (tick / ymax))
        d.line([(rx0, y), (rx1, y)], fill=gridc if tick > 0 else (191, 199, 190), width=S)
        d.text((rx0 - 44 * S, y - 9 * S), f'{tick:.1f}', fill=muted, font=f_small)
    for idx, (key, title) in enumerate([('cpu_ms', 'CPU 更新与提交'), ('gpu_ms', 'GPU 查询')]):
        gx = int(rx0 + (rx1 - rx0) * (0.28 + idx * 0.44))
        for j, (case, color) in enumerate([('base', gold), ('full', green)]):
            cx = gx + (-52 if j == 0 else 52) * S
            seq = vals(case, key)
            for k, val in enumerate(seq):
                px = cx + (k - 1) * 10 * S
                py = int(ry1 - (ry1 - ry0) * (val / ymax))
                r = 6 * S
                d.ellipse([px - r, py - r, px + r, py + r], fill=color)
            my = int(ry1 - (ry1 - ry0) * (float(np.median(seq)) / ymax))
            d.line([(cx - 26 * S, my), (cx + 26 * S, my)], fill=color, width=3 * S)
        d.text((gx - 58 * S, ry1 + 14 * S), title, fill=ink, font=f_axis)
    d.ellipse([rx1 - 205 * S, 42 * S, rx1 - 191 * S, 56 * S], fill=gold)
    d.text((rx1 - 183 * S, 37 * S), '基础版', fill=ink, font=f_small)
    d.ellipse([rx1 - 102 * S, 42 * S, rx1 - 88 * S, 56 * S], fill=green)
    d.text((rx1 - 80 * S, 37 * S), '全开版', fill=ink, font=f_small)

    img = img.resize((1504, 616), Image.Resampling.LANCZOS)
    img.save(Path(out) / 'workload-trials.png')


def cpu_violin(stats: dict, names: dict[str, str], out: Path):
    """WebXRIT Fig. 6 style Violin Plot for per-frame CPU update+submit time across all 11 conditions.
    Marks median (gold line), mean (black diamond), and 95th percentile (red triangle).
    """
    raw_map = stats['raw_cpu_samples']
    order = sorted(names.keys(), key=lambda c: stats['descriptive'][c]['cpu_median'])
    clip_hi = max(3.6, max(stats['descriptive'][c]['cpu_p95'] for c in order) * 1.18)

    if HAS_MPL:
        local = next((p for p in font_manager.findSystemFonts() if 'NotoSansCJK-Regular' in p), None)
        if local:
            font_manager.fontManager.addfont(local)
            plt.rcParams['font.family'] = font_manager.FontProperties(fname=local).get_name()
        plt.rcParams['axes.unicode_minus'] = False
        fig, ax = plt.subplots(figsize=(10.2, 4.4))
        bg = '#faf8f2'; fig.patch.set_facecolor(bg); ax.set_facecolor(bg)
        data = [np.clip(raw_map[c], 0, clip_hi) for c in order]
        vp = ax.violinplot(data, showmeans=False, showmedians=False, showextrema=False, widths=0.72)
        for body in vp['bodies']:
            body.set_facecolor('#4d837a'); body.set_edgecolor('#294944'); body.set_alpha(0.78)
        xs = np.arange(1, len(order) + 1)
        for i, c in enumerate(order):
            dstat = stats['descriptive'][c]
            ax.hlines(dstat['cpu_median'], xs[i] - 0.25, xs[i] + 0.25, color='#f3c84d', lw=2.3, zorder=4)
            ax.scatter(xs[i], dstat['cpu_mean'], marker='D', color='#1c2320', s=28, zorder=5, label='均值 (Mean)' if i == 0 else None)
            ax.scatter(xs[i], dstat['cpu_p95'], marker='^', color='#c83e37', s=34, zorder=5, label='P95 慢帧' if i == 0 else None)
        ax.set_xticks(xs, [names[c] for c in order], rotation=24, ha='right', fontsize=9)
        ax.set_ylabel('CPU 更新及提交耗时（ms/帧）', fontsize=9.5)
        ax.set_ylim(0, clip_hi); ax.grid(axis='y', color='#dfe3db', lw=0.65)
        ax.spines[['top', 'right']].set_visible(False)
        ax.legend(frameon=False, loc='upper left', fontsize=9)
        ax.set_title('11 种优化条件逐帧 CPU 耗时分布（小提琴图，按中位数排序）', loc='left', fontsize=12.5, pad=12)
        fig.tight_layout()
        fig.savefig(Path(out) / 'cpu-violin.png', dpi=160, facecolor=bg)
        plt.close(fig)
        return

    # High-resolution 2x-supersampled Pillow Violin Plot (1600 x 700)
    S = 2
    W, H = 1600 * S, 700 * S
    bg = (250, 248, 242); ink = (37, 50, 46); muted = (115, 124, 118); gridc = (223, 227, 219)
    teal = (77, 131, 122); teal_edge = (41, 73, 68); yellow = (238, 193, 63); red = (200, 62, 55)
    img = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(img)
    f_title = _load_font(23 * S); f_axis = _load_font(15 * S); f_small = _load_font(14 * S)

    x0, y0, x1, y1 = 105 * S, 92 * S, 1545 * S, 585 * S
    d.text((x0, 26 * S), '11 种优化条件逐帧 CPU 耗时分布（小提琴图，按中位数排序 · 对标 WebXRIT 图 6）', fill=ink, font=f_title)
    d.text((16 * S, y0 + 170 * S), 'ms', fill=muted, font=f_axis)

    ymax = math.ceil(clip_hi * 2) / 2.0
    ticks = np.arange(0, ymax + 0.01, 0.5)
    for t in ticks:
        y = int(y1 - (y1 - y0) * (t / ymax))
        d.line([(x0, y), (x1, y)], fill=gridc if t > 0 else (182, 190, 182), width=S)
        d.text((x0 - 48 * S, y - 9 * S), f'{t:.1f}', fill=muted, font=f_small)

    grid = np.linspace(0.0, ymax, 140)
    step = (x1 - x0) / len(order)
    half_w = step * 0.36

    for idx, c in enumerate(order):
        cx = x0 + step * (idx + 0.5)
        samples = np.clip(raw_map[c], 0, ymax)
        dens = _kde_density(samples, grid)
        # Keep non-trivial density range
        p01, p99 = float(np.percentile(samples, 0.5)), float(np.percentile(samples, 99.5))
        left_pts, right_pts = [], []
        for gv, dv in zip(grid, dens):
            if gv < max(0.0, p01 - 0.12) or gv > min(ymax, p99 + 0.12):
                continue
            py = y1 - (y1 - y0) * (gv / ymax)
            dx = dv * half_w
            left_pts.append((cx - dx, py))
            right_pts.append((cx + dx, py))
        if len(left_pts) >= 2:
            poly = left_pts + right_pts[::-1]
            d.polygon(poly, fill=teal, outline=teal_edge)

        dstat = stats['descriptive'][c]
        # Whisker line (P05 to P95)
        y_lo = y1 - (y1 - y0) * (float(np.percentile(samples, 5)) / ymax)
        y_hi = y1 - (y1 - y0) * (min(ymax, dstat['cpu_p95']) / ymax)
        d.line([(cx, y_lo), (cx, y_hi)], fill=teal_edge, width=2 * S)

        # Median (yellow horizontal bar)
        y_med = y1 - (y1 - y0) * (dstat['cpu_median'] / ymax)
        d.line([(cx - half_w * 0.65, y_med), (cx + half_w * 0.65, y_med)], fill=yellow, width=4 * S)

        # Mean (black diamond)
        y_mean = y1 - (y1 - y0) * (dstat['cpu_mean'] / ymax)
        r = 7 * S
        d.polygon([(cx, y_mean - r), (cx + r, y_mean), (cx, y_mean + r), (cx - r, y_mean)], fill=(28, 35, 32))

        # 95th percentile (red triangle)
        y_p95 = y1 - (y1 - y0) * (min(ymax, dstat['cpu_p95']) / ymax)
        tr = 8 * S
        d.polygon([(cx, y_p95 - tr), (cx - tr, y_p95 + tr * 0.75), (cx + tr, y_p95 + tr * 0.75)], fill=red)

        lbl = names[c]
        d.text((cx - len(lbl) * 7.5 * S, y1 + 16 * S), lbl, fill=ink, font=f_small)
        d.text((cx - 22 * S, y1 + 38 * S), f"{dstat['cpu_median']:.2f}", fill=muted, font=_load_font(12 * S))

    # Legend top-left
    lx, ly = x0 + 18 * S, y0 + 10 * S
    d.rectangle([lx - 10 * S, ly - 8 * S, lx + 420 * S, ly + 30 * S], fill=(250, 248, 242), outline=(215, 212, 202))
    d.line([(lx, ly + 11 * S), (lx + 24 * S, ly + 11 * S)], fill=yellow, width=4 * S)
    d.text((lx + 32 * S, ly + 1 * S), '中位数 (Median)', fill=ink, font=f_small)
    rx = lx + 162 * S
    r = 6 * S
    d.polygon([(rx, ly + 11 * S - r), (rx + r, ly + 11 * S), (rx, ly + 11 * S + r), (rx - r, ly + 11 * S)], fill=(28, 35, 32))
    d.text((rx + 14 * S, ly + 1 * S), '均值 (Mean)', fill=ink, font=f_small)
    tx = lx + 286 * S
    tr = 7 * S
    d.polygon([(tx, ly + 11 * S - tr), (tx - tr, ly + 11 * S + tr * 0.75), (tx + tr, ly + 11 * S + tr * 0.75)], fill=red)
    d.text((tx + 14 * S, ly + 1 * S), 'P95 慢帧', fill=ink, font=f_small)

    img = img.resize((1600, 700), Image.Resampling.LANCZOS)
    img.save(Path(out) / 'cpu-violin.png')
