"""Paper-grade statistical analysis for Nocturne Museum benchmarks.
Follows the WebXRIT (ACM EICS 2026, Section 5) methodology:
  1. Descriptive stats (Mean, Median, SD, P95, 90th-perc FPS, VR frame-budget exceedance)
  2. Temporal autocorrelation check via Ljung-Box test on raw & block-aggregated series
  3. Non-parametric pairwise Mann-Whitney U tests with tie correction + Bonferroni adjustment
  4. Effect size via rank-biserial correlation (r_rb) and Vargha-Delaney A
Pure Python + NumPy (no scipy/statsmodels dependency required).
"""
import gzip
import json
import math
from pathlib import Path
import numpy as np


def _gammaincc(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) for chi-square upper-tail p-values."""
    if x <= 0.0:
        return 1.0
    if a <= 0.0:
        return 0.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        # Series representation for P(a, x), then Q = 1 - P
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(200):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-13:
                break
        p = total * math.exp(-x + a * math.log(x) - gln)
        return max(0.0, min(1.0, 1.0 - p))
    # Lentz continued fraction for Q(a, x)
    b = x + 1.0 - a
    c = 1e30
    d = 1.0 / b
    h = d
    for i in range(1, 200):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-30:
            d = 1e-30
        c = b + an / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-13:
            break
    q = math.exp(-x + a * math.log(x) - gln) * h
    return max(0.0, min(1.0, q))


def chi2_sf(q_stat: float, df: int) -> float:
    if df <= 0 or q_stat <= 0:
        return 1.0
    return _gammaincc(df / 2.0, q_stat / 2.0)


def ljung_box(series: np.ndarray, max_lag: int) -> tuple[float, float]:
    """Ljung-Box Q statistic and p-value up to max_lag."""
    x = np.asarray(series, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    lag = min(max_lag, max(1, n // 3))
    if n < 6 or np.std(x) < 1e-12:
        return 0.0, 1.0
    xc = x - np.mean(x)
    denom = float(np.dot(xc, xc))
    q = 0.0
    for k in range(1, lag + 1):
        rk = float(np.dot(xc[:-k], xc[k:])) / denom
        q += (rk * rk) / (n - k)
    q *= n * (n + 2)
    return q, chi2_sf(q, lag)


def _rankdata(arr: np.ndarray) -> tuple[np.ndarray, float]:
    """Average ranks (1-based) and tie correction term sum(t^3 - t)."""
    n = len(arr)
    order = np.argsort(arr, kind='mergesort')
    sorted_vals = arr[order]
    ranks = np.empty(n, dtype=float)
    tie_term = 0.0
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = avg_rank
        t = j - i
        if t > 1:
            tie_term += t * (t * t - 1)
        i = j
    return ranks, tie_term


def mann_whitney_u(x: np.ndarray, y: np.ndarray) -> dict:
    """Two-sided Mann-Whitney U test (x = treatment/opt, y = comparison/off).
    Returns U, p_raw, r_rb (positive means x < y for latency metrics), and Vargha-Delaney A.
    """
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    n1, n2 = len(a), len(b)
    if n1 == 0 or n2 == 0:
        return {'u': 0.0, 'p_raw': 1.0, 'r_rb': 0.0, 'vda': 0.5, 'effect': 'Negligible'}
    combined = np.concatenate([a, b])
    ranks, tie_term = _rankdata(combined)
    r1 = float(np.sum(ranks[:n1]))
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    # Probability that comparison (b) > full (a), i.e., full has LOWER latency:
    # u2 counts pairs where b_j > a_i (plus 0.5 for ties).
    vda = u2 / (n1 * n2)
    r_rb = 2.0 * vda - 1.0  # in [-1, 1]; > 0 means `a` (full) is faster (lower ms) than `b`

    mu = n1 * n2 / 2.0
    N = n1 + n2
    var = (n1 * n2 / 12.0) * ((N + 1.0) - tie_term / (N * (N - 1.0))) if N > 1 else 0.0
    if var <= 0:
        p_raw = 1.0
    else:
        z = (abs(u1 - mu) - 0.5) / math.sqrt(var)
        z = max(0.0, z)
        p_raw = math.erfc(z / math.sqrt(2.0))

    mag = abs(r_rb)
    if mag < 0.11:
        effect = 'Negligible'
    elif mag < 0.28:
        effect = 'Small'
    elif mag < 0.43:
        effect = 'Moderate'
    else:
        effect = 'Large'
    return {
        'u': float(u2),
        'p_raw': float(p_raw),
        'r_rb': float(r_rb),
        'vda': float(vda),
        'effect': effect
    }


def block_aggregate(frames: list[dict], key: str, block_s: float = 4.0) -> list[float]:
    """Aggregate raw frame series into non-overlapping time blocks (WebXRIT §5.2)."""
    if not frames:
        return []
    t0 = frames[0]['t']
    buckets: dict[int, list[float]] = {}
    for f in frames:
        v = f.get(key)
        if v is None or not math.isfinite(v) or (key == 'dt' and v <= 0):
            continue
        idx = int((f['t'] - t0) / (block_s * 1000.0))
        buckets.setdefault(idx, []).append(float(v))
    # Keep blocks with sufficient samples (>= 60 frames for a 4s block at 60Hz)
    return [float(np.mean(vals)) for _, vals in sorted(buckets.items()) if len(vals) >= 30]


def analyze_results(results_dir: Path, conditions: list[str], block_s: float = 4.0) -> dict:
    """Run complete descriptive + inferential analysis across all conditions."""
    raw_series: dict[str, dict[str, np.ndarray]] = {}
    block_series: dict[str, dict[str, np.ndarray]] = {}
    lb_raw_p: dict[str, float] = {}
    lb_block_p: dict[str, float] = {}
    descriptive: dict[str, dict] = {}

    for cond in conditions:
        dts, cpus, gpus = [], [], []
        cpu_blocks, gpu_blocks, dt_blocks = [], [], []
        first_trial_cpu = None
        for p in sorted(results_dir.glob(f'{cond}-*.json.gz')):
            with gzip.open(p, 'rt', encoding='utf-8') as f:
                trial = json.load(f)
            frames = trial['frames']
            t_dt = [fr['dt'] for fr in frames if fr.get('dt') and fr['dt'] > 0]
            t_cpu = [fr['cpu'] for fr in frames if fr.get('cpu') is not None and math.isfinite(fr['cpu'])]
            t_gpu = [fr['gpu'] for fr in frames if fr.get('gpu') is not None and math.isfinite(fr['gpu'])]
            if first_trial_cpu is None:
                first_trial_cpu = np.array(t_cpu, dtype=float)
            dts.extend(t_dt)
            cpus.extend(t_cpu)
            gpus.extend(t_gpu)
            cpu_blocks.extend(block_aggregate(frames, 'cpu', block_s))
            gpu_blocks.extend(block_aggregate(frames, 'gpu', block_s))
            dt_blocks.extend(block_aggregate(frames, 'dt', block_s))

        dt_arr = np.array(dts, dtype=float)
        cpu_arr = np.array(cpus, dtype=float)
        gpu_arr = np.array(gpus, dtype=float)
        fps_arr = 1000.0 / dt_arr

        raw_series[cond] = {'dt': dt_arr, 'cpu': cpu_arr, 'gpu': gpu_arr, 'fps': fps_arr}
        block_series[cond] = {
            'cpu': np.array(cpu_blocks, dtype=float),
            'gpu': np.array(gpu_blocks, dtype=float),
            'dt': np.array(dt_blocks, dtype=float)
        }
        _, p_r = ljung_box(first_trial_cpu, max_lag=30)
        _, p_b = ljung_box(block_series[cond]['cpu'], max_lag=3)
        lb_raw_p[cond] = p_r
        lb_block_p[cond] = p_b

        descriptive[cond] = {
            'n_frames': int(len(dt_arr)),
            'n_blocks': int(len(cpu_blocks)),
            'fps_mean': float(1000.0 / np.mean(dt_arr)),
            'fps_median': float(np.median(fps_arr)),
            'fps_sd': float(np.std(fps_arr, ddof=1)),
            'fps_p90': float(np.percentile(fps_arr, 10)),  # 90% of frames >= this FPS
            'ft_mean': float(np.mean(dt_arr)),
            'ft_median': float(np.median(dt_arr)),
            'ft_sd': float(np.std(dt_arr, ddof=1)),
            'ft_p95': float(np.percentile(dt_arr, 95)),
            'over_60hz_pct': float(100.0 * np.mean(dt_arr > (1000.0 / 60.0 + 0.5))),
            'over_72hz_pct': float(100.0 * np.mean(dt_arr > (1000.0 / 72.0))),
            'over_90hz_pct': float(100.0 * np.mean(dt_arr > (1000.0 / 90.0))),
            'cpu_mean': float(np.mean(cpu_arr)),
            'cpu_median': float(np.median(cpu_arr)),
            'cpu_sd': float(np.std(cpu_arr, ddof=1)),
            'cpu_p95': float(np.percentile(cpu_arr, 95)),
            'gpu_mean': float(np.mean(gpu_arr)) if len(gpu_arr) else None,
            'gpu_median': float(np.median(gpu_arr)) if len(gpu_arr) else None,
            'gpu_sd': float(np.std(gpu_arr, ddof=1)) if len(gpu_arr) else None,
            'gpu_p95': float(np.percentile(gpu_arr, 95)) if len(gpu_arr) else None,
            'lb_raw_p': float(p_r),
            'lb_block_p': float(p_b)
        }

    # Pairwise comparisons: full vs. every other condition on 4-second de-correlated blocks
    others = [c for c in conditions if c != 'full']
    m = len(others)
    pairwise_cpu = {}
    pairwise_gpu = {}
    for cond in others:
        res_c = mann_whitney_u(block_series['full']['cpu'], block_series[cond]['cpu'])
        res_c['delta_mean_ms'] = float(np.mean(block_series[cond]['cpu']) - np.mean(block_series['full']['cpu']))
        res_c['p_adj'] = float(min(1.0, res_c['p_raw'] * m))
        res_c['significant'] = bool(res_c['p_adj'] < 0.05)
        pairwise_cpu[cond] = res_c

        res_g = mann_whitney_u(block_series['full']['gpu'], block_series[cond]['gpu'])
        res_g['delta_mean_ms'] = float(np.mean(block_series[cond]['gpu']) - np.mean(block_series['full']['gpu']))
        res_g['p_adj'] = float(min(1.0, res_g['p_raw'] * m))
        res_g['significant'] = bool(res_g['p_adj'] < 0.05)
        pairwise_gpu[cond] = res_g

    out = {
        'block_seconds': block_s,
        'bonferroni_tests': m,
        'bonferroni_alpha': 0.05 / m,
        'descriptive': descriptive,
        'pairwise_cpu': pairwise_cpu,
        'pairwise_gpu': pairwise_gpu,
        'raw_cpu_samples': {k: v['cpu'] for k, v in raw_series.items()}
    }
    return out


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    conds = ['base', 'full', 'instances', 'lod', 'cull', 'ktx', 'lazy', 'prefetch', 'worker', 'pool', 'reuse']
    res = analyze_results(root / 'results', conds)
    serializable = {k: v for k, v in res.items() if k != 'raw_cpu_samples'}
    (root / 'results' / 'stats-summary.json').write_text(json.dumps(serializable, indent=2, ensure_ascii=False), encoding='utf-8')
    print('Wrote results/stats-summary.json')
    for c in ['base', 'instances', 'lod', 'cull', 'pool', 'reuse']:
        pc = res['pairwise_cpu'][c]
        pg = res['pairwise_gpu'][c]
        print(f"{c:10s} | CPU Δ={pc['delta_mean_ms']:+.3f}ms p_adj={pc['p_adj']:.4g} r_rb={pc['r_rb']:+.2f} ({pc['effect']}) | GPU Δ={pg['delta_mean_ms']:+.3f}ms p_adj={pg['p_adj']:.4g} ({pg['effect']})")
