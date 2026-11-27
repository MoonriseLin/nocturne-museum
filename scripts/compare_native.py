"""Join exported Unity runs with optimized Web trials. Keep different memory/CPU scopes labelled."""
import argparse, csv, gzip, json, statistics
from pathlib import Path
from collections import defaultdict

ROOT=Path(__file__).resolve().parents[1]
def average(values):
    values=list(values)
    return statistics.mean(values) if values else None
def valid(frames,key):
    return [r[key] for r in frames if r.get(key) is not None and r[key]>=0]
def web(p):
    d=json.load(gzip.open(p)); s=d['summary']
    return dict(fps=s['fps'],low1=s['low1'],low01=s['low01'],gpu_ms=s['gpu_ms'],switch_ms=average(e['interactive_ms'] for e in d['switches']),
                input_proxy_ms=s['input_submit_ms'],first_ms=d['first_ms'],cpu_scope_ms=s['cpu_ms'],heap_scope_mib=s['heap_end']/1048576)
def native(p):
    d=json.loads(p.read_text(encoding='utf-8-sig'))
    if d.get('exhibition')!='nocturne-21':raise ValueError(f'{p}: 需要 21 件藏品版本的 Unity 采样文件')
    if (d['width'],d['height'])!=(960,540): raise ValueError(f'{p}: 请将原生分辨率设为 960×540')
    f=d['frames']; dt=sorted((x['dt'] for x in f if x['dt']>0),reverse=True)
    import math
    def low(fraction):
        return 1000/average(dt[:math.ceil(len(dt)*fraction)]) if len(dt)>=1/fraction else None
    return dict(fps=1000/average(dt),low1=low(.01),low01=low(.001),gpu_ms=average(valid(f,'gpu')),
                switch_ms=average(e['interactive_ms'] for e in d['switches']),input_proxy_ms=average(valid(f,'input_submit_ms')),
                first_ms=d.get('first_ms'),cpu_scope_ms=average(valid(f,'cpu')),heap_scope_mib=f[-1]['managedMB'])
def main():
    parser=argparse.ArgumentParser();parser.add_argument('native',nargs='+',type=Path);parser.add_argument('--out',type=Path,default=ROOT/'results/native-comparison.csv')
    args=parser.parse_args()
    results=[('Web',web(p)) for p in sorted((ROOT/'results').glob('full-*.json.gz'))]
    results.extend(('Unity',native(p)) for p in args.native)
    vals=defaultdict(list)
    for platform,row in results:
        for k,v in row.items():
            if v is not None: vals[platform,k].append(v)
    with args.out.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['指标','Web 中位数','Unity 中位数','相对 Unity 差值 %','比较口径'])
        for k in results[0][1]:
            a=vals['Web',k];b=vals['Unity',k];x=statistics.median(a) if a else None;y=statistics.median(b) if b else None
            notes={'first_ms':'浏览器导航起点 / Unity 引擎时钟起点','cpu_scope_ms':'JS更新与提交 / 引擎CPU帧','heap_scope_mib':'JS堆 / 已用Mono托管内存','input_proxy_ms':'合成点击到提交 / 路线触发到帧末'}
            delta=100*(x-y)/y if x is not None and y and k not in notes else None
            w.writerow([k,x,y,delta,notes.get(k,'同路线，分别按三轮中位数')])
    print(args.out)
if __name__=='__main__': main()
