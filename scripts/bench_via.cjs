// Local VIA measurements. Start scripts/serve.py before running this script.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const {gzipSync}=require('node:zlib');
const {launchChromium}=require('./chromium.cjs');

const out=path.resolve(__dirname,'../results/via');
const base=process.env.MUSEUM_URL||'http://127.0.0.1:8025/';
const viewport={width:1440,height:960};
const seconds=24;
const presets={
  fast3g:{label:'Fast 3G',down:200000,up:93750,latency:150},
  '10mbps':{label:'10 Mbps',down:1250000,up:625000,latency:60},
  '30mbps':{label:'30 Mbps',down:3750000,up:1875000,latency:30},
  local:{label:'Local',down:-1,up:-1,latency:0}
};
const conditions=['control','via'];
const tests=[
  ...Object.keys(presets).map(net=>({net,hall:0,view:'default'})),
  ...[1,2].map(hall=>({net:'10mbps',hall,view:'default'})),
  ...['narrow','wide'].map(view=>({net:'10mbps',hall:0,view}))
];
const id=(test,condition,rep)=>[test.net,test.hall,test.view,condition,rep].join('-');
const repeats=[1,2,3];

function writeJSON(name,value){
  const file=path.join(out,name);
  const json=JSON.stringify(value,null,name.endsWith('.gz')?0:2)+'\n';
  fs.writeFileSync(file,name.endsWith('.gz')?gzipSync(json):json);
}

function median(values){
  const sorted=[...values].sort((a,b)=>a-b), middle=sorted.length>>1;
  return sorted.length%2?sorted[middle]:(sorted[middle-1]+sorted[middle])/2;
}

async function visit(browser,test,condition,measure,{cleanImage=false}={}){
  const context=await browser.newContext({viewport,deviceScaleFactor:1,serviceWorkers:'block'});
  try{
    const page=await context.newPage();
    const errors=[];
    const requests=[];
    page.on('pageerror',error=>errors.push(String(error)));
    page.on('console',message=>{if(message.type()==='error')errors.push(message.text());});
    page.on('response',response=>{if(response.status()>=400)errors.push(response.status()+' '+response.url());});
    const cdp=await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
    cdp.on('Network.requestWillBeSent',event=>requests.push({
      pathname:new URL(event.request.url).pathname,timestamp:event.timestamp,wallTime:event.wallTime
    }));
    const net=presets[test.net];
    await cdp.send('Network.emulateNetworkConditions',{
      offline:false,latency:net.latency,downloadThroughput:net.down,uploadThroughput:net.up
    });
    if(cleanImage){
      await page.addInitScript(()=>{
        function styleCanvas(){
          const style=document.createElement('style');
          style.textContent='.stage> :not(#view),.stage::after{visibility:hidden!important}';
          document.head.append(style);
        }
        document.addEventListener('DOMContentLoaded',styleCanvas,{once:true});
      });
    }
    const url=new URL(base);
    for(const [key,value] of Object.entries({preset:'opt',via:Number(condition==='via'),bench:1,...test}))
      url.searchParams.set(key,value);
    await page.goto(url.href,{waitUntil:'commit'});
    const result=await measure(page);
    const health=await page.evaluate(()=>({errors:museum.errors,textureEvents:museum.textureEvents,
      environment:museum.environment,flags:museum.cfg,origin:performance.timeOrigin,
      width:document.getElementById('view').width,height:document.getElementById('view').height}));
    assert.deepEqual([...errors,...health.errors,...health.textureEvents],[],'页面错误或纹理回退 '+url);
    assert(health.environment.webgl2&&health.environment.gpu&&!/swiftshader|llvmpipe|software/i.test(health.environment.gpu),
      '实验需要可识别的硬件 WebGL2 渲染器');
    assert.equal(health.width,960);assert.equal(health.height,540);
    assert.equal(health.flags.via,condition==='via');
    assert(Object.entries(health.flags).every(([key,on])=>key==='via'||on),'其他九项优化应保持开启');
    return {...result,...health,requests};
  }finally{await context.close();}
}

async function waitForHall(page,hall){
  await page.waitForFunction(i=>window.museum?.errors.length||
    (window.museum?.ready&&Number.isFinite(window.museum.via.halls[i]?.hall_complete_ms)),hall,{timeout:120000});
  return page.evaluate(i=>{
    if(museum.errors.length)throw Error(museum.errors.join('\n'));
    return museum.via.halls[i];
  },hall);
}

