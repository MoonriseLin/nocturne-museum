"""Derive world-space VIA bounds from the existing QMS1 headers and room transforms."""
from itertools import product
import json
from math import cos, dist, isfinite, sin
from pathlib import Path
from struct import Struct

ASSETS = Path(__file__).resolve().parents[1] / "web" / "assets"
HEADER = Struct("<4sII6f")


def model_bounds(model, level):
    path = ASSETS / f"{model}_{level}.bin"
    with path.open("rb") as source:
        magic, vertices, indices, *bounds = HEADER.unpack(source.read(HEADER.size))
    size = path.stat().st_size
    if magic != b"QMS1" or size != HEADER.size + vertices * 16 + indices * 2:
        raise ValueError(f"无效的 QMS1 文件：{path}")
    minimum, span = bounds[:3], bounds[3:]
    if not all(isfinite(value) for value in bounds) or any(value < 0 for value in span):
        raise ValueError(f"无效的 QMS1 边界：{path}")
    return minimum, [lo + length for lo, length in zip(minimum, span)], size


def exhibit_bounds(exhibit):
    lo_min, lo_max, lo_bytes = model_bounds(exhibit["model"], "lo")
    hi_min, hi_max, hi_bytes = model_bounds(exhibit["model"], "hi")
    axes = [(min(a, c), max(b, d)) for a, b, c, d in zip(lo_min, lo_max, hi_min, hi_max)]
    s, c, r = exhibit["s"], cos(exhibit["rot"]), sin(exhibit["rot"])
    corners = [
        (s * (c*x + r*z) + exhibit["x"], s*y + exhibit["y"], s * (-r*x + c*z) + exhibit["z"])
        for x, y, z in product(*axes)
    ]
    minimum = [min(axis) for axis in zip(*corners)]
    maximum = [max(axis) for axis in zip(*corners)]
    center = [(lo + hi) / 2 for lo, hi in zip(minimum, maximum)]
    return dict(worldMin=minimum, worldMax=maximum, center=center,
                radius=dist(minimum, center), loBytes=lo_bytes, hiBytes=hi_bytes)


def main():
    manifest = json.loads((ASSETS / "museum.json").read_text(encoding="utf-8"))
    rooms = {}
    for room in manifest["rooms"]:
        key = room["key"]
        exhibits = sorted(room["exhibits"], key=lambda exhibit: exhibit["variant"])
        if [e["variant"] for e in exhibits] != list(range(7)):
            raise ValueError(f"{key} 的展品索引无效")
        rooms[key] = dict(
            exhibits=[exhibit_bounds(e) for e in exhibits],
            mural=dict(worldMin=[-7.7, -.13, -8.865], worldMax=[7.7, 7.57, -8.815],
                       bytes=(ASSETS / f"{key}-plate.jpg").stat().st_size),
            ktxBytes=(ASSETS / f"{key}.ktx2").stat().st_size,
            pngBytes=(ASSETS / f"{key}.png").stat().st_size,
        )
    if len(rooms) != 3:
        raise ValueError("展厅数量无效")
    data = dict(rooms=rooms, stoneBytes=(ASSETS / "basalt.jpg").stat().st_size)
    (ASSETS / "via-bounds.json").write_text(
        json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
