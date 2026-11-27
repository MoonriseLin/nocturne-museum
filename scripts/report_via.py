"""Build the VIA CSV, figures, and Chinese reports from completed local measurements."""
import csv
from datetime import datetime, timedelta, timezone
import gzip
import json
import os
from pathlib import Path
from statistics import median

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.ticker import PercentFormatter
from PIL import Image, ImageDraw, ImageFont
try:
    from markdown import markdown as render_markdown

    def html_fragment(markdown):
        return render_markdown(markdown, extensions=["tables", "fenced_code"])
except ImportError:
    from markdown_it import MarkdownIt
    html_fragment = MarkdownIt("commonmark", {"html": False}).enable("table").render

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results" / "via"
DOCS = ROOT / "docs"
HALLS = ("星轨厅", "青花厅", "潮汐厅")
VIEWS = {"narrow": "窄视角", "default": "默认入口", "wide": "广角"}
NETWORKS = ("fast3g", "10mbps", "30mbps", "local")
CONDITIONS = ("control", "via")
METRICS = ("inview_lo_complete_ms", "inview_hi_complete_ms", "hall_complete_ms")
FIGURES = (
    "fig1-network-comparison.png",
    "fig2-viewpoint-sensitivity.png",
    "fig3-progressive-curve.png",
    "fig4-timeline-screenshots.jpg",
)
INK, MUTED, BASE, VIA = "#263831", "#4b6259", "#657e90", "#2b806e"
CSV_FIELDS = ("section", "network", "hall", "view", "condition", "subject", "metric", "unit",
              "n", "median", "min", "max", "raw_files")


def read(name):
    file = DATA / name
    with (gzip.open(file, "rt", encoding="utf-8") if file.suffix == ".gz"
          else file.open(encoding="utf-8")) as handle:
        return json.load(handle)


def stat(values):
    samples = [x for x in values if x is not None]
    if not samples:
        return 0, None, None, None
    return len(samples), median(samples), min(samples), max(samples)


def gain(control, via):
    return 100 * (control - via) / control


def seconds(ms, places=3):
    return f"{ms / 1000:.{places}f}"


def present(value, digits):
    return "—" if value is None else f"{value:,.{digits}f}"


def select_font():
    families = ("PingFang SC", "Hiragino Sans GB", "STHeiti", "Songti SC", "Arial Unicode MS",
                "Noto Sans CJK SC")
    if override := os.environ.get("VIA_CJK_FONT"):
        return override
    for family in families:
        try:
            return font_manager.findfont(family, fallback_to_default=False)
        except ValueError:
            pass
    path = Path("/System/Library/Fonts/Hiragino Sans GB.ttc")
    if path.exists():
        return str(path)
    raise RuntimeError("找不到中文字体，请用 VIA_CJK_FONT 指定字体文件")


