"""Capture/compare same-vantage three-hall screenshots across WebXR (main) and Native Unity (Before / After).
Computes PSNR & global SSIM between Unity Before vs. Unity After (verifying visual parity of -museumOpt)
and produces a clean 3x3 high-resolution comparison grid for the final course report.
"""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]


def _font(size: int):
    for p in (r'C:\Windows\Fonts\msyh.ttc', r'C:\Windows\Fonts\simhei.ttf', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def luma(img: Image.Image) -> np.ndarray:
    a = np.asarray(img.convert('RGB'), dtype=np.float64)
    return 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]


def psnr_ssim(img_a: Image.Image, img_b: Image.Image):
    if img_a.size != img_b.size:
        img_b = img_b.resize(img_a.size, Image.Resampling.LANCZOS)
    a = np.asarray(img_a.convert('RGB'), dtype=np.float64)
    b = np.asarray(img_b.convert('RGB'), dtype=np.float64)
    mse = float(np.mean((a - b) ** 2))
    psnr = 99.9 if mse < 1e-12 else 10.0 * math.log10((255.0 ** 2) / mse)
    # 8x8 block SSIM on luminance (pure NumPy, matches standard perceptual SSIM closely)
    ya, yb = luma(img_a), luma(img_b)
    h, w = (ya.shape[0] // 8) * 8, (ya.shape[1] // 8) * 8
    ya = ya[:h, :w].reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 64)
    yb = yb[:h, :w].reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 64)
    mu_a = ya.mean(axis=1)
    mu_b = yb.mean(axis=1)
    va = ya.var(axis=1)
    vb = yb.var(axis=1)
    cov = ((ya - mu_a[:, None]) * (yb - mu_b[:, None])).mean(axis=1)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    ssim = float(np.mean(((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))))
    return psnr, ssim


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--snaps-dir', type=Path, default=ROOT / 'results/hmd-sim/snaps')
    p.add_argument('--web-dir', type=Path, default=ROOT / 'results')
    p.add_argument('--out', type=Path, default=ROOT / 'results/hmd-sim/unity-vs-web-quality.jpg')
    p.add_argument('--metrics-out', type=Path, default=ROOT / 'results/hmd-sim/quality-metrics.json')
    a = p.parse_args()

    halls = [
        (1, '第一厅 · 天文仪器厅（星衡天球仪）'),
        (2, '第二厅 · 青花瓷器厅（青花星象瓶）'),
        (3, '第三厅 · 潮汐器物厅（潮汐星盘）'),
    ]
    cols = [
        ('WebXR 改进后 (Three.js)', lambda h: a.web_dir / f'full-hall{h}.png'),
        ('原生 Unity 改进前 (默认)', lambda h: a.snaps_dir / f'unity-before-hall{h}.png'),
        ('原生 Unity 改进后 (-museumOpt)', lambda h: a.snaps_dir / f'unity-after-hall{h}.png'),
    ]

    tw, th = 560, 315
    pad = 20
    top_h = 84
    row_lbl_h = 32
    W = pad + len(cols) * (tw + pad)
    H = top_h + len(halls) * (row_lbl_h + th + pad) + 12

    bg = (250, 248, 242); ink = (37, 50, 46); muted = (105, 114, 108); border = (210, 214, 206)
    canvas = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(canvas)
    ft = _font(22); fs = _font(14); fc = _font(15)
    d.text((pad, 16), '同机位三厅画质一致性对照：WebXR（改进后）vs. 原生 Unity（改进前 / 改进后）', fill=ink, font=ft)

    metrics = {}
    for ci, (cname, _) in enumerate(cols):
        cx = pad + ci * (tw + pad)
        d.text((cx, 54), cname, fill=ink, font=fc)

    for ri, (hid, htitle) in enumerate(halls):
        ry = top_h + ri * (row_lbl_h + th + pad)
        imgs = []
        for _, path_fn in cols:
            im = Image.open(path_fn(hid)).convert('RGB')
            imgs.append(im)
        u_psnr, u_ssim = psnr_ssim(imgs[1], imgs[2])
        metrics[f'hall{hid}'] = {
            'title': htitle,
            'unity_before_vs_after_psnr_db': round(u_psnr, 2),
            'unity_before_vs_after_ssim': round(u_ssim, 4),
            'web_mean_luma': round(float(luma(imgs[0]).mean()), 2),
            'unity_before_mean_luma': round(float(luma(imgs[1]).mean()), 2),
            'unity_after_mean_luma': round(float(luma(imgs[2]).mean()), 2),
        }
        d.text((pad, ry + 4), f'{htitle}    （Unity 改进前后画质一致度：PSNR = {u_psnr:.2f} dB，SSIM = {u_ssim:.4f}）', fill=muted, font=fs)
        for ci, im in enumerate(imgs):
            cx = pad + ci * (tw + pad)
            cy = ry + row_lbl_h
            thumb = im.resize((tw, th), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (cx, cy))
            d.rectangle([cx, cy, cx + tw - 1, cy + th - 1], outline=border, width=1)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(a.out, quality=93)
    a.metrics_out.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Wrote {a.out}')
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
