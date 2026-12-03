"""Build the 5-slide Interaction Optimization & Evaluation presentation directly on top of
the group's BIT template (`25组论文.pptx`), written in plain, intuitive VR language
(explaining principles clearly without jargon soup), with strict front-to-back thread unity
and embedded ~3 min 10 sec timed speaker notes.
"""
import sys
from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt
from pptx.oxml.ns import qn
from pptx.oxml import parse_xml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(r"C:\Users\Ginny\Documents\xwechat_files\wxid_ba76pyz9h69o22_e3fb\msg\file\2026-11\25组论文.pptx")
OUT_PPTX = ROOT / "docs" / "交互优化-汇报PPT.pptx"
OUT_SCRIPT = ROOT / "docs" / "交互优化-汇报讲稿.md"

C_GREEN = RGBColor(0x00, 0x6B, 0x3C)
C_INK = RGBColor(0x18, 0x2B, 0x25)
C_MUTED = RGBColor(0x4C, 0x62, 0x59)
C_MINT = RGBColor(0xEA, 0xF4, 0xEE)
C_GRAY = RGBColor(0xF2, 0xF5, 0xF3)
C_STRIPE_GRAY = RGBColor(0x87, 0x9C, 0x91)
C_DIVIDER = RGBColor(0xC9, 0xD8, 0xD0)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "微软雅黑"


def clear_slides(prs: Presentation):
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        rId = sldId.get(qn('r:id'))
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)


def strip_placeholders(slide):
    for sh in list(slide.shapes):
        if sh.is_placeholder:
            el = sh._element
            el.getparent().remove(el)


def set_run_font(run, size_pt: float, bold: bool, color: RGBColor, typeface: str = FONT):
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ('a:latin', 'a:ea', 'a:cs'):
        old = rPr.find(qn(tag))
        if old is not None:
            rPr.remove(old)
        el = parse_xml(f'<{tag} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{typeface}"/>')
        rPr.append(el)


def strip_shape_effects(sh):
    sp = sh._element
    style = sp.find(qn('p:style'))
    if style is not None:
        sp.remove(style)
    spPr = sp.find(qn('p:spPr'))
    if spPr is not None:
        eff = spPr.find(qn('a:effectLst'))
        if eff is None:
            spPr.append(parse_xml('<a:effectLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>'))


def add_rect(slide, x, y, w, h, fill=None, line=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    strip_shape_effects(sh)
    if fill is not None:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    else:
        sh.fill.background()
    if line is not None:
        sh.line.color.rgb = line
        sh.line.width = Pt(0.75)
    else:
        sh.line.fill.background()
    return sh


def add_text(slide, x, y, w, h, text, size=14, bold=False, color=C_INK, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP, line_spacing=1.26):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    strip_shape_effects(tb)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.03)
    tf.margin_right = Inches(0.03)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    lines = text if isinstance(text, list) else [text]
    for i, item in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        if isinstance(item, tuple):
            runs = item if isinstance(item[0], tuple) else [item]
            for rt, rsz, rb, rc in runs:
                r = p.add_run()
                r.text = rt
                set_run_font(r, rsz, rb, rc)
        else:
            r = p.add_run()
            r.text = item
            set_run_font(r, size, bold, color)
    return tb


def add_header_footer(slide, title: str, subtitle: str, footer: str = "交互优化与评测汇报"):
    add_text(slide, 1.89, 0.35, 9.80, 0.57, title, size=26, bold=True, color=C_GREEN)
    add_text(slide, 0.94, 1.24, 11.45, 0.44, subtitle, size=17.5, bold=False, color=C_MUTED)
    add_text(slide, 9.75, 6.87, 2.25, 0.30, footer, size=9, bold=False, color=C_WHITE, align=PP_ALIGN.RIGHT)


def set_notes(slide, notes_text: str):
    ns = slide.notes_slide
    ns.notes_text_frame.text = notes_text


def style_cell_borders(cell, border_color="DCE6E0"):
    tcPr = cell._tc.get_or_add_tcPr()
    for side in ('lnL', 'lnR', 'lnT', 'lnB'):
        old = tcPr.find(qn(f'a:{side}'))
        if old is not None:
            tcPr.remove(old)
        if side == 'lnB':
            ln = parse_xml(
                f'<a:{side} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="6350" cap="flat" cmpd="sng" algn="ctr">'
                f'<a:solidFill><a:srgbClr val="{border_color}"/></a:solidFill></a:{side}>'
            )
        else:
            ln = parse_xml(
                f'<a:{side} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="0"><a:noFill/></a:{side}>'
            )
        tcPr.append(ln)