class Measurements:
    def __init__(self):
        self.env = read("environment.json")
        self.names = {net: self.env["networks"][net]["label"] for net in NETWORKS}
        self.tests = [(net, 0, "default") for net in NETWORKS]
        self.tests += [("10mbps", hall, "default") for hall in (1, 2)]
        self.tests += [("10mbps", 0, view) for view in ("narrow", "wide")]
        self.load, self.runtime, self.quality, self.timeline, self.rows = {}, {}, {}, {}, []
        for test in self.tests:
            net, hall, view = test
            for condition in CONDITIONS:
                files = [f"load-{net}-{hall}-{view}-{condition}-{rep}.json" for rep in range(1, 4)]
                runs = self.load[test, condition] = [read(name) for name in files]
                assert all(r["test"] == dict(net=net, hall=hall, view=view) and r["rep"] == rep
                           for rep, r in enumerate(runs, 1))
                for metric in (*METRICS, "first_frame_ms", "first_inview_lo_ms", "hall_lo_complete_ms"):
                    for field in (metric, f"abs_{metric}") if metric in METRICS else (metric,):
                        self.row("load", test, condition, "", field, "ms",
                                 [r["hallMetrics"][field] for r in runs], files)
                for run in runs:
                    self.validate(run)
            source = self.hall(test)
            self.hall_rows(test, source)
            for metric in METRICS:
                self.row("gain", test, "control→via", "", metric, "%",
                         [self.gain(test, metric)], [])
        for condition in CONDITIONS:
            files = [f"runtime-{condition}-{rep}.json.gz" for rep in range(1, 4)]
            runs = self.runtime[condition] = [read(name) for name in files]
            for run in runs:
                self.validate(run)
                assert run["duration_s"] == 24 and [v["hall"] for v in run["route"]["switches"]] == [1, 2]
            for key, unit in (("fps", "FPS"), ("low1", "FPS"), ("low01", "FPS"), ("cpu_ms", "ms"),
                              ("gpu_ms", "ms"), ("draws", "calls/frame"), ("triangles", "triangles/frame"),
                              ("heap_end", "bytes"), ("frames", "frames"), ("input_submit_ms", "ms")):
                self.row("runtime", ("local", "", "route"), condition, "", key, unit,
                         [r["route"]["summary"][key] for r in runs], files)
        for hall in range(3):
            file = f"quality-hall{hall}.json"
            q = self.quality[hall] = read(file)
            assert q["width"] == 960 and q["height"] == 540
            for key, unit in (("mae", "RGB 0–255"), ("psnrDb", "dB"), ("differentPixels", "pixels")):
                val = q[key]
                self.row("quality", ("local", hall, "default"), "control↔via", "", key, unit,
                         [val if val != "Infinity" else float("inf")], [file, *q["files"]])
        for net in ("fast3g", "10mbps"):
            for condition in CONDITIONS:
                file = f"timeline-{net}-{condition}.json"
                run = read(file)
                self.validate(run)
                captures = self.timeline[net, condition] = run["captures"]
                for i, capture in enumerate(captures, 1):
                    for key, val in capture.items():
                        if key != "filename":
                            unit = "ms" if key.endswith("_ms") else "items"
                            self.row("timeline", (net, 0, "default"), condition, f"t{i}", key, unit,
                                     [val], [file, capture["filename"]])

    def validate(self, run):
        assert not run["errors"] and not run["textureEvents"]
        assert run["environment"]["webgl2"] and run["environment"]["gpu"]
        if h := run.get("hallMetrics"):
            assert 0 <= h["abs_inview_lo_complete_ms"] <= h["abs_inview_hi_complete_ms"] <= h["abs_hall_complete_ms"]
            assert all(e["loRendered_ms"] <= e["hiRendered_ms"] for e in h["exhibits"].values())

    def row(self, section, test, condition, subject, metric, unit, values, raw):
        n, mid, low, high = stat(values)
        self.rows.append([section, *test, condition, subject, metric, unit, n, mid, low, high, ";".join(raw)])

    def hall(self, test):
        return self.load[test, "via"][0]["hallMetrics"]

    def hall_rows(self, test, hall):
        raw = [f"load-{test[0]}-{test[1]}-{test[2]}-via-1.json"]
        for key in ("inViewCount", "totalCount", "inViewLoBytes", "inViewHiBytes", "totalLoBytes", "totalHiBytes"):
            self.row("assets", test, "", "", key, "bytes" if "Bytes" in key else "items", [hall[key]], raw)
        for asset in hall["ranking"]:
            for key in ("rank", "inView", "angleDeg", "dist", "loBytes", "hiBytes"):
                self.row("ranking", test, "", asset["id"], key, "", [asset[key]], raw)
        camera = hall["camera"]
        for key, value in zip(("x", "y", "z", "yaw", "pitch", "fov"), (*camera["position"], camera["yaw"],
                                                                        camera["pitch"], camera["fov"])):
            self.row("camera", test, "", "", key, "", [value], raw)

    def load_stat(self, test, condition, metric):
        return stat([r["hallMetrics"][f"abs_{metric}"] for r in self.load[test, condition]])

    def gain(self, test, metric):
        return gain(*(self.load_stat(test, c, metric)[1] for c in CONDITIONS))

    def runtime_stat(self, condition, metric):
        return stat([r["route"]["summary"][metric] for r in self.runtime[condition]])

    def timeline_net(self):
        def score(net):
            control, via = [self.timeline[net, condition] for condition in CONDITIONS]
            settled = all(c[-1]["inViewHi"] == 4 for c in (control, via))
            contrast = via[0]["inViewLo"] - control[0]["inViewLo"] + via[1]["inViewHi"] - control[1]["inViewHi"]
            return settled, contrast
        return max(("fast3g", "10mbps"), key=score)


def save_figure(fig, index):
    fig.savefig(DATA / FIGURES[index], dpi=190, facecolor="white")
    plt.close(fig)


def grouped(ax, data, tests, labels, metrics):
    width = .34 / len(metrics)
    ymax = 0
    for j, test in enumerate(tests):
        for k, metric in enumerate(metrics):
            positions = []
            for i, (condition, color) in enumerate(zip(CONDITIONS, (BASE, VIA))):
                x = j + width * (2*k + i - (2*len(metrics)-1)/2)
                positions.append(x)
                _, med, low, high = data.load_stat(test, condition, metric)
                ax.bar(x, med/1000, width*.92, color=color, alpha=.55 if len(metrics)>1 and k==0 else 1,
                       yerr=[[(med-low)/1000], [(high-med)/1000]], capsize=2, error_kw={"linewidth":.8})
                ymax = max(ymax, high / 1000)
            endpoint = max(data.load_stat(test, c, metric)[3] for c in CONDITIONS) / 1000
            ax.annotate(f"{data.gain(test, metric):+.1f}%", (sum(positions)/2, endpoint),
                        xytext=(0, 5 + (6*k if len(metrics)>1 else 0)), textcoords="offset points", ha="center", fontsize=8, color=INK)
    ax.set_ylim(0, ymax*1.19)
    ax.set_xticks(range(len(labels)), labels)
    ax.set_ylabel("页面导航起算（秒）")
    ax.grid(axis="y", alpha=.22)
    ax.set_axisbelow(True)


