export const renderFlags = {
  instances:"建筑实例化", lod:"展品距离 LOD", cull:"视锥体剔除", ktx:"KTX2 纹理",
  materials:"材质复用与排序", resolution:"调整帧缓冲比例（0.7×）"
};
export const flags = {
  ...renderFlags,
  lazy:"展厅按需加载", prefetch:"靠近通道预取", worker:"Worker 解码模型", pool:"交互对象池", reuse:"复用帧内向量",
  via:"VIA 视野感知加载", stereo:"双目立体渲染模拟"
};
export function settings() {
  const q=new URLSearchParams(location.search);
  const preset=q.get('preset');
  const cfg=Object.fromEntries(Object.keys(flags).map(k=>{
    if(q.has(k))return [k,q.get(k)==='1'];
    if(k==='stereo')return [k,false];
    if(k==='resolution')return [k,preset==='render-on'];
    return [k,preset!=='base'&&!(preset==='render-off'&&Object.hasOwn(renderFlags,k))];
  }));
  cfg.renderScale=cfg.resolution?.7:1;
  const dpr=Number(q.get('dpr'));
  cfg.dpr=Number.isFinite(dpr)&&dpr>0?Math.min(dpr,4):null;
  const bw=Number(q.get('w')), bh=Number(q.get('h'));
  cfg.benchWidth=Number.isFinite(bw)&&bw>=320&&bw<=4096?Math.round(bw):null;
  cfg.benchHeight=Number.isFinite(bh)&&bh>=240&&bh<=4096?Math.round(bh):null;
  cfg.stress=q.get('stress')==='1';
  return cfg;
}
export const mean = a => a.length ? a.reduce((x,y)=>x+y,0)/a.length : null;
export function percentile(sortedAsc, p) {
  if (!sortedAsc.length) return null;
  const idx = (sortedAsc.length - 1) * p;
  const lo = Math.floor(idx), hi = Math.ceil(idx);
  if (lo === hi) return sortedAsc[lo];
  return sortedAsc[lo] + (sortedAsc[hi] - sortedAsc[lo]) * (idx - lo);
}
export function std(values) {
  if (values.length < 2) return 0;
  const m = mean(values);
  return Math.sqrt(values.reduce((s, x) => s + (x - m) ** 2, 0) / (values.length - 1));
}
export function summarize(frames) {
  const dtRaw = frames.map(f => f.dt).filter(x => x > 0);
  const dtDesc = [...dtRaw].sort((a, b) => b - a);
  const dtAsc = [...dtDesc].reverse();
  const slow = fraction => dtDesc.length >= 1 / fraction ? 1000 / mean(dtDesc.slice(0, Math.ceil(dtDesc.length * fraction))) : null;
  const ftMean = mean(dtRaw);
  const ftMedian = percentile(dtAsc, 0.5);
  const ftP95 = percentile(dtAsc, 0.95);
  const ftP90 = percentile(dtAsc, 0.90);
  const fpsList = dtRaw.map(x => 1000 / x).sort((a, b) => a - b);
  const overBudget = ms => dtRaw.length ? 100 * dtRaw.filter(x => x > ms).length / dtRaw.length : null;
  const cpuList = frames.map(f => f.cpu).filter(Number.isFinite);
  const gpuList = frames.map(f => f.gpu).filter(Number.isFinite);
  return {
    frames: dtRaw.length,
    fps: ftMean ? 1000 / ftMean : null,
    fps_median: percentile(fpsList, 0.5),
    fps_p90: percentile(fpsList, 0.10),
    low1: slow(0.01),
    low01: slow(0.001),
    ft_mean_ms: ftMean,
    ft_median_ms: ftMedian,
    ft_sd_ms: std(dtRaw),
    ft_p90_ms: ftP90,
    ft_p95_ms: ftP95,
    over_60hz_pct: overBudget(1000 / 60),
    over_72hz_pct: overBudget(1000 / 72),
    over_90hz_pct: overBudget(1000 / 90),
    cpu_ms: mean(cpuList),
    cpu_p95_ms: percentile([...cpuList].sort((a, b) => a - b), 0.95),
    gpu_ms: mean(gpuList),
    gpu_p95_ms: percentile([...gpuList].sort((a, b) => a - b), 0.95),
    gpu_valid_frames: gpuList.length,
    gpu_valid_rate_pct: frames.length ? 100 * gpuList.length / frames.length : 0,
    draws: mean(frames.map(f => f.draws)),
    triangles: mean(frames.map(f => f.tris)),
    heap_end: frames.at(-1)?.heap ?? null,
    input_submit_ms: mean(frames.flatMap(f => f.inputs || []))
  };
}
export class GpuTimer {
  constructor(gl) { this.gl=gl; this.ext=gl.getExtension('EXT_disjoint_timer_query_webgl2'); this.pending=[]; }
  begin(row) {
    const gl=this.gl, ext=this.ext;
    if(!ext) return;
    if(gl.getParameter(ext.GPU_DISJOINT_EXT)){for(const [q] of this.pending) gl.deleteQuery(q);this.pending.length=0;return;}
    while(this.pending.length && gl.getQueryParameter(this.pending[0][0],gl.QUERY_RESULT_AVAILABLE)){
      const [q,source]=this.pending.shift();source.gpu=gl.getQueryParameter(q,gl.QUERY_RESULT)/1e6;gl.deleteQuery(q);
    }
    if(this.pending.length>12)return;
    const q=gl.createQuery();gl.beginQuery(ext.TIME_ELAPSED_EXT,q);this.active=q;this.pending.push([q,row]);
  }
  end(){if(this.active){this.gl.endQuery(this.ext.TIME_ELAPSED_EXT);this.active=null;}}
  poll(){
    const gl=this.gl, ext=this.ext;
    if(!ext||!this.pending.length) return;
    if(gl.getParameter(ext.GPU_DISJOINT_EXT)){for(const [q] of this.pending) gl.deleteQuery(q);this.pending.length=0;return;}
    while(this.pending.length && gl.getQueryParameter(this.pending[0][0],gl.QUERY_RESULT_AVAILABLE)){
      const [q,source]=this.pending.shift();source.gpu=gl.getQueryParameter(q,gl.QUERY_RESULT)/1e6;gl.deleteQuery(q);
    }
  }
}
export function route(t) {
  const phase=Math.floor(t/8)%3, a=t%8;
  return {hall:phase,x:1.25*Math.sin(a*.65),z:6.1-.40*a,yaw:.15*Math.sin(a*.85),pitch:-.055};
}
export function saveJSON(name,value){
  const href=URL.createObjectURL(new Blob([JSON.stringify(value)],{type:'application/json'}));
  const a=Object.assign(document.createElement('a'),{href,download:name});a.click();setTimeout(()=>URL.revokeObjectURL(href),1500);
}