def style_table(table, col_widths, headers, rows, font_size=11.8, highlight_rows=None):
    highlight_rows = highlight_rows or set()
    tblPr = table._tbl.tblPr
    for attr in ('bandRow', 'firstRow', 'bandCol', 'lastRow', 'firstCol', 'lastCol'):
        tblPr.set(attr, '0')
    for ci, w in enumerate(col_widths):
        table.columns[ci].width = Inches(w)
    for ci, h in enumerate(headers):
        cell = table.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = C_GREEN
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Inches(0.08)
        cell.margin_right = Inches(0.08)
        cell.margin_top = Inches(0.05)
        cell.margin_bottom = Inches(0.05)
        style_cell_borders(cell, "006B3C")
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER if ci > 0 else PP_ALIGN.LEFT
        r = p.add_run()
        r.text = h
        set_run_font(r, font_size, True, C_WHITE)
    for ri, row in enumerate(rows, 1):
        bg = C_MINT if ri in highlight_rows else (C_WHITE if ri % 2 == 1 else C_GRAY)
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.05)
            cell.margin_bottom = Inches(0.05)
            style_cell_borders(cell, "DCE6E0")
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci > 0 else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            set_run_font(r, font_size - 0.2, (ri in highlight_rows) or (ci == 0), C_GREEN if (ri in highlight_rows and ci == 0) else C_INK)


