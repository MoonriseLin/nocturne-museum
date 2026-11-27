// Capture unoccluded canvases and inventory the observed GPU texture storage format.
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT||'playwright-core');
const out=path.resolve(__dirname,'../results'),base=process.env.MUSEUM_URL||'http://127.0.0.1:8025/';
(async()=>{
 const b=await chromium.launch({executablePath:process.env.EDGE||process.env.CHROME||'/usr/bin/microsoft-edge',args:['--use-gl=angle','--use-angle=gl']});
 try{
  const records={};
  for(const preset of ['base','full']){
   const page=await b.newPage({viewport:{width:1440,height:960},deviceScaleFactor:1});
   await page.addInitScript(()=>{
    window.observedTextures=[];
    const proto=WebGL2RenderingContext.prototype,old=proto.texStorage2D;
    proto.texStorage2D=function(target,levels,format,width,height){
      if(width===512&&height===512)window.observedTextures.push({format:'0x'+format.toString(16),levels,width,height});
      return old.apply(this,arguments);
    };
   });
   await page.goto(base+'?bench=1&preset='+(preset==='base'?'base':'opt'));await page.waitForFunction(()=>window.museum?.ready);
   await page.addStyleTag({content:'.stage{position:fixed!important;left:0;top:0;z-index:30}.stage-top,.stage-bottom,.hero-copy,.stage:after,#message{display:none!important}'});
   for(let i=0;i<3;i++){await page.evaluate(i=>museum.snap(i),i);await page.waitForTimeout(100);
    await page.screenshot({path:path.join(out,'../web/assets/compare-'+i+'-'+preset+'.jpg'),type:'jpeg',quality:94,clip:{x:0,y:0,width:960,height:540}});
    await page.screenshot({path:path.join(out,preset+'-hall'+(i+1)+'.png'),clip:{x:0,y:0,width:960,height:540},animations:'disabled'});}
   records[preset]=await page.evaluate(()=>({storage:observedTextures,assetBytes:performance.getEntriesByType('resource')
     .filter(e=>/\/assets\/(orrery|porcelain|tidal)\.(png|ktx2)$/.test(e.name)).map(e=>({name:e.name.split('/').at(-1),bytes:e.encodedBodySize})),gpu:museum.environment.gpu}));
   await page.close();
  }
  fs.writeFileSync(path.join(out,'texture-audit.json'),JSON.stringify(records,null,2));
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