def plot(data):
    plt.rcParams.update({"font.family":FONT.get_name(), "axes.unicode_minus":False, "font.size":10,
                         "text.color":INK, "axes.labelcolor":INK, "axes.spines.top":False,
                         "axes.spines.right":False, "figure.facecolor":"white"})
    from matplotlib.patches import Patch
    legend = [Patch(color=BASE,label="Control"),Patch(color=VIA,label="VIA")]
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4), layout="constrained")
    tests = [(net, 0, "default") for net in NETWORKS]
    labels = [data.names[net] for net in NETWORKS]
    grouped(axes[0], data, tests, labels, METRICS[:2])
    grouped(axes[1], data, tests, labels, METRICS[2:])
    axes[0].set_title("眼前视野完整 · 浅色低模 / 深色高模")
    axes[1].set_title("整个展厅完全就绪")
    axes[1].legend(handles=legend, loc="upper right", frameon=False)
    save_figure(fig, 0)

    fig, ax = plt.subplots(figsize=(9.5, 3.55), layout="constrained")
    tests = [("10mbps", 0, view) for view in VIEWS]
    labels = []
    for test in tests:
        h = data.hall(test)
        low = h["inViewLoBytes"]/h["totalLoBytes"]
        high = h["inViewHiBytes"]/h["totalHiBytes"]
        labels.append(f"{VIEWS[test[2]]} · {h['inViewCount']}/7 件\n视野内低模 {low:.1%} / 高模 {high:.1%}")
    grouped(ax, data, tests, labels, (METRICS[1],))
    ax.set_title("星轨厅 · 10 Mbps · 视野内高模完整")
    ax.legend(handles=legend, loc="upper center", ncol=2, frameon=False)
    save_figure(fig, 1)

    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(9.6, 3.1), layout="constrained")
    test = ("10mbps", 0, "default")
    xmax = max(data.load_stat(test, c, METRICS[1])[3] for c in CONDITIONS) / 1000 * 1.095
    for ax, level, title in zip(axes, ("lo","hi"), ("低模上屏提交","高模资源就绪提交")):
        for condition, color, label in zip(CONDITIONS, (BASE,VIA), ("Control","VIA")):
            runs = data.load[test, condition]
            events = [sorted(e[f"{level}Rendered_ms"]/1000 for e in run["hallMetrics"]["exhibits"].values()
                             if e["inView"]) for run in runs]
            n = len(events[0])
            timestamps = [0, *[median([e[j] for e in events]) for j in range(n)], xmax]
            ax.step(timestamps, [0, *[i/n for i in range(1,n+1)], 1], where="post",
                    linewidth=2, color=color, label=label,
                    linestyle="--" if condition=="control" else "-", zorder=4 if condition=="control" else 3)
        ax.set(xlim=(0,xmax), ylim=(0,1.11), yticks=[0,.25,.50,.75,1], title=title,
               xlabel="页面导航起算（秒）")
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        ax.grid(alpha=.22)
    axes[0].set_ylabel("初始视野内展品完成率")
    axes[1].legend(loc="upper left", frameon=False)
    save_figure(fig, 2)

    net = data.timeline_net()
    canvas = Image.new("RGB",(1440,1400),"#f4f5f1")
    draw = ImageDraw.Draw(canvas)
    heading = ImageFont.truetype(FONT_PATH,31)
    detail = ImageFont.truetype(FONT_PATH,23)
    draw.text((26,13),f"星轨厅 · {data.names[net]} · 默认入口",font=heading,fill=INK)
    for col, condition in enumerate(CONDITIONS):
        x = 26 + col*706
        draw.text((x,57),("Control","VIA")[col],font=heading,fill=(BASE,VIA)[col])
        for i, c in enumerate(data.timeline[net,condition]):
            y = 105 + i*425
            title = (f"目标 {seconds(c['target_ms'],2)} 秒  /  "
                     f"低模 {c['inViewLo']}/4  ·  高模 {c['inViewHi']}/4")
            if condition=="control" and i==0 and c["inViewLo"]==0:
                title += "  ·  等待首帧"
            draw.text((x,y),title,font=detail,fill=INK)
            with Image.open(DATA / c["filename"]) as shot:
                assert shot.size == (960, 540)
                canvas.paste(shot.resize((682,384), Image.Resampling.LANCZOS),(x,y+29))
    canvas.save(DATA/FIGURES[3],quality=94,subsampling=0)


def table(headings, rows):
    return "\n".join("| " + " | ".join(map(str, row)) + " |"
                     for row in (headings, ["---"]*len(headings), *rows))