def build_deck():
    prs = Presentation(str(TEMPLATE))
    clear_slides(prs)

    layout_cover = prs.slide_layouts[4]   # 封面样式2-首页3
    layout_inner = prs.slide_layouts[32]  # 内页样式1-常规

    scripts = []

    # =========================================================================
    # SLIDE 1: 封面 —— 大白话亮明两条主线
    # =========================================================================
    s1 = prs.slides.add_slide(layout_cover)
    strip_placeholders(s1)
    add_text(s1, 0.94, 3.86, 11.46, 0.85, "交互与评测优化", size=46, bold=True, color=C_GREEN, align=PP_ALIGN.CENTER)
    add_text(s1, 0.89, 4.74, 11.56, 0.54, "让《夜航藏室》网页 VR 更好用，并测清与原生 Unity 的差距", size=24, bold=True, color=C_INK, align=PP_ALIGN.CENTER)
    add_text(s1, 1.00, 5.32, 11.32, 0.34, "主线一：把 VR 交互改得更轻、更完整   |   主线二：公平测出操作到画面的真实延迟", size=15, bold=True, color=C_GREEN, align=PP_ALIGN.CENTER)
    add_text(s1, 1.35, 5.92, 10.62, 0.42, "第 25 组 · 虚拟博物馆《夜航藏室》课程汇报", size=17.5, bold=False, color=C_INK, align=PP_ALIGN.CENTER)
    add_text(s1, 1.35, 6.38, 10.62, 0.36, "3220261283 王宣皓  2026.12", size=13.5, bold=True, color=C_MUTED, align=PP_ALIGN.CENTER)
    n1 = (
        "【0:00–0:25｜开场亮明两条主线】\n"
        "各位老师、同学大家好，我是王宣皓，负责我们虚拟博物馆《夜航藏室》的「交互与评测优化」部分。\n"
        "简单说，我做的事情围绕两条主线展开：主线一是把网页 VR 的交互改得更轻、更好用；主线二是搭建一套公平的测试方法，真正测清楚网页版和原生 Unity 在操作响应上到底差多少、差在哪。"
    )
    set_notes(s1, n1)
    scripts.append(("第 1 页 · 封面：交互与评测优化", "0:00–0:25", n1))

    # =========================================================================
    # SLIDE 2: 改造前的问题 —— 左列交互问题，右列测试问题，全是大白话
    # =========================================================================
    s2 = prs.slides.add_slide(layout_inner)
    strip_placeholders(s2)
    add_header_footer(
        s2,
        "改造前的四个主要问题",
        "左侧是交互体验上的短板（主线一），右侧是性能测试上的短板（主线二）"
    )
    cards2 = [
        ("主线一 · 交互费算力", "每次操作都要扫描整个展厅",
         ["• 不管物体远近，每次指选都要检查展厅里所有物体",
          "• 放下展品瞬间弹回原位，没有位置提示，也不能拆装细节"]),
        ("主线二 · 测试绕开了操作", "旧测试没有真的做射线拾取",
         ["• 原先 24 秒测试直接用程序点按钮模拟拿放，没测拾取耗时",
          "• 普通显示器 60 帧封顶，很难看出低算力头显上的卡顿差距"]),
        ("主线一 · 进 VR 不完整", "戴上头显后很多界面看不见",
         ["• 网页里的文字展签和按钮在 VR 沉浸模式下会直接消失",
          "• 缺少防晕动症的快速转向，地面传送也看不到落脚位置"]),
        ("主线二 · 统计不够严谨", "不能只看几轮测试的平均帧率",
         ["• 相邻帧耗时互相影响，直接拿逐帧对比容易误判显著性",
          "• 没看最慢的 5% 帧（偶发卡顿），而这决定 VR 晕不晕"]),
    ]
    coords2 = [(0.94, 1.94), (6.76, 1.94), (0.94, 4.18), (6.76, 4.18)]
    for (cx, cy), (eyebrow, head, bullets) in zip(coords2, cards2):
        is_t1 = "主线一" in eyebrow
        add_rect(s2, cx, cy, 5.53, 1.98, fill=C_MINT if is_t1 else C_GRAY)
        add_rect(s2, cx, cy, 0.06, 1.98, fill=C_GREEN if is_t1 else C_STRIPE_GRAY)
        add_text(s2, cx + 0.24, cy + 0.16, 5.10, 0.30, eyebrow, size=13, bold=True, color=C_GREEN)
        add_text(s2, cx + 0.24, cy + 0.48, 5.10, 0.40, head, size=17.5, bold=True, color=C_INK)
        add_text(s2, cx + 0.24, cy + 0.96, 5.10, 0.90, bullets, size=13.2, bold=False, color=C_MUTED, line_spacing=1.34)
    n2 = (
        "【0:25–1:00｜改造前的四个问题】\n"
        "改造前我们先找出了四个最影响体验和结论的问题。左边两块对应交互：第一，原版每次指选都要扫描整个展厅里的物体，展品越多越耗算力，而且松手直接弹回原位，不能拆开看部件；第二，真正进入 VR 后，网页上原来的文字介绍和按钮全看不见了，也缺少防晕转向和地面落点提示。\n"
        "右边两块对应测试：第三，旧的 24 秒路线其实是用脚本直接点按钮模拟拿放，完全绕过了射线找物体的过程，而且普通屏幕 60 帧封顶看不出瓶颈；第四，之前只报平均帧率，没有处理连续帧之间的互相干扰，也没看决定 VR 晕不晕的偶发慢帧。"
    )
    set_notes(s2, n2)
    scripts.append(("第 2 页 · 改造前的四个主要问题", "0:25–1:00", n2))

    # =========================================================================
    # SLIDE 3: 主线一落地 —— 把交互原理讲透，不甩类名
    # =========================================================================
    s3 = prs.slides.add_slide(layout_inner)
    strip_placeholders(s3)
    add_header_footer(
        s3,
        "主线一：把交互从“全厅扫描”改为“只看手边”",
        "借鉴轻量化 VR 交互思路，把「找物体、抓在手里、放回展台」三件事拆开各自负责"
    )
    # Top strip: Before
    add_rect(s3, 0.94, 1.90, 11.35, 1.32, fill=C_GRAY)
    add_rect(s3, 0.94, 1.90, 0.06, 1.32, fill=C_STRIPE_GRAY)
    add_text(s3, 1.18, 2.14, 1.65, 0.38, "改造前", size=17, bold=True, color=C_INK)
    add_text(s3, 1.18, 2.56, 1.65, 0.30, "全厅扫描", size=13, bold=False, color=C_MUTED)
    add_rect(s3, 2.86, 2.14, 0.015, 0.84, fill=C_DIVIDER)
    for sx, shd, ssub in [
        (3.08, "每次找遍整个展厅", "不管远近全部做检测"),
        (6.20, "所有功能绑在一起", "拿放、语音、界面互相牵连"),
        (9.32, "松手直接弹回原位", "没有引导提示，不能拆装"),
    ]:
        add_text(s3, sx, 2.16, 2.60, 0.36, shd, size=15.5, bold=True, color=C_INK)
        add_text(s3, sx, 2.58, 2.60, 0.34, ssub, size=13, bold=False, color=C_MUTED)
    add_text(s3, 5.72, 2.30, 0.35, 0.36, "→", size=16, bold=True, color=C_STRIPE_GRAY, align=PP_ALIGN.CENTER)
    add_text(s3, 8.84, 2.30, 0.35, 0.36, "→", size=16, bold=True, color=C_STRIPE_GRAY, align=PP_ALIGN.CENTER)

    # Bottom strip: After
    add_rect(s3, 0.94, 3.42, 11.35, 1.44, fill=C_MINT)
    add_rect(s3, 0.94, 3.42, 0.06, 1.44, fill=C_GREEN)
    add_text(s3, 1.18, 3.68, 1.65, 0.38, "改造后", size=17, bold=True, color=C_GREEN)
    add_text(s3, 1.18, 4.12, 1.65, 0.30, "分工轻量化", size=13, bold=True, color=C_MUTED)
    add_rect(s3, 2.86, 3.68, 0.015, 0.90, fill=C_DIVIDER)
    for sx, shd, ssub in [
        (3.08, "① 只盯手边附近物体", "手靠近才放进候选名单\n省掉每帧对远处物体的无效检测"),
        (6.20, "② 按下按键才做动作", "握键近距抓取、扳机播讲解\n空手时射线负责远距指选与传送"),
        (9.32, "③ 金色虚影引导吸附", "拿起后原展台亮起金色轮廓\n松手 0.2 秒平滑归位，支持拆外环"),
    ]:
        add_text(s3, sx, 3.60, 2.75, 0.36, shd, size=15, bold=True, color=C_GREEN)
        add_text(s3, sx, 4.00, 2.75, 0.72, ssub, size=12.4, bold=False, color=C_INK, line_spacing=1.28)
    add_text(s3, 5.72, 3.90, 0.35, 0.36, "→", size=16, bold=True, color=C_GREEN, align=PP_ALIGN.CENTER)
    add_text(s3, 8.84, 3.90, 0.35, 0.36, "→", size=16, bold=True, color=C_GREEN, align=PP_ALIGN.CENTER)

    # Bottom plain-language details + verification
    add_rect(s3, 0.94, 5.08, 11.35, 1.16, fill=C_GRAY)
    add_text(
        s3, 1.16, 5.18, 10.90, 0.96,
        [
            (("补齐 VR 沉浸体验与无头显验证", 14.5, True, C_GREEN),),
            (("• 解决两个体验坑：拆下的天球仪外环单独算准确边界，不会误抓整件展品；金色虚影设为不挡射线，避免遮挡点击。", 12.6, False, C_INK),),
            (("• 软件模拟 VR 全部跑通：补齐 3D 空间展签、地面传送环与每次 30° 防晕转向，模拟头显 6 项功能全通过（传送零误差）。", 12.6, False, C_INK),),
        ],
        line_spacing=1.30
    )
    n3 = (
        "【1:00–1:55｜主线一：把交互改轻、补全沉浸体验】\n"
        "针对交互问题，我们的核心思路一句话就能说清：把原来的「全厅扫描」改成「只看手边」。\n"
        "具体拆成三步分工：第一步，手柄只盯着手边很小一圈范围，物体靠近才进入候选名单，不用每帧去查远处展品；第二步，按下按键才触发对应动作，握键直接抓在手里转着看，握着时按扳机播语音讲解，空手时射线用来远距离指选和地面传送；第三步，展品拿起后原展台亮起金色虚影，松手后 0.2 秒平滑吸回原位，同时支持把天球仪外圈拆下来细看再装回。\n"
        "落地时还顺手修掉了两个容易影响体验的坑：一个是拆下的外环单独算精确边界，防止误抓整件展品；另一个是把金色虚影设成不挡射线，避免挡住鼠标和手柄点选。最后我们补齐了 3D 空间展签和每次 30 度的防晕转向，并用软件模拟真实 VR 头显把抓取、传送、拆装 6 项操作全部跑通，传送位置零误差。"
    )
    set_notes(s3, n3)
    scripts.append(("第 3 页 · 主线一：把交互从“全厅扫描”改为“只看手边”", "1:00–1:55", n3))

    # =========================================================================
    # SLIDE 4: 主线二落地 —— 大白话讲清测试结果与快慢原因
    # =========================================================================
    s4 = prs.slides.add_slide(layout_inner)
    strip_placeholders(s4)
    add_header_footer(
        s4,
        "主线二：同条件实测网页 VR 与原生 Unity 谁更快",
        "统一 Quest 3 双目高清画面，同一机位各做 60 次真实抓取放下，测“按键到出帧”耗时"
    )
    t4_shape = s4.shapes.add_table(5, 6, Inches(0.94), Inches(1.90), Inches(11.35), Inches(2.20))
    style_table(
        t4_shape.table,
        [1.55, 1.95, 1.55, 2.25, 2.20, 1.85],
        ["算力条件", "版本（各测 60 次）", "射线找物体耗时", "处理到出帧（中位/P95）", "含排队总响应（中位）", "对比结论"],
        [
            ["高算力桌面", "网页版（优化后）", "2.90 ms", "6.35 / 20.47 ms", "10.55 ms", "对照基准"],
            ["高算力桌面", "原生 Unity（优化后）", "0.024 ms", "0.38 / 1.02 ms", "1.32 ms", "快 16.7 倍"],
            ["模拟移动头显", "网页版（基础→优化）", "2.00 → 3.10 ms", "9.15 → 6.25 ms", "140.6 → 129.9 ms", "响应快 31.7%"],
            ["模拟移动头显", "原生 Unity（优化后）", "0.025 ms", "0.62 / 10.72 ms", "3.08 ms", "快 10.1 倍"],
        ],
        font_size=11.6,
        highlight_rows={2, 4}
    )

    # Bottom 2 plain-language explanation cards (exact phrasing echoed in Slide 5!)
    add_rect(s4, 0.94, 4.34, 5.53, 1.84, fill=C_MINT)
    add_rect(s4, 0.94, 4.34, 0.06, 1.84, fill=C_GREEN)
    add_text(s4, 1.18, 4.48, 5.10, 0.30, "为什么原生 Unity 快这么多？", size=13.8, bold=True, color=C_GREEN)
    add_text(
        s4, 1.18, 4.86, 5.10, 1.20,
        ["• 找物体方式差了 120 倍：网页版拿精细模型逐个三角面算相交",
         "  （约 3 ms），原生 Unity 用简化碰撞盒快速查找（仅 0.024 ms）",
         "• 低算力下网页还要等浏览器排队，总响应差距拉大到 42 倍"],
        size=12.0, bold=False, color=C_INK, line_spacing=1.28
    )

    add_rect(s4, 6.76, 4.34, 5.53, 1.84, fill=C_GRAY)
    add_rect(s4, 6.76, 4.34, 0.06, 1.84, fill=C_STRIPE_GRAY)
    add_text(s4, 7.00, 4.48, 5.10, 0.30, "网页版自己的优化到底管不管用？", size=13.8, bold=True, color=C_GREEN)
    add_text(
        s4, 7.00, 4.86, 5.10, 1.20,
        ["• 真实拾取路线 100% 命中，单帧 CPU 降 67.9%（按 4 秒分块统计）",
         "• 模拟移动头显下，网页优化把操作响应压低 31.7%、慢帧降 25.2%",
         "• 复用临时对象减少内存清理卡顿，单独缩小 P95 慢帧差距 23.6 ms"],
        size=12.0, bold=False, color=C_INK, line_spacing=1.28
    )
    n4 = (
        "【1:55–2:45｜主线二：公平实测与差距原因】\n"
        "再看主线二的测试结果。为了让对比足够公平，我们把网页版和原生 Unity 设成完全一样的 Quest 3 双目高清画面，站在同一位置各做 60 次真实抓取放下，统一从按下按键开始计时，直到新画面提交完成。\n"
        "看表格可以清楚发现两点：第一，不管是高算力桌面还是模拟移动头显，原生 Unity 都明显更快——桌面快 16.7 倍，模拟移动头显下快 10.1 倍、算上排队甚至快 42 倍。拆开看，最核心的原因是「射线找物体」差了 120 倍：网页版是直接拿精细模型的每个三角面去算相交，要花 3 毫秒；原生 Unity 走简化碰撞盒快速查找，只要 0.024 毫秒。\n"
        "第二，网页版自身的优化同样有效：真实拾取测试 CPU 降了 67.9%，按 4 秒分块排除连续帧干扰后依然高度显著；在模拟移动头显下，响应时间压低了 31.7%，其中「反复复用临时对象、减少浏览器内存清理卡顿」这一项，单独把最慢 5% 帧的差距缩小了 23.6 毫秒。"
    )
    set_notes(s4, n4)
    scripts.append(("第 4 页 · 主线二：同条件实测网页 VR 与原生 Unity 谁更快", "1:55–2:45", n4))

    # =========================================================================
    # SLIDE 5: 总结 —— 100% 复用前面大白话，首尾严密呼应
    # =========================================================================
    s5 = prs.slides.add_slide(layout_inner)
    strip_placeholders(s5)
    add_header_footer(
        s5,
        "总结：两条主线的收获与实用建议",
        "把交互做轻做全，也用公平测试找准了网页 VR 与原生应用的差距根源"
    )
    # Left card: Thread 1 & Thread 2 outcomes
    add_rect(s5, 0.94, 2.04, 5.53, 2.38, fill=C_MINT)
    add_text(s5, 1.18, 2.24, 5.05, 0.30, "两条主线的实际成果", size=13.5, bold=True, color=C_GREEN)
    add_text(s5, 1.18, 2.62, 5.05, 0.42, "交互更完整 + 差距测得清", size=18, bold=True, color=C_INK)
    add_text(
        s5, 1.18, 3.16, 5.05, 1.12,
        ["• 主线一：改“只看手边”，补拆装与 3D 展签，模拟 VR 全通",
         "• 主线二：真实拾取 + 4 秒分块检验，CPU 降 67.9%",
         "• 跨端对照：60 次同条件实测，找准 120 倍查找差距"],
        size=12.4, bold=False, color=C_MUTED, line_spacing=1.40
    )

    # Right card: 3 plain-language engineering tips strictly from P3 & P4
    add_rect(s5, 6.76, 2.04, 5.53, 2.38, fill=C_MINT)
    add_text(s5, 7.00, 2.24, 5.05, 0.30, "给网页 VR 开发的三个实用建议", size=13.5, bold=True, color=C_GREEN)
    add_text(s5, 7.00, 2.62, 5.05, 0.42, "只看手边 · 简碰撞盒 · 少建对象", size=18, bold=True, color=C_INK)
    add_text(
        s5, 7.00, 3.16, 5.05, 1.12,
        ["• 近处只看手边：只查手边候选，不再每帧扫整厅",
         "• 远处用简碰撞盒：别拿精细模型逐面算相交",
         "• 复用对象防卡顿：减少内存清理停顿，省 23.6 ms"],
        size=12.4, bold=False, color=C_MUTED, line_spacing=1.40
    )

    # Bottom summary box
    add_rect(s5, 0.94, 4.70, 11.35, 1.24, fill=C_GRAY)
    add_text(
        s5, 1.18, 4.86, 10.90, 0.44,
        [(("一句话总结  ", 16.5, True, C_GREEN),
          ("网页 VR 想接近原生的跟手流畅度，关键做好三件事：只看手边、用简化碰撞盒、复用对象少卡顿。", 15.2, True, C_INK))]
    )
    add_text(
        s5, 1.18, 5.36, 10.90, 0.42,
        "全部改造代码、软件模拟 VR 脚本与 60 次对比原始数据均已上传团队仓库，支持一键复现。",
        size=13.8, bold=False, color=C_MUTED
    )
    n5 = (
        "【2:45–3:10｜总结与三个实用建议】\n"
        "最后用一页收个尾。主线一我们把网页 VR 的交互从全厅扫描改成了只看手边，补齐了拆装、3D 展签和防晕转向，并在软件模拟 VR 里 6 项全通；主线二我们用真实拾取和 60 次同条件对比，看清了网页和原生的真实差距。\n"
        "总结成给网页 VR 开发者的三句大白话建议就是：近处抓取只看手边，远处点选用简化碰撞盒，循环里复用对象减少内存清理卡顿。我的汇报就到这里，谢谢大家！"
    )
    set_notes(s5, n5)
    scripts.append(("第 5 页 · 总结：两条主线的收获与实用建议", "2:45–3:10", n5))

    out_pptx = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT_PPTX
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))
    print(f"Saved PPTX -> {out_pptx} ({len(prs.slides)} slides)")

    md_lines = [
        "# 《夜航藏室》交互与评测优化 · 通俗版 PPT 演讲逐字讲稿（5 页 · 约 3 分 10 秒）",
        "",
        f"> 配套演示文稿：[{out_pptx.name}](./{out_pptx.name})（基于 `25组论文.pptx` 模板，共 5 页，去术语、重原理、双主线首尾呼应，总时长约 **3 分 10 秒**，已同步写入 PPT 每页备注栏）",
        "",
        "---",
        "",
    ]
    for title, tspan, body in scripts:
        md_lines.append(f"## {title}（{tspan}）")
        md_lines.append("")
        md_lines.append(body)
        md_lines.append("")
        md_lines.append("---")
        md_lines.append("")
    OUT_SCRIPT.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"Saved Speaker Script -> {OUT_SCRIPT}")


if __name__ == "__main__":
    build_deck()
