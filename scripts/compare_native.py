"""Join exported Unity runs with Web trials (desktop or HMD-simulation).
Computes WebXRIT-aligned frame-time, VR frame-budget, and de-correlated Mann-Whitney U statistics.
Keep different memory/CPU scopes clearly labelled.
"""
import argparse
import csv
import gzip
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
import numpy as np

from stats_analysis import block_aggregate, ljung_box, mann_whitney_u

ROOT = Path(__file__).resolve().parents[1]


def average(values):
    values = [v for v in values if v is not None and math.isfinite(v)]
    return statistics.mean(values) if values else None


def valid(frames, key):
    return [r[key] for r in frames if r.get(key) is not None and math.isfinite(r[key]) and r[key] >= 0]


def frame_stats(frames, cpu_key, heap_val, switches, first_ms):
    dt = [x['dt'] for x in frames if x.get('dt') is not None and x['dt'] > 0]
    dt_desc = sorted(dt, reverse=True)
    dt_arr = np.array(dt, dtype=float)
    fps_arr = 1000.0 / dt_arr

    def low(fraction):
        return 1000.0 / average(dt_desc[:math.ceil(len(dt_desc) * fraction)]) if len(dt_desc) >= 1 / fraction else None

    return dict(
        fps=1000.0 / float(np.mean(dt_arr)),
        fps_p90=float(np.percentile(fps_arr, 10)),
        low1=low(0.01),
        low01=low(0.001),
        ft_mean_ms=float(np.mean(dt_arr)),
        ft_sd_ms=float(np.std(dt_arr, ddof=1)) if len(dt_arr) > 1 else 0.0,
        ft_p95_ms=float(np.percentile(dt_arr, 95)),
        over_72hz_pct=float(100.0 * np.mean(dt_arr > 1000.0 / 72.0)),
        over_90hz_pct=float(100.0 * np.mean(dt_arr > 1000.0 / 90.0)),
        cpu_scope_ms=average(valid(frames, cpu_key)),
        gpu_ms=average(valid(frames, 'gpu')),
        switch_ms=average(e.get('interactive_ms') for e in switches),
        input_proxy_ms=average(
            [v for f in frames for v in (f.get('inputs') or [])]
            if any('inputs' in f for f in frames)
            else valid(frames, 'input_submit_ms')
        ),
        first_ms=first_ms,
        heap_scope_mib=heap_val,
    )


def load_web(p: Path):
    opener = gzip.open if p.suffix == '.gz' else open
    with opener(p, 'rt', encoding='utf-8') as f:
        d = json.load(f)
    frames = d['frames']
    heap = (d['summary'].get('heap_end') or 0) / 1048576.0 if d['summary'].get('heap_end') else None
    meta = dict(
        width=d.get('width'), height=d.get('height'),
        stereo=bool(d.get('flags', {}).get('stereo', False)),
        gpu=d.get('environment', {}).get('gpu', 'unknown'),
        frames=frames,
    )
    return frame_stats(frames, 'cpu', heap, d.get('switches', []), d.get('first_ms')), meta


def load_native(p: Path):
    d = json.loads(p.read_text(encoding='utf-8-sig'))
    if d.get('exhibition') != 'nocturne-21':
        raise ValueError(f'{p}: 需要 21 件藏品版本的 Unity 采样文件')
    frames = d['frames']
    meta = dict(
        width=d.get('width'), height=d.get('height'),
        stereo=bool(d.get('stereo', False)),
        gpu=d.get('gpuName', 'unknown'),
        unity=d.get('unity', 'unknown'),
        frames=frames,
    )
    return frame_stats(frames, 'cpu', frames[-1]['managedMB'], d.get('switches', []), d.get('first_ms')), meta