function verifyLoad(visit,test,condition){
  const expected={narrow:[1,2],default:[4,4],wide:[6,7]}[test.view];
  assert(visit.inViewCount>=expected[0]&&visit.inViewCount<=expected[1],'起始入镜数');
  assert(visit.first_frame_ms<=visit.first_inview_lo_ms&&visit.first_inview_lo_ms<=visit.inview_lo_complete_ms);
  assert(visit.inview_lo_complete_ms<=visit.inview_hi_complete_ms&&visit.inview_hi_complete_ms<=visit.hall_complete_ms);
  assert(visit.hall_lo_complete_ms<=visit.hall_complete_ms&&visit.totalCount===7);
  assert(Math.abs(visit.abs_hall_complete_ms-visit.trigger_ms-visit.hall_complete_ms)<.0001);
  const entries=Object.values(visit.exhibits);
  for(const e of entries){
    for(const level of ['lo','hi']){
      const [start,decoded,rendered]=['FetchStart','Decoded','Rendered'].map(key=>e[level+key+'_ms']);
      assert([start,decoded,rendered].every(Number.isFinite)&&start<=decoded&&decoded<=rendered);
    }
    assert(e.loRendered_ms<=e.hiRendered_ms);
  }
  if(condition==='via'&&visit.outViewVariants.length){
    const visible=entries.filter(e=>e.inView), outside=entries.filter(e=>!e.inView);
    assert(Math.max(...visible.map(e=>e.hiDecoded_ms))<=Math.min(...outside.map(e=>e.loFetchStart_ms)),
      '视野内高模解码完成后才能调度视野外低模');
  }
}

async function collectLoad(browser){
  for(const test of tests){
    for(const rep of repeats){
      for(const condition of rep===2?conditions.toReversed():conditions){
        const result=await visit(browser,test,condition,async page=>({hallMetrics:await waitForHall(page,test.hall)}));
        verifyLoad(result.hallMetrics,test,condition);
        const name='load-'+id(test,condition,rep);
        writeJSON(name+'.json',{test,condition,rep,...result});
        console.log(name, ['abs_inview_lo_complete_ms','abs_inview_hi_complete_ms','abs_hall_complete_ms']
          .map(metric=>result.hallMetrics[metric].toFixed(1)).join(' / '),'ms');
      }
    }
  }
}

function targetTimes(test){
  function stat(condition,metric){
    return median(repeats.map(rep=>{
      const p=path.join(out,'load-'+id(test,condition,rep)+'.json');
      return JSON.parse(fs.readFileSync(p)).hallMetrics[metric];
    }));
  }
  const lo=stat('via','abs_inview_lo_complete_ms'),ctrlLo=stat('control','abs_inview_lo_complete_ms');
  const hi=stat('via','abs_inview_hi_complete_ms'),ctrlHi=stat('control','abs_inview_hi_complete_ms');
  return [Math.round(Math.max(lo+70,(lo+ctrlLo)/2)),Math.round(Math.max(hi+90,(hi+ctrlHi)/2)),
    Math.ceil(Math.max(...conditions.map(c=>stat(c,'abs_hall_complete_ms')))+1400)];
}

async function capture(page,filename,target){
  await page.waitForFunction(t=>performance.now()>=t,target,{timeout:120000});
  const canvas=page.locator('#view');
  const clip=await canvas.boundingBox();
  assert(clip&&clip.width===960&&clip.height===540,'画布截图尺寸');
  const before=await page.evaluate(()=>performance.now());
  // Screenshot with the compositor; preserve a real time window enclosing the capture.
  const buffer=await page.screenshot({clip,scale:'css'});
  const after=await page.evaluate(()=>performance.now());
  const sc=await page.evaluate(()=>{
    const h=window.museum?.via.halls[0];
    return h?Object.values(h.exhibits):[];
  });
  const shown=key=>sc.filter(e=>e.inView&&Number.isFinite(e[key])&&e[key]<=before).length;
  fs.writeFileSync(path.join(out,filename),buffer);
  return {filename,target_ms:target,capture_start_ms:before,capture_end_ms:after,
    inViewLo:shown('loRendered_ms'),inViewHi:shown('hiRendered_ms')};
}

async function collectTimeline(browser){
  for(const net of ['fast3g','10mbps']){
    const test={net,hall:0,view:'default'};
    const targets=targetTimes(test);
    for(const condition of conditions){
      const result=await visit(browser,test,condition,async page=>{
        const captures=[];
        for(const [i,time] of targets.entries()){
          captures.push(await capture(page,`timeline-${net}-${condition}-${i+1}.png`,time));
        }
        return {captures,hallMetrics:await waitForHall(page,0)};
      },{cleanImage:true});
      verifyLoad(result.hallMetrics,test,condition);
      writeJSON(`timeline-${net}-${condition}.json`,{test,condition,...result});
      console.log(net,condition,result.captures.map(c=>[c.target_ms,Math.round(c.capture_start_ms),c.inViewLo,c.inViewHi]));
    }
  }
}

