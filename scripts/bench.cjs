// Install playwright-core 1.48.2. Point EDGE or CHROME at a Chromium browser.
const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib');
const {launchChromium}=require('./chromium.cjs');
const root=path.resolve(__dirname,'..'),out=path.join(root,'results');
const mode=process.argv[2]||'record';
const presets={base:'preset=base',full:'preset=opt',instances:'instances=0',lod:'lod=0',cull:'cull=0',ktx:'ktx=0',
  lazy:'lazy=0',prefetch:'prefetch=0',worker:'worker=0',pool:'pool=0',reuse:'reuse=0'};
const base=process.env.MUSEUM_URL||'http://127.0.0.1:8025/';
const sleep=t=>new Promise(r=>setTimeout(r,t));
async function main(){
  const browser=await launchChromium(['--enable-precise-memory-info','--disable-background-timer-throttling']);
  try{
    async function visit(query,bench){
      const context=await browser.newContext({viewport:{width:1440,height:960},deviceScaleFactor:1});
      const page=await context.newPage();page.on('pageerror',e=>console.error('PAGE',String(e)));
      page.on('console',m=>{if(m.type()==='error')console.error(m.text());});
      const cdp=await context.newCDPSession(page);await cdp.send('Network.enable');await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
      await page.goto(base+'?'+query+(bench?'&bench=1':''));await page.waitForFunction(()=>window.museum?.ready||window.museum?.errors.length);
      const errors=await page.evaluate(()=>museum.errors);if(errors.length)throw Error(errors.join(';'));
      return {context,page,cdp};
    }
    if(['art','portraits','check'].includes(mode)){
      const via=process.env.VIA||'1';
      const {context,page}=await visit('preset=opt&via='+via,false);
      if(mode==='portraits'){
        for(let i=0;i<3;i++)for(const photo of await page.evaluate(i=>museum.portraits(i),i))
          fs.writeFileSync(path.join(root,'web/assets',photo.model+'-object.jpg'),Buffer.from(photo.image.split(',')[1],'base64'));
      }else if(mode==='art'){
        for(const [i,key] of ['orrery','porcelain','tidal'].entries()){
          const jpeg=await page.evaluate(i=>museum.thumbnail(i),i);
          fs.writeFileSync(path.join(root,'web/assets',key+'-thumb.jpg'),Buffer.from(jpeg.split(',')[1],'base64'));
        }
        await page.reload();await page.waitForFunction(()=>window.museum?.ready);await page.evaluate(()=>museum.snap(0));
        await page.waitForTimeout(850);await page.screenshot({path:path.join(out,'museum-desktop.jpg'),type:'jpeg',quality:90,fullPage:true});
      }else{
        const check=(x,m)=>{if(!x)throw Error(m);};
        await page.locator('#inspect').click();check(await page.evaluate(()=>museum.state().held),'grab');
        await page.keyboard.press('Escape');check(!await page.evaluate(()=>museum.state().held),'release');
        const p0=await page.evaluate(()=>museum.state().position);
        await page.keyboard.down('w');await sleep(160);await page.keyboard.up('w');
        check((await page.evaluate(()=>museum.state().position))[2]<p0[2],'walk');
        const before=await page.evaluate(()=>museum.state().position);const bounds=await page.locator('#view').boundingBox();
        await page.mouse.click(bounds.x+bounds.width*.86,bounds.y+bounds.height*.90);
        check((await page.evaluate(()=>museum.state().position)).some((x,i)=>Math.abs(x-before[i])>.1),'teleport');
        await page.locator('.room').nth(2).click();await page.waitForFunction(()=>museum.state().hall===2);
        await page.locator('#guide').click();check(await page.locator('#modal').isVisible(),'guide');
        await page.locator('#close').click();await page.locator('#lab').click();await page.locator('[data-tab=config]').click();
        const viaFlag=page.getByRole('checkbox',{name:'VIA 视野感知加载'});
        check(await viaFlag.isChecked()===(via==='1'),'VIA switch state');
        await page.locator('#base').click();await viaFlag.setChecked(via==='0');await page.locator('#apply').click();
        await page.waitForFunction(()=>window.museum?.ready);check(!await page.evaluate(()=>museum.cfg.instances),'apply preset');
        check(await page.evaluate(()=>museum.cfg.via&&museum.via.enabled)===(via==='0'),'apply VIA switch');
        await page.setViewportSize({width:375,height:812});check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'mobile width');
        console.log('PASS · 抓取 / 放回 / 键盘移动 / 地面传送 / 切厅 / 指南 / 优化开关 / 窄屏');
      }
      await context.close();return;
    }
    if(mode==='trace'){
      const {page,context,cdp}=await visit('preset=base',true);
      const chunks=[];cdp.on('Tracing.dataCollected',e=>chunks.push(...e.value));
      await cdp.send('Tracing.start',{categories:'devtools.timeline,v8,blink.user_timing,disabled-by-default-devtools.timeline'});
      await page.evaluate(()=>museum.begin(5));
      const done=new Promise(r=>cdp.once('Tracing.tracingComplete',r));await cdp.send('Tracing.end');await done;
      fs.writeFileSync(path.join(out,'chromium-trace.json.gz'),zlib.gzipSync(JSON.stringify({traceEvents:chunks})));
      await context.close();return;
    }
    // Rotate condition order between independent repetitions; each visit gets a new context.
    const names=(process.env.CASES||Object.keys(presets).join(',')).split(',');
    for(let rep=1;rep<=Number(process.env.REPS||3);rep++){
      const order=rep===2?[...names].reverse():rep===3?names.slice(4).concat(names.slice(0,4)):names;
      for(const name of order){
        const {page,context}=await visit(presets[name]+'&via=0',true);
        try{
          await page.evaluate(()=>museum.snap(0));
          if(rep===1&&['base','full'].includes(name)){
            for(let i=0;i<3;i++){
              await page.evaluate(i=>museum.snap(i),i);await page.locator('#view').screenshot({path:path.join(out,name+'-hall'+(i+1)+'.png')});
            }
            // Screenshots preload the galleries. Use a fresh context for the timed trial.
            await context.close();
            const fresh=await visit(presets[name]+'&via=0',true);try{await record(fresh.page,name,rep);}finally{await fresh.context.close();}
          }else await record(page,name,rep);
        }finally{await context.close();}
      }
    }
    async function record(page,name,rep){
      const seconds=Number(process.env.SECONDS_PER_RUN||24);
      const value=await page.evaluate(seconds=>museum.begin(seconds),seconds);
      if(await page.evaluate(()=>museum.errors.length)||value.textureEvents.length)throw Error('Runtime/texture fallback in '+name);
      value.condition=name;value.rep=rep;value.browser=browser.version();value.duration_s=seconds;
      const fname=name+'-'+rep+'.json.gz';fs.writeFileSync(path.join(out,fname),zlib.gzipSync(JSON.stringify(value)));console.log(fname,value.frames.length,value.summary.fps?.toFixed(1));
    }
  }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