def fmt(v, n=2):
    if v is None or not math.isfinite(v):
        return '—'
    return f'{v:,.{n}f}'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('native', nargs='*', type=Path, help='Unity native-*.json files')
    parser.add_argument('--web', nargs='*', type=Path, help='Web full-opt trial files (.json or .json.gz)')
    parser.add_argument('--web-base', nargs='*', type=Path, help='Optional Web base trial files (.json or .json.gz)')
    parser.add_argument('--out', type=Path, default=ROOT / 'results/native-comparison.csv')
    parser.add_argument('--report', type=Path, default=None, help='Optional Markdown comparison report path')
    parser.add_argument('--profile-label', type=str, default='同机对照')
    args = parser.parse_args()

    web_files = args.web if args.web else sorted((ROOT / 'results').glob('full-*.json.gz'))
    if not web_files:
        raise SystemExit('未找到 Web 采样文件，请通过 --web 指定或先生成 results/full-*.json.gz')
    if not args.native:
        raise SystemExit('请传入至少一个 Unity native-*.json 采样文件')

    groups = {'Web 全开版': [], 'Unity 原生版': []}
    metas = defaultdict(list)
    for p in web_files:
        row, meta = load_web(p)
        groups['Web 全开版'].append(row)
        metas['Web 全开版'].append(meta)
    for p in args.native:
        row, meta = load_native(p)
        groups['Unity 原生版'].append(row)
        metas['Unity 原生版'].append(meta)
    if args.web_base:
        groups['Web 基础版'] = []
        for p in args.web_base:
            row, meta = load_web(p)
            groups['Web 基础版'].append(row)
            metas['Web 基础版'].append(meta)

    w_res = (metas['Web 全开版'][0]['width'], metas['Web 全开版'][0]['height'])
    u_res = (metas['Unity 原生版'][0]['width'], metas['Unity 原生版'][0]['height'])
    if w_res != u_res:
        print(f'WARNING: 分辨率不一致! Web={w_res[0]}x{w_res[1]} vs Unity={u_res[0]}x{u_res[1]}')

    metrics_spec = [
        ('fps', '平均 FPS', 2, '同路线三轮中位数'),
        ('fps_p90', '90th 百分位 FPS（90%帧≥）', 2, '对齐 WebXRIT 表 1'),
        ('low1', '1% low（FPS）', 2, '最慢 1% 帧间隔倒数'),
        ('low01', '0.1% low（FPS）', 2, '最慢 0.1% 帧间隔倒数'),
        ('ft_mean_ms', '帧间隔均值 FT（ms）', 2, '连续提交间隔'),
        ('ft_sd_ms', '帧间隔标准差 SD（ms）', 2, '帧节奏稳定性'),
        ('ft_p95_ms', '帧间隔 P95（ms）', 2, '慢帧尾部分布'),
        ('over_72hz_pct', '超 72 Hz 帧预算比例（%）', 1, 'Quest 3 原生门槛 13.89 ms'),
        ('over_90hz_pct', '超 90 Hz 帧预算比例（%）', 1, 'Quest 3 理想门槛 11.11 ms'),
        ('gpu_ms', 'GPU 帧耗时（ms）', 3, 'WebGL timer query / Unity FrameTiming'),
        ('cpu_scope_ms', 'CPU 耗时（ms）', 3, 'JS更新与提交 / 引擎CPU帧（不同口径）'),
        ('switch_ms', '切厅首帧耗时（ms）', 1, '请求至首幅交互帧'),
        ('input_proxy_ms', '合成输入到提交（ms）', 3, '合成点击到提交 / 路线触发到帧末'),
        ('first_ms', '首屏时间（ms）', 1, '浏览器导航起点 / Unity 引擎时钟起点'),
        ('heap_scope_mib', '托管/脚本内存（MiB）', 2, 'JS堆 / 已用Mono托管内存（不同口径）'),
    ]
    non_comparable_pct = {'first_ms', 'cpu_scope_ms', 'heap_scope_mib', 'input_proxy_ms'}

    def med(group_name, key):
        vals = [r[key] for r in groups[group_name] if r.get(key) is not None]
        return statistics.median(vals) if vals else None

    args.out.parent.mkdir(parents=True, exist_ok=True)
    has_base = 'Web 基础版' in groups
    with args.out.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        head = ['指标'] + (['Web 基础版'] if has_base else []) + ['Web 全开版', 'Unity 原生版', 'Web 全开相对 Unity %', '口径说明']
        w.writerow(head)
        md_rows = []
        for k, label, dec, note in metrics_spec:
            wv = med('Web 全开版', k)
            uv = med('Unity 原生版', k)
            delta = 100.0 * (wv - uv) / uv if (wv is not None and uv and k not in non_comparable_pct) else None
            row_csv = [label]
            row_md = [label]
            if has_base:
                bv = med('Web 基础版', k)
                row_csv.append(bv)
                row_md.append(fmt(bv, dec))
            row_csv.extend([wv, uv, delta, note])
            row_md.extend([fmt(wv, dec), fmt(uv, dec), (f'{delta:+.1f}%' if delta is not None else '口径不同'), note])
            w.writerow(row_csv)
            md_rows.append(row_md)

    # Paper-grade 4s-block Mann-Whitney U test on Frame Time (dt) between Web Full & Unity Native
    web_ft_blocks = [b for m in metas['Web 全开版'] for b in block_aggregate(m['frames'], 'dt', 4.0)]
    uni_ft_blocks = [b for m in metas['Unity 原生版'] for b in block_aggregate(m['frames'], 'dt', 4.0)]
    _, lb_w = ljung_box(np.array(web_ft_blocks), 3)
    _, lb_u = ljung_box(np.array(uni_ft_blocks), 3)
    mw_ft = mann_whitney_u(np.array(uni_ft_blocks), np.array(web_ft_blocks))

    print(f'Wrote CSV -> {args.out}')
    print(f"Web Full FPS={fmt(med('Web 全开版', 'fps'))} | Unity Native FPS={fmt(med('Unity 原生版', 'fps'))} | FT Mann-Whitney p={mw_ft['p_raw']:.4g}, VDA={mw_ft['vda']:.2f} ({mw_ft['effect']})")

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        headers = ['指标'] + (['Web 基础版'] if has_base else []) + ['Web 全开版', 'Unity 原生版', 'Web 全开相对 Unity', '口径说明']
        tbl = '\n'.join(['| ' + ' | '.join(r) + ' |' for r in [headers, ['---'] * len(headers), *md_rows]])
        u_meta = metas['Unity 原生版'][0]
        w_meta = metas['Web 全开版'][0]
        md = f"""# 《夜航藏室》原生 Unity 与 WebXR 模拟头显同机性能对比报告

实验配置：**{args.profile_label}** · 渲染分辨率 Web `{w_meta['width']}×{w_meta['height']}`（Stereo=`{w_meta['stereo']}`） vs. Unity `{u_meta['width']}×{u_meta['height']}`（Stereo=`{u_meta['stereo']}`）

## 一、测试环境与头显模拟条件

- **Web 端渲染器**：`{w_meta['gpu']}`（共 {len(groups['Web 全开版'])} 轮独立冷启动）
- **Unity 端渲染器**：`{u_meta['gpu']}` · Unity `{u_meta['unity']}`（共 {len(groups['Unity 原生版'])} 轮独立冷启动）
- **对称模拟条件**：两端在同一主机上执行相同的 24 秒三厅固定漫游与拿放路线，对齐双眼立体渲染（IPD = 0.064 m）、等效像素渲染缓冲尺寸与关闭 VSync，并以 Meta Quest 3 的 **72 Hz（13.89 ms）** 与 **90 Hz（11.11 ms）** 作为统一单帧预算标尺。

## 二、核心性能指标对比

{tbl}

## 三、去自相关统计检验（对齐 WebXRIT §5.2）

将两端逐帧间隔（Frame Time）按 **4 秒非重叠时间块**聚合（Web $n = {len(web_ft_blocks)}$ 块，Ljung-Box $p = {lb_w:.3f}$；Unity $n = {len(uni_ft_blocks)}$ 块，Ljung-Box $p = {lb_u:.3f}$），执行双向 Mann-Whitney U 检验（Unity 相对 Web 全开版）：

- **帧间隔差异检验**：$p = {mw_ft['p_raw']:.4g}$，秩二列相关 $r_{{\\text{{rb}}}} = {mw_ft['r_rb']:+.2f}$，Vargha-Delaney 优势概率 $A = {mw_ft['vda']:.2f}$（**{mw_ft['effect']}** 效应；$A > 0.5$ 表示 Unity 帧间隔更短、帧率更高）。
"""
        args.report.write_text(md, encoding='utf-8')
        print(f'Wrote Report -> {args.report}')


if __name__ == '__main__':
    main()
