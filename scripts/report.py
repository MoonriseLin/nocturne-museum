"""Summarize independent browser trials, DevTools trace and fixed-view captures."""
import csv, gzip, json, math, statistics as st
from collections import defaultdict, Counter
from pathlib import Path
import markdown
from figures import workload
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[1]; data=root/'results'; docs=root/'docs'
names={'base':'基础版','full':'全部开启','instances':'关实例化','lod':'关 LOD','cull':'关剔除','ktx':'换 PNG','lazy':'关按需','prefetch':'关预取','worker':'主线程解码','pool':'关对象池','reuse':'关向量复用'}
def read(p):
    with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def table(head,rows):
    return '\n'.join(['| '+' | '.join(map(str,line))+' |' for line in [head,['---']*len(head),*rows]])
def fmt(x,n=2):return f'{(0 if round(x,n)==0 else x):,.{n}f}'
def change(a,b):return 100*(b/a-1)
rows=[]
for case in names:
    for p in sorted(data.glob(case+'-*.json.gz')):
        r=read(p); s=r['summary']; assert r['width']==960 and r['height']==540 and len(r['switches'])==2
        assert r['textureEvents']==[] and r['duration_s']==24
        row={**s,'condition':case,'rep':r['rep'],'switch_ms':st.mean(e['interactive_ms'] for e in r['switches']),
            'full_detail_ms':st.mean(e['detail_ms'] for e in r['switches']),'first_ms':r['first_ms'],'heap_mib':s['heap_end']/2**20,
            'gpu_samples':sum(f['gpu'] is not None for f in r['frames']),'gpu_name':r['environment']['gpu'],'browser':r['browser']}
        rows.append(row)