async function collectRuntime(browser){
  const test={net:'local',hall:0,view:'default'};
  for(const rep of repeats){
    for(const condition of rep===2?conditions.toReversed():conditions){
      const result=await visit(browser,test,condition,async page=>{
        await waitForHall(page,0);
        const route=await page.evaluate(duration=>museum.begin(duration),seconds);
        assert.deepEqual(route.switches.map(s=>s.hall),[1,2],'固定路线须经过三个厅');
        assert(route.frames.length>0);
        return {route,duration_s:seconds};
      });
      writeJSON(`runtime-${condition}-${rep}.json.gz`,{test,condition,rep,...result});
      console.log('24 s',condition,rep,result.route.summary);
    }
  }
}

async function compareImages(browser,filenames){
  const page=await browser.newPage();
  try{
    return await page.evaluate(async files=>{
      async function pixels(encoded){
        const bytes=Uint8Array.from(atob(encoded),char=>char.charCodeAt(0));
        const image=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
        const canvas=new OffscreenCanvas(image.width,image.height);
        const ctx=canvas.getContext('2d');
        ctx.drawImage(image,0,0);
        const data=ctx.getImageData(0,0,image.width,image.height).data;
        image.close();
        return {width:canvas.width,height:canvas.height,data};
      }
      const [a,b]=await Promise.all(files.map(pixels));
      if(a.width!==b.width||a.height!==b.height)throw Error('画质截图尺寸不一致');
      let absolute=0,squared=0,differentPixels=0;
      for(let i=0;i<a.data.length;i+=4){
        let changed=false;
        for(let channel=0;channel<3;channel++){
          const difference=a.data[i+channel]-b.data[i+channel];
          absolute+=Math.abs(difference);squared+=difference**2;changed||=difference!==0;
        }
        differentPixels+=Number(changed);
      }
      const count=a.width*a.height*3, mse=squared/count;
      return {width:a.width,height:a.height,differentPixels,mae:absolute/count,mse,
        psnrDb:mse===0?'Infinity':10*Math.log10(255**2/mse)};
    },filenames.map(name=>fs.readFileSync(path.join(out,name)).toString('base64')));
  }finally{await page.close();}
}

async function collectQuality(browser){
  for(const hall of [0,1,2]){
    const test={net:'local',hall,view:'default'},files=[];
    for(const condition of conditions){
      const filename=`quality-hall${hall}-${condition}.png`;
      const result=await visit(browser,test,condition,async page=>{
        const hallMetrics=await waitForHall(page,hall);
        await page.evaluate(i=>museum.snap(i),hall);
        await page.locator('#view').screenshot({path:path.join(out,filename),scale:'css'});
        return {hallMetrics,filename};
      },{cleanImage:true});
      files.push(filename);
      writeJSON(`quality-hall${hall}-${condition}.json`,{test,condition,...result});
    }
    const comparison=await compareImages(browser,files);
    writeJSON(`quality-hall${hall}.json`,{hall,files,...comparison});
    console.log('画质',hall,comparison);
  }
}

async function main(){
  const mode=process.argv[2]||'all';
  const stages={load:collectLoad,timeline:collectTimeline,runtime:collectRuntime,quality:collectQuality};
  assert(mode==='all'||Object.hasOwn(stages,mode),'用法：node scripts/bench_via.cjs [load|timeline|runtime|quality]');
  fs.mkdirSync(out,{recursive:true});
  const browser=await launchChromium(['--enable-precise-memory-info','--disable-background-timer-throttling']);
  try{
    if(mode==='load'||mode==='all'){
      const hardware=process.platform==='darwin'?Object.fromEntries(['hw.model','machdep.cpu.brand_string','kern.osproductversion']
        .map(key=>[key,execFileSync('/usr/sbin/sysctl',['-n',key],{encoding:'utf8'}).trim()])):{};
      writeJSON('environment.json',{date:new Date().toISOString(),platform:process.platform,arch:process.arch,
        osRelease:os.release(),hardware,node:process.version,chrome:browser.version(),
        playwright:require((process.env.PLAYWRIGHT||'playwright-core')+'/package.json').version,viewport,
        deviceScaleFactor:1,base,networks:presets});
    }
    for(const [name,run] of Object.entries(stages))if(mode==='all'||mode===name)await run(browser);
  }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