def comparison_table(data, items):
    entries = []
    for name,test in items:
        row = [name]
        for metric in METRICS:
            for condition in CONDITIONS:
                row.append(seconds(data.load_stat(test,condition,metric)[1]))
        row.append(f"{data.gain(test,METRICS[1]):+.1f}%")
        entries.append(row)
    return table(["条件", "低模 C", "低模 V", "高模 C", "高模 V", "整厅 C", "整厅 V", "高模缩短"], entries)


def figure(index, caption):
    return f"![{caption}](../results/via/{FIGURES[index]})\n\n*图 {index+1}　{caption}*"


def delta_sentence(data, test, metric):
    a,b = [data.load_stat(test,c,metric)[1] for c in CONDITIONS]
    d = gain(a,b)
    verb = "缩短" if d>0 else "延长" if d<0 else "变化"
    return f"由 {seconds(a)} 秒变为 {seconds(b)} 秒，{verb} {abs(d):.1f}%"


def write_reports(data):
    network = [(data.names[net], (net,0,"default")) for net in NETWORKS]
    across_halls = [(name, ("10mbps",hall,"default")) for hall,name in enumerate(HALLS)]
    by_view = [(VIEWS[view], ("10mbps",0,view)) for view in VIEWS]
    core = ("10mbps",0,"default")
    weak = ("fast3g",0,"default")
    local = ("local",0,"default")
    narrow, wide = ("10mbps",0,"narrow"), ("10mbps",0,"wide")
    timestamp = datetime.fromisoformat(data.env["date"].replace("Z","+00:00")).astimezone(timezone(timedelta(hours=8)))
    date = f"{timestamp.year} 年 {timestamp.month} 月 {timestamp.day} 日"

    sizes, ranks, views = [], [], []
    for name,test in across_halls:
        h = data.hall(test)
        inside_lo, all_lo = h["inViewLoBytes"], h["totalLoBytes"]
        inside_hi, all_hi = h["inViewHiBytes"], h["totalHiBytes"]
        sizes.append([name, f"{h['inViewCount']} / {h['totalCount']-h['inViewCount']}",
                      f"{inside_lo/1024:.1f} / {(all_lo-inside_lo)/1024:.1f}（{inside_lo/all_lo:.1%}）",
                      f"{inside_hi/1024:.1f} / {(all_hi-inside_hi)/1024:.1f}（{inside_hi/all_hi:.1%}）"])
    for e in data.hall(core)["ranking"]:
        ranks.append([e["rank"],e["id"],"是" if e["inView"] else "否",f"{e['angleDeg']:.2f}°",
                      f"{e['loBytes']/1024:.1f}",f"{e['hiBytes']/1024:.1f}"])
    for label,test in by_view:
        h = data.hall(test)
        cam = h["camera"]
        views.append([label+" / "+test[2], ", ".join(f"{p:g}" for p in cam["position"]),
                      f"{cam['yaw']:g} / {cam['pitch']:g}",f"{cam['fov']:g}°",f"{h['inViewCount']} / 7"])
    networks = []
    for net in NETWORKS:
        n = data.env["networks"][net]
        rates = [f"{n[key]*8/1e6:g} Mbps" if n[key]>=0 else "不限速" for key in ("down","up")]
        networks.append([n["label"],*rates,f"{n['latency']} ms"])

    runtime_rows = []
    for key,label,digits,scale in (
        ("fps","平均 FPS",2,1),("low1","1% low（FPS）",2,1),("low01","0.1% low（FPS）",2,1),
        ("cpu_ms","CPU 更新及提交（ms/帧）",3,1),("gpu_ms","GPU 查询（ms/帧）",3,1),
        ("draws","绘制调用 / 帧",2,1),("triangles","三角形 / 帧",0,1),("heap_end","末帧 JS 堆（MiB）",2,2**20)
    ):
        row = [label]
        for condition in CONDITIONS:
            count, mid, low, high = data.runtime_stat(condition,key)
            row.append("—" if count==0 else
                       f"{present(mid/scale,digits)}（{present(low/scale,digits)}–{present(high/scale,digits)}）")
        runtime_rows.append(row)

    quality = []
    for i,name in enumerate(HALLS):
        q = data.quality[i]
        quality.append([name,f"{q['mae']:.6f}","∞" if q["psnrDb"]=="Infinity" else f"{q['psnrDb']:.2f}",
                        f"{q['differentPixels']:,}"])
    identical = all(q["differentPixels"]==0 for q in data.quality.values())
    quality_text = ("三个机位逐像素一致，支持终态画质无损。" if identical else
                    "表中保留逐像素差值，画质等同性以这些截图的误差为限。")
    runtime_text = (
        f"平均 FPS 的三轮中位数为 {runtime_rows[0][1].split('（')[0]} / "
        f"{runtime_rows[0][2].split('（')[0]}，CPU 为 {runtime_rows[3][1].split('（')[0]} / "
        f"{runtime_rows[3][2].split('（')[0]} ms/帧，GPU 为 {runtime_rows[4][1].split('（')[0]} / "
        f"{runtime_rows[4][2].split('（')[0]} ms/帧。"
    )
    # Compare observed distributions descriptively, without claiming statistical equivalence.
    fps_control, fps_via = [data.runtime_stat(c,"fps") for c in CONDITIONS]
    tail_control, tail_via = [data.runtime_stat(c,"low01") for c in CONDITIONS]
    fps_overlap = round(max(fps_control[2],fps_via[2]),2) <= round(min(fps_control[3],fps_via[3]),2)
    stable_metrics = ("fps","low1","low01","draws","triangles")
    stable = all(round(data.runtime_stat("control",key)[1],2)==round(data.runtime_stat("via",key)[1],2)
                 for key in stable_metrics if data.runtime_stat("control",key)[1] is not None and
                 data.runtime_stat("via",key)[1] is not None)
    if stable:
        fps_text = "固定路线的平均 FPS、低帧和绘制工作量在报告精度下持平。"
    elif fps_overlap:
        fps_text = "平均 FPS 的三轮范围重叠。"
    else:
        fps_text = "平均 FPS 的三轮范围分离，表中保留方向和幅度。"

    tail_text = ""
    if tail_control[0] and tail_via[0]:
        tail_text = f"0.1% low 中位数为 {tail_control[1]:.2f} / {tail_via[1]:.2f} FPS。"
    runtime_conclusion = f"{fps_text}{tail_text}三轮样本用于描述运行时波动，无法建立各项指标的等效性。"

    net = data.timeline_net()
    ctrl_shots, via_shots = [data.timeline[net,c] for c in CONDITIONS]
    snap_rows = [[f"t{i}",seconds(a["target_ms"]),
                  f"{seconds(a['capture_start_ms'])}–{seconds(a['capture_end_ms'])}",
                  f"{seconds(b['capture_start_ms'])}–{seconds(b['capture_end_ms'])}"]
                 for i,(a,b) in enumerate(zip(ctrl_shots,via_shots),1)]
    snapshots = (f"第一行低模进度为 {ctrl_shots[0]['inViewLo']}/4 对 {via_shots[0]['inViewLo']}/4。"
                 f"第二行高模进度为 {ctrl_shots[1]['inViewHi']}/4 对 {via_shots[1]['inViewHi']}/4。"
                 f"第三行高模进度为 {ctrl_shots[2]['inViewHi']}/4 对 {via_shots[2]['inViewHi']}/4。")
    hardware = data.env["hardware"]
    gpu = data.load[core,"via"][0]["environment"]["gpu"]
    n_load = sum(len(r) for r in data.load.values())
    n_capture = sum(len(r) for r in data.timeline.values())
    pages = [
f"""# 《夜航藏室》WebXR VIA 视野感知加载优化报告

第 25 组 · macOS 桌面浏览器实验 · {date}

## 执行摘要

本实验比较原有展厅批量加载与 VIA 逐件流式加载。在相同九项优化下，只切换第十项开关 `via`，观察入口画面和整厅何时就绪。

- 星轨厅默认入口、10 Mbps 下，视野内低模完整时间{delta_sentence(data,core,METRICS[0])}。视野内高模完整时间{delta_sentence(data,core,METRICS[1])}。
- Fast 3G 下，视野内高模完整时间{delta_sentence(data,weak,METRICS[1])}。10 Mbps 下，整厅完全就绪时间{delta_sentence(data,core,METRICS[2])}。
- 10 Mbps 下，窄视角视野内高模完整时间{delta_sentence(data,narrow,METRICS[1])}。广角下{delta_sentence(data,wide,METRICS[1])}。
- 24 秒固定路线中，{runtime_text}{quality_text}

## 一、优化背景与加载瓶颈

第 25 组课程作业要求测量按需加载、预取和 Worker 解码等处理对 WebXR 的影响。VIA 论文指出，几何与纹理的请求顺序会增加初始视窗等待，因而优先请求视野内物体及其依赖。本项目将这一方法用于已有独立几何文件的三间展厅。[Slocum、Huang、Chen，Web3D 2021](https://doi.org/10.1145/3485444.3487641)

星轨厅、青花厅和潮汐厅各有七件展品。原 `GalleryStore` 低模阶段须等七件低模、展厅贴图、壁画和石材纹理，才挂载整厅。随后按清单请求七件高模，再一次性替换。视野外的资源由此占用眼前展品的等候时间。下表按默认入口视锥分类，字节来自本机 QMS1 文件。

{table(["展厅","视野内 / 外（件）","低模内 / 外（KiB，入镜占比）","高模内 / 外（KiB，入镜占比）"],sizes)}
""",
f"""## 二、VIA 优化方案与工程实现

**加载流程。** 读取 QMS1 的 min 与 span，求低高模局部边界并集 → 将八个顶点按缩放、绕 Y 轴旋转和平移转换到世界坐标 → 视锥与包围盒相交，组内依照视线夹角和距离排序 → 受控并发请求 → 几何与展品贴图就绪后逐件挂载 → 主帧渲染提交后为该厅记账。

队列并发上限为 3，每层完成后进入下一层。五级顺序为 **0 共享展品纹理 → 1 入镜低模 → 2 入镜高模 → 3 出镜低模、壁画及石材 → 4 出镜高模**。建筑和壁画先用基础色渲染，再更新贴图。

**星轨厅默认入口的实测排序。**

{table(["排序","展品","入镜","偏离视线","低模（KiB）","高模（KiB）"],ranks)}

**接入模板。** `rankExhibits` 使用 `camera.projectionMatrix × camera.matrixWorldInverse` 构造 Three.js 视锥，用 `intersectsBox` 判定入镜，并按 `(inView 降序, angleDeg 升序, dist 升序)` 排序。每件展品分别提交低模和高模任务，馆内贴图与下载层共用已有 API。

```js
import {{ rankExhibits, PriorityQueue }} from "./via.js";

export async function streamHall(room, camera, roomBounds, exhibits, lowModels,
    {{ assignSharedTexture, fetchGeometry, installHighLOD, updateMural, updateStone }}) {{
  const {{ ordered }} = rankExhibits(room, camera, roomBounds);
  const queue = new PriorityQueue(3);
  queue.add(0, assignSharedTexture);
  for (const {{ variant, inView }} of ordered) {{
    queue.add(inView ? 1 : 3, async () => {{
      const mesh = exhibits[variant].lo;
      mesh.geometry = lowModels[variant] = await fetchGeometry(variant, "lo");
      mesh.visible = true;
    }});
    queue.add(inView ? 2 : 4, async () => {{
      installHighLOD(variant, await fetchGeometry(variant, "hi"));
    }});
  }}
  queue.add(3, updateMural);
  queue.add(3, updateStone);
  await queue.run();
}}
```

可复用实现见 [排序与优先级队列](../web/src/via.js) 和 [逐件挂载](../web/src/gallery.js)。观察台等调用方继续等待完整的 `complete` Promise，低模数组按 variant 填充。
""",
f"""## 三、实验设计与测量口径

**机器和浏览器。** macOS {hardware.get('kern.osproductversion',data.env['osRelease'])} · {hardware.get('hw.model',data.env['arch'])} · {hardware.get('machdep.cpu.brand_string',data.env['arch'])}。Chrome {data.env['chrome']}，Playwright Core {data.env['playwright']}，Node.js {data.env['node']}。实测 WebGL2 渲染器为 `{gpu}`。浏览器视口 1440 × 960，画布 960 × 540，像素倍率 1。CDP 节流应用于本机 HTTP 环回服务。

{table(["网络","下行","上行","CDP 附加延迟"],networks)}

{table(["相机预设","相机世界坐标 x, y, z（米）","偏航 / 俯仰（弧度）","垂直 FOV","入镜"],views)}

需要复查其他机位时，可用 `?view=custom&camera=x,y,z,yaw,pitch,fov`，角度单位同上表。

**重复设计。** 四档网络测星轨厅，10 Mbps 下补测另外两厅与两种入口机位。每组每方案三次，按 C→V、V→C、C→V 交替。星轨厅 10 Mbps 默认入口在三张汇总表中共用，共 {n_load} 次独立冷启动。每次建新浏览器上下文，并以 CDP 禁用 HTTP 缓存。系统文件缓存和驱动缓存可跨上下文保留。另记录 {n_capture} 张同目标时刻截图、三厅终态截图和六轮 24 秒固定路线。

**三项加载指标。**

| 指标 | 帧提交判定 |
| --- | --- |
| `inview_lo_complete_ms` | 初始视锥内最后一件低模及其展品纹理已进入主场景提交帧 |
| `inview_hi_complete_ms` | 初始视锥内最后一件高模已安装并进入主场景提交帧，保留距离 LOD |
| `hall_complete_ms` | 七件高低模、共享展品纹理、壁画和石材都已就绪后的首个提交帧 |

在 `renderer.render()` 返回后记录 `performance.now()`，保留从切厅请求起算的值与页面导航起算的 `abs_*`。报告冷启动一律用 `abs_*`，截止事件为浏览器渲染提交，显示扫描时刻未纳入测量。初始入镜是包围盒相交，遮挡与逐像素可见性留给渲染器。

**帧时间与画质。** FPS 为平均帧间隔的倒数。1% 和 0.1% low 用最慢对应比例帧的平均间隔换算。CPU 指主线程更新和提交时间，GPU 采用异步计时查询。记录每帧绘制调用、三角形数和末帧 Chrome JS 堆。RGB 的 MAE 为 0–255 通道绝对误差均值，PSNR 以 255 为峰值计算，MSE 为零时记为 ∞。
""",
f"""## 四、实验结果与分析

### 4.1 多网速与三厅对照

表中时间为自导航起算的三轮中位数，单位为秒。C 为 Control，V 为 VIA。缩短率为 `(C − V) / C`，负值表示用时增加。

{comparison_table(data,network)}

{figure(0,"星轨厅默认入口的四档网络中位数。误差线为三轮最小值至最大值。左图浅色对应低模，深色对应高模。")}

10 Mbps 下，首厅整厅就绪时间{delta_sentence(data,core,METRICS[2])}。VIA 将视野外几何和环境贴图向后调度，眼前展品与整厅完工时间随之分离。两组都加载同一份包围盒。展厅目录随场景挂载，VIA 因而也会较早请求展品肖像。

**10 Mbps 下三个独立冷启动展厅。**

{comparison_table(data,across_halls)}

三厅共享默认相机、同一浏览器与相同节流参数。各厅高模文件大小与入镜资源占比不同，缩短率按各厅各自的 Control 计算。
""",
f"""### 4.2 渐进加载与同时间戳画面

{figure(2,"星轨厅默认入口，10 Mbps。按各轮第 k 件入镜展品提交时间的中位数绘制阶梯。")}

低模和高模分别计算完成率，分母均为初始入镜的四件展品。Control 在每一层共用批量屏障，VIA 随逐件提交形成阶梯。若多个提交落在同一帧，阶梯会合并。

{figure(3,f"星轨厅默认入口，{data.names[net]}。从两档截图实验中选取终态齐全且中间进度差异较大的一组。")}

{snapshots}截图请求与返回时刻见 [原始数据汇总](../results/via/summary.csv)。
""",
f"""### 4.3 起始视角敏感性

{comparison_table(data,by_view)}

{figure(1,"星轨厅 10 Mbps 的三种入口机位。标注为入镜件数和低、高模字节占比，误差线为三轮范围。")}

窄视角将清单后段的 A-07 单独放入视锥。高模完整时间{delta_sentence(data,narrow,METRICS[1])}。广角有七件入镜，高模完整时间{delta_sentence(data,wide,METRICS[1])}。此时所有高模都进入视野内层，收益只可能来自任务启动方式、装载屏障和环境贴图的调度差异。

**截图采样窗口（秒）。** 浏览器通过 Canvas 的可见区域采集，HUD 已隐藏。左右使用同一个页面导航目标时刻。下列区间记录 Chromium 截图调用前后取样时间，图中的完成件数按区间起点已确认的提交计算。

{table(["时点","目标时间","Control 采集区间","VIA 采集区间"],snap_rows)}

### 本机环回条件

Local 下高模完整时间{delta_sentence(data,local,METRICS[1])}，整厅就绪时间{delta_sentence(data,local,METRICS[2])}。传输成本降低时，GPU 上传、纹理转码、分层队列的等待及本机调度波动在总时间中所占比例更高。三次观测只描述本机条件。
""",
f"""### 4.4 固定路线与终态画质

下面为各三次 24 秒路线的中位数，括号内为最小值至最大值。两组均穿过三厅并按原路线触发拿取和放回。

{table(["指标","Control","VIA"],runtime_rows)}

{runtime_conclusion} 调度器的排序发生在请求展厅时，加载遥测在该厅完成后结束。稳定帧继续使用原渲染路径，帧间差异仍包含切厅、交互、GPU 查询和本机调度。

**三厅默认机位的 960 × 540 终态 PNG。** {quality_text}

{table(["展厅","RGB MAE","PSNR（dB）","不同像素"],quality)}

## 五、适用条件、局限性与权衡

- **初始视角。** 广角覆盖全部展品，排序只改变组内先后次序和共享贴图调度。起始取景和入镜字节占比必须与时间收益一起报告。
- **LOD 与共享贴图。** 同一厅的展品共用一张 KTX2 纹理，展品须等其着色依赖。固定机位的高模指标表示高模已装入可提交场景，距离约 8 米外的展品仍可能按原 LOD 规则提交低模。后续可根据距离决定远处高模的请求时机。
- **运行环境。** 本实验采用本机 HTTP/1.1 与浏览器节流。公网抖动、HTTP/2 多路复用、头显双目及用户转头尚需独立测量。未来可将转头重排与取消请求放在同一实验设计中。

## 六、WebXR VIA 开发最佳实践

- [ ] 从同一几何源和运行时变换生成包围盒，按展品记录文件字节。
- [ ] 在首帧前更新相机世界矩阵，复核视锥覆盖率和宽高比。
- [ ] 给共享纹理、视野内外低高模分层，限制同一层并发。
- [ ] 几何与纹理齐备后再显示展品，保留可等待的整厅完成接口。
- [ ] 用提交帧记录低模、高模和整厅时间，同时保留导航与切厅口径。
- [ ] 用冷上下文、交替顺序和实际截图重复评测，记录渲染器与纹理回退。
- [ ] 对照终态 RGB、固定路线和断网包，复查可交互性与画质。

复现可使用[冷启动与运行时采样](../scripts/bench_via.cjs) · [图表和报告生成](../scripts/report_via.py) · [CSV 与原始文件索引](../results/via/summary.csv)
"""
    ]
    supplement = f"""## 加载优化补充 · VIA 视野感知加载

在原九项优化之上增加 `via` 开关。进厅时用相机视锥区分展品先后，依照与视线中心的夹角排序。共享展品纹理就绪后，当前视野的低模和高模逐件挂载，再补齐视野外资源。对照组继续按厅等待低模和高模两道批量屏障。展厅、材质、交互和观察台沿用同一份资源。

**10 Mbps 对照。** 使用本机环回静态服务，在 Chrome 中模拟 10 Mbps / 60 ms，独立上下文禁用 HTTP 缓存。每方案各三次，表中为导航开始到渲染提交的中位数，单位为秒。C 为 Control，V 为 VIA。

{comparison_table(data,across_halls)}

**网络与机位。** 星轨厅默认入口在 Fast 3G 下的高模完整时间{delta_sentence(data,weak,METRICS[1])}，Local 下{delta_sentence(data,local,METRICS[1])}。10 Mbps 下，仅 A-07 入镜的窄视角{delta_sentence(data,narrow,METRICS[1])}，七件均入镜的广角{delta_sentence(data,wide,METRICS[1])}。整厅完成时间与眼前完整时间应分别阅读。

**24 秒固定路线。** {runtime_text}{runtime_conclusion}{quality_text}

详见[四档网络对照](../results/via/{FIGURES[0]})、[入镜覆盖率](../results/via/{FIGURES[1]})、[同时间戳画面](../results/via/{FIGURES[3]})及[原始结果索引](../results/via/summary.csv)。
"""
    stem = "VIA视野感知加载优化报告"
    (DOCS/f"{stem}.md").write_text("\n---\n\n".join(pages),encoding="utf-8")
    (DOCS/"小组总报告增补-VIA优化章节.md").write_text(supplement,encoding="utf-8")
    style = """
@page{size:A4;margin:15mm 17mm}
*{box-sizing:border-box}
body{font:10.5pt/1.58 'PingFang SC','Hiragino Sans GB','Noto Sans CJK SC',sans-serif;color:#2c3028;margin:0}
article{break-after:page}article:last-child{break-after:auto}
h1,h2,h3{line-height:1.32;color:#33483e;break-after:avoid}
h1{font:600 22pt/1.33 'Songti SC',serif;margin:10px 0 12px;text-wrap:balance}
h2{font-size:17pt;border-bottom:1px solid #a18563;margin:13px 0 10px;padding-bottom:5px}
h3{font-size:13.5pt;margin:12px 0 6px}
p,li{margin:5px 0}ul{padding-left:22px;margin:5px 0 9px}
table{width:100%;border-collapse:collapse;font-size:9.2pt;margin:8px 0 11px;break-inside:avoid}
th,td{padding:4px 5px;border-bottom:1px solid #ded8cb;text-align:right}
th:first-child,td:first-child{text-align:left}th{background:#ece9df;font-weight:600}
img{width:100%;height:auto;display:block;object-fit:contain;margin:8px auto 0}
img[src$="fig4-timeline-screenshots.jpg"]{max-height:132mm}
p:has(img){break-inside:avoid;break-after:avoid}
em{font-style:normal;color:#536559;font-size:9pt}
a{color:#2c6858;text-decoration:none}code{font:8.5pt Menlo,monospace;overflow-wrap:anywhere}
pre{background:#f1f4ee;border:1px solid #dce6de;padding:7px 10px;font-size:8.5pt;line-height:1.22;break-inside:avoid;margin:6px 0}
pre code{font-size:inherit}
small{display:block;color:#796b55;font-size:8.2pt;letter-spacing:.08em;border-bottom:1px solid #e3dccd;padding-bottom:5px;margin-bottom:8px}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
@media print{article:last-child{font-size:10pt;line-height:1.43}article:last-child th,article:last-child td{padding-block:3px}article:last-child li{margin:3px 0}}
@media screen{body{max-width:900px;margin:26px auto;padding:0 24px}article{margin-bottom:40px}}
"""
    articles = "".join(f'<article><small>夜航藏室　 /　 第 25 组　 /　 {i:02d}</small>'
                       f'{html_fragment(page)}</article>' for i,page in enumerate(pages,1))
    html = (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{stem}</title>'
            f'<style>{style}</style></head><body>{articles}</body></html>')
    (DOCS/f"{stem}.html").write_text(html,encoding="utf-8")


if __name__ == "__main__":
    FONT_PATH = select_font()
    FONT = font_manager.FontProperties(fname=FONT_PATH)
    font_manager.fontManager.addfont(FONT_PATH)
    data = Measurements()
    plot(data)
    write_reports(data)
    with (DATA/"summary.csv").open("w",newline="",encoding="utf-8-sig") as output:
        writer = csv.writer(output)
        writer.writerow(CSV_FIELDS)
        writer.writerows(data.rows)
    print(f"已生成 {len(data.rows)} 行汇总、{len(FIGURES)} 张图及 Markdown / HTML 报告")