assert Counter(x['condition'] for x in rows)==dict.fromkeys(names,3),'Expected three 24s trials for each of the eleven conditions'
with (data/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
workload(rows,data)
def med(case,key):return st.median(r[key] for r in rows if r['condition']==case)
def values(case,key):return [r[key] for r in rows if r['condition']==case]
def reduced(key,off='base'):return -change(med(off,key),med('full',key))

# Restrict trace summaries to the renderer main thread and complete events.
tr=read(data/'chromium-trace.json.gz')['traceEvents']
tids={(e['pid'],e['tid']) for e in tr if e['name']=='thread_name' and e.get('args',{}).get('name')=='CrRendererMain'}
complete=[e for e in tr if (e['pid'],e['tid']) in tids and e['ph']=='X' and 'dur' in e]
gc=[e for e in complete if e['name'] in ('MinorGC','MajorGC')]
major=sum(e['name']=='MajorGC' for e in gc)
longs=[e for e in complete if e['name']=='RunTask' and e['dur']>=50000]
trace_stats={'renderer_main_threads':len(tids),'MinorGC':len(gc)-major,'MajorGC':major,'gc_duration_ms':sum(e['dur'] for e in gc)/1000,'long_RunTask':len(longs)}
(data/'trace-summary.json').write_text(json.dumps(trace_stats,indent=2))

quality=[]
for i in range(1,4):
    x,y=[np.asarray(Image.open(data/f'{c}-hall{i}.png').convert('RGB')).astype(float) for c in ('base','full')]
    assert x.shape==y.shape==(540,960,3)
    delta=x-y;mae=np.abs(delta).mean();psnr=10*math.log10(255**2/np.mean(delta**2)) if mae else math.inf
    quality.append([['星轨厅','青花厅','潮汐厅'][i-1],fmt(mae,3),fmt(psnr,2)])
audit=json.loads((data/'texture-audit.json').read_text())
sizes={k:sum(e['bytes'] for e in r['assetBytes']) for k,r in audit.items()}
assert all(len(v['assetBytes'])==3 for v in audit.values())
textures={k:', '.join(sorted(set(v['format'] for v in r['storage']))) or '无记录' for k,r in audit.items()}
# Raw payload size under the observed format, without driver overhead and padding.
formats={'0x8c43':(1,4,'sRGB RGBA8'),'0x8058':(1,4,'RGBA8'),'0x8c4c':(4,8,'sRGB DXT1'),'0x8c4d':(4,8,'sRGB DXT1A'),'0x83f0':(4,8,'DXT1'),'0x83f1':(4,8,'DXT1A'),'0x8c4f':(4,16,'sRGB DXT5'),'0x8e8d':(4,16,'BC7 sRGB'),'0x9275':(4,8,'ETC2 sRGB')}
def tex_size(k):
    if not audit[k]['storage']:return '未取得格式'
    v=audit[k]['storage'][0];spec=formats.get(v['format'])
    if not spec:return textures[k]+'，容量待核'
    block,bpp,label=spec
    size=sum(math.ceil(max(1,v['width']>>i)/block)*math.ceil(max(1,v['height']>>i)/block)*bpp for i in range(v['levels']))
    return f'{label}，{size/1024:.1f} KiB/张'

pages=[]
pages.append(f"""# 器物馆《夜航藏室》性能对比报告

第 25 组 · 虚拟博物馆 · 桌面无头显实验 · 2026 年 11 月 24 日

![博物馆界面](../results/museum-desktop.jpg)

## 研究问题与结果

在同一台电脑上，建筑实例化、距离 LOD、按需加载等处理，能否改善桌面浏览器中的参观体验？三厅采用黄铜拱架、瓷纹窗棂和起伏石肋。每厅七件，共 21 件独立造型。每轮触发两次切厅，并按固定频率抓取展品。基础版与全开版的平均帧率中位数分别为 **{med('base','fps'):.2f}** 与 **{med('full','fps'):.2f} FPS**。在本机约 60 Hz 的调度节奏下，工作量指标更能揭示差异。

- 全开后，绘制调用从 **{med('base','draws'):.1f}** 降至 **{med('full','draws'):.1f} 次/帧**，三角形数降低 **{reduced('triangles'):.1f}%**。
- 单独关闭实例化后，平均调用达到 **{med('instances','draws'):.1f} 次/帧**。单独关闭 LOD 后，三角形达到 **{med('lod','triangles'):,.0f} 个/帧**。两项优化分别减少了提交次数和远景几何量。
- Unity 工程复用同一份模型、纹理源图、相机路线和交互逻辑。当前样本覆盖桌面浏览器，Unity Player 与头显端均未实测，因此 Web 相对原生的百分比尚无可报告数值。""")

comparison=[]
for k,label,n in [('fps','平均 FPS',2),('low1','1% low（FPS）',2),('low01','0.1% low（FPS）',2),('cpu_ms','CPU 更新及提交（ms/帧）',3),('gpu_ms','GPU 查询（ms/帧）',3),('first_ms','首次可交互帧（ms）',1),('switch_ms','切厅到首幅可交互帧（ms）',1),('full_detail_ms','切厅到高模首帧（ms）',1),('heap_mib','末帧主线程 JS 堆（MiB）',2),('input_submit_ms','合成输入到提交（ms）',3)]:
    comparison.append([label,fmt(med('base',k),n),fmt(med('full',k),n),'待实测'])
pages.append(f"""## 同机对照与六项指标

{table(['指标','Web 基础版','Web 全开版','Unity 桌面版'],comparison)}

**场景与环境。** Linux x86-64、Xeon Gold 6226R、RTX 4090、Edge {rows[0]['browser']}（无头 Chromium、ANGLE/OpenGL，已核对硬件渲染器）。渲染缓冲区 960 × 540，像素倍率 1，相同机位、材质源图、阴影配置和控制脚本。每项使用独立页面上下文，禁用 HTTP 缓存；静态资源来自本机环回服务。这些条件不包含公网等待或双目渲染开销。

**重复设计。** 每个条件 24 秒，3 次独立重复，共 33 次、{sum(r['frames'] for r in rows):,} 个帧间隔。先按次汇总再取三次中位数。每次穿过 3 个展厅，触发 2 次切换。基础版 / 全开版的三次首屏时间依次为 {', '.join(fmt(x,1) for x in values('base','first_ms'))} / {', '.join(fmt(x,1) for x in values('full','first_ms'))} ms，可见首次准备时间的波动。着色器与操作系统缓存可能跨上下文保留。

**帧与输入时间。** 平均 FPS 为 1000 除以平均帧间隔。1% 与 0.1% low 分别取最慢 1% 与 0.1% 帧间隔的均值，再倒数换算。CPU 是更新场景并调用渲染的主线程墙钟耗时，GPU 查询异步返回，二者可重叠。实时监测面板和独立观察台在正式路线采样期间均关闭。程序在路线中触发点击，从事件时间戳量到反馈帧的渲染调用返回，未覆盖鼠标硬件、显示扫描或用户所见延迟。

**内存与画质。** JS 堆在末帧读取，受 GC 时点影响。PNG 与 KTX2 在此机上的纹理存储估算分别为 {tex_size('base')} 和 {tex_size('full')}，按各 mip 的实际存储格式计算。进程总内存及整卡显存未纳入这个数值。三厅的固定视角截图与画质分数见末页。""")
abl=[]
for case in list(names)[1:]:
    abl.append([names[case],fmt(med(case,'fps')),fmt(change(med(case,'fps'),med('full','fps')),2)+'%',fmt(med(case,'cpu_ms'),3),fmt(med(case,'gpu_ms'),3),fmt(med(case,'draws'),1),fmt(med(case,'triangles'),0),fmt(med(case,'switch_ms'),1)])
pages.append(f"""## 哪些优化改善了哪项指标

每行在全开版上只改变一项条件。「FPS 增益」为恢复此项优化后相对当前行的变化。不同开关可能相互影响，单项差值不能直接相加。表中 CPU、GPU 与切厅耗时均以毫秒为单位。

{table(['配置','FPS','FPS 增益','CPU','GPU','调用/帧','三角形/帧','切厅'],abl)}

**几何与提交。** 保持其他优化开启时，实例化减少 {reduced('draws','instances'):.1f}% 的绘制调用，LOD 减少 {reduced('triangles','lod'):.1f}% 的三角形。视锥剔除以可见包围体为单位，关闭后提交的三角形数变为 {med('cull','triangles'):,.0f} 个/帧。评估建筑合批时应同时观察批次大小和剔除粒度。

**资源加载。** 三张 PNG 合计 {sizes['base']/1024:.1f} KiB，KTX2 合计 {sizes['full']/1024:.1f} KiB，纹理文件体积减少 {100*(1-sizes['full']/sizes['base']):.1f}%。首次使用 KTX2 还需准备转码器与 Worker。全开 / 仅换回 PNG 的首次可交互时间分别为 {med('full','first_ms'):.1f} / {med('ktx','first_ms'):.1f} ms。全开 / 关闭按需的首屏分别为 {med('full','first_ms'):.1f} / {med('lazy','first_ms'):.1f} ms。关闭预取的切厅中位数为 {med('prefetch','switch_ms'):.1f} ms。各项比较基于环回服务，加载收益与网络和缓存条件相关。

**分配与解码。** 特效间隔 500 ms，持续 420 ms，并发量较低；每次只复用一个帧内工作向量。当前三轮样本不足以把微小 FPS 差异归因为 GC 减少。Worker 只迁移量化网格的解码，纹理转码及 GPU 上传另有成本。

**时间线。** 另录基础版 5 秒压缩路线，DevTools 时间线在渲染主线程上记录 {len(gc)-major} 次 MinorGC、{major} 次 MajorGC，上述完整事件总时长 {trace_stats['gc_duration_ms']:.2f} ms。5 秒跟踪独立于 24 秒正式采样。原文件为 `results/chromium-trace.json.gz`。""")
pages.append(f"""## 提交开销、几何细节与帧时间

![工作量和每轮帧耗时](../results/workload-trials.png)

左图以基础版为 100%，比较在同一路线上提交的工作量。关闭实例化会增加调用次数；关闭 LOD 时，相机仍会拿到远处副展品的高精度网格。右图每个点代表一轮 24 秒采样的均值，短横线是三轮中位数。

**观测能力。** 基础版与全开版各轮 CPU 更新与提交耗时分别为 {', '.join(fmt(x,3) for x in values('base','cpu_ms'))} / {', '.join(fmt(x,3) for x in values('full','cpu_ms'))} ms。GPU 查询分别为 {', '.join(fmt(x,3) for x in values('base','gpu_ms'))} / {', '.join(fmt(x,3) for x in values('full','gpu_ms'))} ms。CPU 时段包含 JavaScript 更新、渲染指令提交和少量计时开销。GC 跟踪只能支持事件级解释，三次重复无法区分很小的时间差与背景波动。

**如何在展览中复查。** 打开「性能实验」观察最近 120 帧的 CPU/GPU 曲线。在「优化开关」中只关闭实例化，重新载入后从相同机位观看拱架和窗棂。进入「画质对照」把分界线移过天球仪边缘和远景副展台；交互滑杆关联两张已采集截图。PNG 原图和每帧记录随作业包提供。

**场景范围。** 装配分解、标注、剖切和线框用于交互观察，不在这条固定性能路线内。单文件演示将资源嵌入 HTML；加载时间由 HTTP 多文件版测得。""")
pages.append(f"""## 固定视角画质与原生复测

![同视角三厅对照：左侧基础版，右侧全开版](../results/quality-pairs.jpg)

图中每行依次为星轨厅、青花厅、潮汐厅，左为基础版，右为全开版。对 960 × 540 的完整 RGB 像素阵列计算 MAE 与 PSNR。误差综合了 LOD、纹理转码与渲染差异；三个机位只能代表本实验的观察角度。

{table(['机位','RGB 平均绝对误差（0–255）','PSNR（dB）'],quality)}

**补齐 Unity 对照。** 在同一台电脑导出 Unity 桌面 Player，以 960 × 540 窗口运行；每次冷启动后用 F9 采样，共三轮。切回默认机位按 F8 取图。用 `scripts/compare_native.py` 汇总原生 JSON 和本报告 Web 数据；引擎 CPU 帧与浏览器提交耗时、Mono 堆与 JS 堆分别列出各自口径。头显与显示端到端延迟超出此次桌面实验的测量范围。""")
# Compose a figure only from measured frames, retaining the unmodified PNGs alongside it.
pairs=Image.new('RGB',(768,3*216),(240,238,232))
for y in range(3):
    for x,c in enumerate(('base','full')):
        with Image.open(data/f'{c}-hall{y+1}.png') as im:
            pairs.paste(im.convert('RGB').resize((384,216),Image.Resampling.LANCZOS),(384*x,216*y))
pairs.save(data/'quality-pairs.jpg',quality=92)
(docs/'性能对比报告.md').write_text('\n\n'.join(pages)+'\n',encoding='utf8')
style="""@page{size:A4;margin:15mm 17mm}*{box-sizing:border-box}body{font:10pt/1.62 'Noto Sans CJK SC',sans-serif;color:#2c3028;margin:0}article{break-after:page}article:last-child{break-after:auto}h1,h2{font-family:'Noto Serif CJK SC',serif;color:#4a392f;line-height:1.35}h1{font-size:27pt}h2{font-size:18pt;border-bottom:1px solid #9d7c59;padding-bottom:6px}p,li{margin:6px 0}table{border-collapse:collapse;width:100%;font-size:9.3pt;margin:7px 0 12px}th,td{padding:4px 6px;border-bottom:1px solid #d9d2c4;text-align:right}th:first-child,td:first-child{text-align:left}th{background:#eae5d9}img{width:100%;display:block}article:first-child img{max-height:110mm;object-fit:contain;object-position:left center}article:last-child img{width:81%;margin:auto}code{font-size:8.7pt}small{font-size:8pt;color:#82563e;letter-spacing:.12em} @media screen{body{max-width:800px;margin:20px auto}article{margin-bottom:42px}}"""
html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>器物馆 · 性能对比报告</title><style>'+style+'</style><body>'+''.join('<article><small>NOCTURNE COLLECTION　 /　 第 25 组　 /　 '+str(i+1)+'</small>'+markdown.markdown(page,extensions=['tables'])+'</article>' for i,page in enumerate(pages))+'</body></html>'
(docs/'性能对比报告.html').write_text(html,encoding='utf8')
print(f'{len(rows)} trials, {sum(r["frames"] for r in rows)} frames')

