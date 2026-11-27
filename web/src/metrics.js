export const flags = {
  instances:"建筑实例化", lod:"展品距离 LOD", cull:"视锥体剔除", ktx:"KTX2 纹理",
  lazy:"展厅按需加载", prefetch:"靠近通道预取", worker:"Worker 解码模型", pool:"交互对象池", reuse:"复用帧内向量", via:"VIA 视野感知加载"
};
export function settings() {
  const q=new URLSearchParams(location.search);
  return Object.fromEntries(Object.keys(flags).map(k=>[k,q.has(k)?q.get(k)==='1':q.get('preset')!=='base']));
}
export const mean = a => a.length ? a.reduce((x,y)=>x+y,0)/a.length : null;
export function summarize(frames) {
  const dt=frames.map(f=>f.dt).filter(x=>x>0).sort((a,b)=>b-a);
  const slow = fraction => dt.length>=1/fraction ? 1000/mean(dt.slice(0,Math.ceil(dt.length*fraction))) : null;
  return {frames:dt.length, fps:dt.length?1000/mean(dt):null, low1:slow(.01), low01:slow(.001),
    cpu_ms:mean(frames.map(f=>f.cpu)),gpu_ms:mean(frames.map(f=>f.gpu).filter(Number.isFinite)),
    draws:mean(frames.map(f=>f.draws)),triangles:mean(frames.map(f=>f.tris)),
    heap_end:frames.at(-1)?.heap??null, input_submit_ms:mean(frames.flatMap(f=>f.inputs||[]))};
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
}
export function route(t) {
  const phase=Math.floor(t/8)%3, a=t%8;
  return {hall:phase,x:1.25*Math.sin(a*.65),z:6.1-.40*a,yaw:.15*Math.sin(a*.85),pitch:-.055};
}
export function saveJSON(name,value){
  const href=URL.createObjectURL(new Blob([JSON.stringify(value)],{type:'application/json'}));
  const a=Object.assign(document.createElement('a'),{href,download:name});a.click();setTimeout(()=>URL.revokeObjectURL(href),1500);
}
