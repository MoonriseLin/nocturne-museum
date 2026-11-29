import {flags,saveJSON} from './metrics.js';
const $=id=>document.getElementById(id);
const local=path=>window.museumFile?.(path)??path;

export function openLab(app,initial='live'){
  const modal=$('modal');$('dlg-title').textContent='性能观测站';
  $('dlg-body').innerHTML='<div class="lab-tabs"><button data-tab="live">实时监测</button><button data-tab="config">优化开关</button><button data-tab="image">画质对照</button></div><div id="lab-pane"></div>';
  if(!modal.open)modal.showModal();
  const frames=[];let tab=null,lastPaint=0;
  function draw(now){
    const c=$('telemetry');if(!c||now-lastPaint<160||!frames.length)return;lastPaint=now;
    const w=c.clientWidth,h=c.clientHeight,scale=devicePixelRatio;c.width=w*scale;c.height=h*scale;
    const ctx=c.getContext('2d');ctx.scale(scale,scale);ctx.clearRect(0,0,w,h);
    const range=Math.max(2,Math.ceil(Math.max(...frames.map(r=>Math.max(r.cpu,r.gpu??0)))));
    ctx.font='10px monospace';ctx.fillStyle='#aeb7a9';ctx.fillText(range+' ms',3,12);
    ctx.strokeStyle='#63726c55';ctx.lineWidth=1;for(let j=1;j<=3;j++){const y=(h-7)*j/3;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
    for(const [key,color] of [['cpu','#e1bd77'],['gpu','#79c5ca']]){
      ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=1.7;let started=false;
      frames.forEach((row,i)=>{const v=row[key];if(!Number.isFinite(v))return;
        const x=i*(w-2)/119,y=h-5-(h-19)*Math.min(1,v/range);if(!started){ctx.moveTo(x,y);started=true;}else ctx.lineTo(x,y);});ctx.stroke();
    }
    const row=frames.at(-1),timed=frames.filter(f=>Number.isFinite(f.gpu)).at(-1);
    $('live-fps').textContent=row.dt>0?(1000/row.dt).toFixed(0):'—';$('live-cpu').textContent=row.cpu.toFixed(2);
    $('live-gpu').textContent=timed?timed.gpu.toFixed(2):'—';$('live-calls').textContent=row.draws;
  }
  function formatSummary(data){
    const s=data.summary;
    const base=`本轮 ${s.frames} 帧 ／ ${s.fps?.toFixed(2)??'—'} FPS ／ FT P95 ${s.ft_p95_ms?.toFixed(2)??'—'} ms ／ 超 72Hz ${s.over_72hz_pct?.toFixed(1)??'—'}% ／ ${s.draws?.toFixed(1)??'—'} 次绘制/帧`;
    if(data.interaction){
      const it=data.interaction;
      return `${base} ／ 真实拾取 ${it.pick_hits}/${it.pick_attempts}（误抓 ${it.pick_misses}，吸附 ${it.snap_count} 次，判定 ${it.pick_eval_ms_mean?.toFixed(2)??'—'} ms）`;
    }
    return base;
  }
  function render(which){
    tab=which;modal.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===which)));
    const body=$('lab-pane');
    if(which==='live'){
      body.innerHTML='<div class="readouts">'+[['FPS','fps'],['CPU / ms','cpu'],['GPU / ms','gpu'],['绘制调用','calls']].map(([label,k])=>'<div><small>'+label+'</small><b id="live-'+k+'">—</b></div>').join('')+'</div><canvas id="telemetry" aria-label="CPU 与 GPU 最近 120 帧耗时曲线"></canvas><div class="plot-key"><span>● CPU 更新与提交</span>　<span>● GPU 查询</span></div><p>「固定路线」24 秒穿过三厅；「交互拾取路线」在星轨厅真实走完瞄准拾取、近距多轴旋转、展台吸附放回与轨环拆装闭环，并记录帧间隔 P95、72/90 Hz 帧预算超限率及误抓次数。</p><div class="actions"><button id="record">运行固定路线</button><button id="recordInteract">运行交互拾取路线</button><button id="export">导出 JSON</button></div><p id="lab-result"></p>';
      $('export').disabled=!app.last;$('export').onclick=()=>saveJSON(app.last?.mode==='interaction'?'nocturne-interaction.json':'nocturne-tour.json',app.last);
      if(app.last)$('lab-result').textContent=formatSummary(app.last);
      $('record').onclick=async()=>{modal.close();try{await app.begin();openLab(app);}catch(e){$('message').textContent=e.message;}};
      $('recordInteract').onclick=async()=>{modal.close();try{await app.beginInteraction();openLab(app);}catch(e){$('message').textContent=e.message;}};
    }else if(which==='config'){
      body.innerHTML='<p>选择本轮条件，应用后从第一展厅重新加载。高配置主机可勾选「双目立体渲染模拟」与「高负载压力档（2× 像素倍率）」放大渲染差距，再结合浏览器 DevTools CPU 4×–6× 限速测试。</p><div class="flags">'+Object.entries(flags).map(([k,label])=>'<label><input type="checkbox" data-key="'+k+'" '+(app.cfg[k]?'checked':'')+'> '+label+'</label>').join('')+'<label><input type="checkbox" id="stressFlag" '+(app.cfg.stress?'checked':'')+'> 高负载压力档（2×DPR）</label></div><div class="actions"><button id="base">全关</button><button id="opt">全开</button><button id="stressPreset">压力对照预设</button><button id="apply">应用并重载</button></div>';
      const inputs=[...body.querySelectorAll('input[data-key]')];
      const stressInput=$('stressFlag');
      $('base').onclick=()=>{inputs.forEach(x=>x.checked=false);stressInput.checked=false;};
      $('opt').onclick=()=>{inputs.forEach(x=>x.checked=x.dataset.key!=='stereo');stressInput.checked=false;};
      $('stressPreset').onclick=()=>{inputs.forEach(x=>x.checked=x.dataset.key!=='resolution');stressInput.checked=true;};
      $('apply').onclick=()=>{const q=new URLSearchParams(location.search);inputs.forEach(x=>q.set(x.dataset.key,x.checked?'1':'0'));if(stressInput.checked)q.set('stress','1');else q.delete('stress');location.search=q;};
    }else{
      body.innerHTML='<div class="image-rooms"><button data-i="0">星轨厅</button><button data-i="1">青花厅</button><button data-i="2">潮汐厅</button></div><div class="wipe"><img id="cmp-full" alt="优化版同机位截图"><img id="cmp-base" alt="基础版同机位截图"><div class="divider"></div><span>基础版</span><span>优化版</span></div><label class="wipe-range">分界位置 <input id="wipe-range" type="range" min="0" max="100" value="50"></label><p>左右来自本机 960 × 540 的同机位采集。拖动分界线可观察远处副展品、环缘和釉纹的变化。</p>';
      const wipe=body.querySelector('.wipe'),slider=$('wipe-range');
      function split(x){slider.value=x;wipe.style.setProperty('--split',slider.value+'%');}
      slider.oninput=()=>split(slider.value);
      function point(e){const box=wipe.getBoundingClientRect();split(Math.round(100*(e.clientX-box.left)/box.width));}
      wipe.onpointerdown=e=>{wipe.setPointerCapture(e.pointerId);point(e);};wipe.onpointermove=e=>{if(wipe.hasPointerCapture(e.pointerId))point(e);};
      function choose(i){for(const c of ['base','full'])$('cmp-'+c).src=local('./assets/compare-'+i+'-'+c+'.jpg');
        body.querySelectorAll('[data-i]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.i===String(i))));}
      body.querySelectorAll('[data-i]').forEach(b=>b.onclick=()=>choose(b.dataset.i));choose(0);
    }
  }
  modal.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>render(b.dataset.tab));render(initial);
  const monitor=row=>{if(tab!=='live')return;frames.push(row);if(frames.length>120)frames.shift();draw(row.t);};app.monitor=monitor;
  modal.addEventListener('close',()=>{if(app.monitor===monitor)app.monitor=null;},{once:true});
}
