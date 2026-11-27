// Check the staged museum and the packed exhibition through their public controls.
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const {launchChromium}=require('./chromium.cjs');
const root=path.resolve(__dirname,'..'),out=process.env.EXHIBITION_SCREENSHOTS;
const must=(condition,description)=>{if(!condition)throw Error(description);};
const file=name=>fs.readFileSync(path.join(root,name));
const rooms=JSON.parse(file('web/assets/museum.json')).rooms;
function checkCollection(){
  must(file('web/assets/museum.json').equals(file('unity/Assets/Resources/museum.json')),'两端藏品清单');
  const entries=rooms.flatMap(r=>r.exhibits);
  must(rooms.length===3&&rooms.every(r=>r.exhibits.length===7),'每厅七件展品');
  for(const key of ['id','model','title','about','english'])
    must(new Set(entries.map(e=>e[key])).size===21,'每件展品有独立的 '+key);
  const hashes=new Set(),portraits=new Set();
  for(const [i,e] of entries.entries()){
    must(e.variant===i%7&&e.anchors.length===3&&e.labels.length===3&&e.notes.length===3,'三处观察点 '+e.id);
    let low=0;
    for(const level of ['lo','hi']){
      const mesh=e.model+'_'+level,buf=file('web/assets/'+mesh+'.bin');
      must(buf.equals(file('unity/Assets/Resources/'+mesh+'.bytes')),'两端模型一致 '+mesh);
      must(buf.toString('ascii',0,4)==='QMS1','模型头 '+mesh);
      const n=buf.readUInt32LE(4),indices=buf.readUInt32LE(8);
      must(buf.length===36+n*16+indices*2&&indices>0&&indices%3===0,'模型尺寸 '+mesh);
      const sha=createHash('sha256').update(buf).digest('hex');
      must(!hashes.has(sha),'重复网格 '+mesh);hashes.add(sha);
      if(level==='lo')low=indices;else must(indices>low,'高低模索引数 '+e.id);
    }
    portraits.add(createHash('sha256').update(file('web/assets/'+e.model+'-object.jpg')).digest('hex'));
  }
  must(portraits.size===21,'21 张不同的展品肖像');
  console.log('通过 21 个编号、21 张肖像、42 份独立网格及 Unity 资源一致性检查');
}
// Compare a rotation step in camera coordinates, independently of the object's starting pose.
function spinBetween(a,b){
  const [x,y,z,w]=a,[i,j,k,l]=b;
  return [-l*x+i*w-j*z+k*y,-l*y+i*z+j*w-k*x,-l*z-i*y+j*x+k*w,l*w+i*x+j*y+k*z];
}
async function checkHeldRotation(p,control){
  const state=()=>p.evaluate(()=>museum.state());
  if(control==='E')await p.keyboard.down('e');else await p.mouse.down({button:'right'});
  await p.mouse.move(720,350);
  const start=await state();
  async function checkAxis(x,y,axis){
    const before=await state();await p.mouse.move(x,y,{steps:12});const after=await state();
    const delta=spinBetween(before.heldOrientation,after.heldOrientation);
    must(Math.abs(delta[axis])>.16&&delta.slice(0,3).every((n,j)=>j===axis||Math.abs(n)<.04),'拖动绕指定轴翻转 '+axis);
    must(after.yaw===start.yaw&&after.pitch===start.pitch&&after.held,'翻转时视角稳定');
  }
  await checkAxis(794,350,1);await checkAxis(794,615,0);
  await p.keyboard.down('Shift');await checkAxis(714,615,2);await p.keyboard.up('Shift');
  if(control==='E')await p.keyboard.up('e');else await p.mouse.up({button:'right'});
  const released=await state(),pose=released.heldOrientation;
  await p.mouse.move(756,584,{steps:6});await p.waitForTimeout(65);
  if(released.walking)must((await state()).yaw!==released.yaw,'松开翻转键恢复自由环顾');
  must(JSON.stringify((await state()).heldOrientation)===JSON.stringify(pose),'松开 '+control+' 保留展品姿态');
}
async function checkFreeLook(p,offline){
  const state=()=>p.evaluate(()=>museum.state());
  if(offline)await p.locator('#walk').click();else await p.keyboard.press('f');
  await p.waitForFunction(()=>document.pointerLockElement?.id==='view'&&museum.state().walking);
  await p.locator('.aim-dot').waitFor({state:'visible'});
  const start=await state();
  await p.mouse.down();await p.mouse.up();must((await state()).held,'准星拿起展品');
  await checkHeldRotation(p,'右键');await checkHeldRotation(p,'E');
  await p.keyboard.down('r');await p.keyboard.down('r');await p.keyboard.up('r');
  await p.waitForFunction(()=>museum.state().hall===1);
  must(!(await state()).held&&(await state()).walking,'R 切厅时归位且保留第一人称');
  for(const next of [2,0]){await p.keyboard.press('r');await p.waitForFunction(i=>museum.ready&&museum.state().hall===i,next);}
  await p.mouse.down();await p.mouse.up();must((await state()).held,'切回星轨厅可再次抓取');
  await p.mouse.down();await p.mouse.up();must(!(await state()).held,'准星放回展品');
  // Playwright sends real mouse movement with no mouse buttons pressed.
  await p.mouse.move(720,350);const beforeTurn=await state();
  await p.mouse.move(792,326,{steps:5});
  await p.waitForFunction(({yaw,pitch})=>museum.state().yaw<yaw-.1&&museum.state().pitch>pitch+.03,beforeTurn);
  await p.keyboard.down('w');await p.waitForFunction(z=>Math.abs(museum.state().position[2]-z)>.05,start.position[2]);
  await p.keyboard.press('Escape');await p.waitForFunction(()=>!museum.state().walking&&!document.querySelector('.stage.walking'));
  const afterExit=await state();await p.mouse.move(635,314);await p.waitForTimeout(75);
  const idle=await state();await p.keyboard.up('w');
  must(idle.yaw===afterExit.yaw&&idle.pitch===afterExit.pitch&&idle.position[2]===afterExit.position[2],'退出后光标自由且停止行走');
  must(await p.locator('#study').isVisible()&&!(await p.locator('.aim-dot').isVisible()),'展签恢复');
  await p.locator('#home').click();
}
async function test(browser,offline,via){
  const ctx=await browser.newContext({offline,viewport:{width:1440,height:960},acceptDownloads:true});const p=await ctx.newPage();
  const problems=[],network=[];p.on('response',r=>{if(r.status()>=400)problems.push(r.status()+' '+r.url());});p.on('pageerror',e=>problems.push(String(e)));p.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url());});
  try{
    const slide=(selector,v)=>p.locator(selector).evaluate((el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));},v);
    const url=new URL(offline?pathToFileURL(path.join(root,'打开博物馆.html')):process.env.MUSEUM_URL||'http://127.0.0.1:8025/');
    url.searchParams.set('via',via);
    await p.goto(url.href);await p.waitForFunction(()=>window.museum?.ready);
    must(await p.evaluate(()=>museum.via.enabled)===(via==='1'),'VIA 开关');
    await checkFreeLook(p,offline);
    await p.locator('#inspect').click();await p.mouse.move(720,350);
    await checkHeldRotation(p,'右键');await checkHeldRotation(p,'E');await p.keyboard.press('r');await p.waitForFunction(()=>museum.state().hall===1&&!museum.state().held);
    await p.locator('#home').click();await p.waitForFunction(()=>museum.state().hall===0);
    const poster=p.waitForEvent('download');await p.locator('#sheet').click();
    const plate=await poster;must(plate.suggestedFilename()==='21件藏品一览.jpg'&&fs.readFileSync(await plate.path()).equals(file('web/assets/collection.jpg')),'下载全馆图录');
    await p.locator('#sound').click();await p.waitForFunction(()=>document.getElementById('sound').getAttribute('aria-pressed')==='true');
    await p.locator('#sound').click();await p.locator('#study').click();await p.getByRole('button',{name:'拆解',exact:true}).click();
    await p.keyboard.press('r');must((await p.evaluate(()=>museum.state().hall))===0,'观察台不会误切厅');
    must(await p.locator('#explodeControl').isVisible(),'分解间距');await slide('#spread',95);
    await p.locator('#studyCanvas').hover();await p.waitForTimeout(400);
    if(!offline&&out)await p.locator('#studio').screenshot({path:path.join(out,'mechanism-study.jpg'),quality:90});
    await p.locator('#features button').nth(1).click();must((await p.locator('#featureNote').innerText()).includes('经纬'),'局部说明');
    await p.getByRole('button',{name:'剖切',exact:true}).click();must(await p.locator('#slice').isVisible(),'剖切');
    await slide('#slice',-18);await p.getByRole('button',{name:'线框',exact:true}).click();
    const downloaded=p.waitForEvent('download');await p.locator('#photo').click();must((await downloaded).suggestedFilename()==='orrery-study.png','PNG 导出');
    await p.keyboard.press('Escape');await p.waitForFunction(()=>!document.querySelector('#studio').open);
    for(const [i,room] of rooms.entries()){
      await p.locator('.room').nth(i).click();
      await p.waitForFunction(i=>museum.ready&&museum.state().hall===i,i);
      must(await p.locator('.object-card').count()===7,'藏品目录数量');
      for(const e of room.exhibits){
        const card=p.locator('.object-card[data-id="'+e.id+'"]');
        await card.click();
        must(await p.locator('#item').innerText()===e.title&&await p.evaluate(()=>museum.state().object)===e.id,'选中展签 '+e.id);
        must(await card.locator('img').evaluate(img=>img.complete&&img.naturalWidth===320),'藏品照片 '+e.id);
        await p.locator('#study').click();await p.locator('#studio[open]').waitFor();
        must(await p.locator('#studyTitle').innerText()===e.title&&(await p.locator('#studyIndex').innerText()).includes(e.id),'观察台归属 '+e.id);
        must(await p.locator('#modes').getByRole('button',{name:'拆解',exact:true}).count()===(e.model==='orrery'?1:0),'展品专属模式 '+e.id);
        const labels=await p.locator('#pins button').evaluateAll(pins=>pins.map(b=>b.title));
        must(JSON.stringify(e.labels)===JSON.stringify(labels),'独立热点 '+e.id);
        for(let j=0;j<3;j++){
          await p.locator('#features button').nth(j).click();
          must(await p.locator('#featureNote').innerText()===e.notes[j],'局部细读 '+e.id);
        }
        if(e.id==='P-04'){
          const image=p.waitForEvent('download');await p.locator('#photo').click();
          must((await image).suggestedFilename()===e.model+'-study.png','侧展品导出');
        }
        if(e.variant===6){
          await p.locator('#nextPiece').click();
          await p.waitForFunction(title=>document.querySelector('#studio').open&&document.querySelector('#studyTitle').textContent===title,room.exhibits[0].title);
          await p.locator('#prevPiece').click();
          await p.waitForFunction(title=>document.querySelector('#studio').open&&document.querySelector('#studyTitle').textContent===title,e.title);
        }
        await p.locator('#endStudy').click();
      }
    }
    await p.locator('.room').nth(1).click();
    await p.waitForFunction(()=>museum.ready&&museum.state().object==='P-01');
    await p.locator('#view').evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    const view=await p.locator('#view').boundingBox();
    // From the hall entrance aim at the centre of the teapot belly in world space.
    const pot=rooms[1].exhibits[3],dx=pot.x-1.75,dy=pot.y+.50*pot.s-2.15,dz=pot.z-4.72;
    const x=Math.cos(.354)*dx-Math.sin(.354)*dz,z=Math.sin(.354)*dx+Math.cos(.354)*dz;
    const pitch=-.055,y=Math.cos(pitch)*dy+Math.sin(pitch)*z,depth=Math.sin(pitch)*dy-Math.cos(pitch)*z;
    const focal=view.height/(2*Math.tan(21*Math.PI/180));
    await p.mouse.click(view.x+view.width*.64+x*focal/depth,view.y+view.height*.5-y*focal/depth);
    must(await p.evaluate(()=>museum.state().object==='P-04'&&museum.state().held),'射线抓取侧把流云壶');
    await p.keyboard.press('Escape');must(!await p.evaluate(()=>museum.state().held),'放回侧把流云壶');
    await p.locator('#tour').click();await p.locator('#tourPause').click();must((await p.locator('#tourPause').innerText()).includes('继续'),'暂停漫游');
    await p.locator('#tourPause').click();await p.locator('#tourEnd').click();
    await p.locator('#lab').click();await p.waitForFunction(()=>document.getElementById('live-fps')?.textContent!=='—'&&Number(document.getElementById('live-fps')?.textContent)>0);
    await p.locator('[data-tab=image]').click();
    for(const i of [0,1,2]){await p.locator('[data-i="'+i+'"]').click();
      await p.waitForFunction(()=>['cmp-base','cmp-full'].every(k=>{const im=document.getElementById(k);return im.complete&&im.naturalWidth===960;}));}
    await slide('#wipe-range',31);must((await p.locator('.wipe').getAttribute('style')).includes('31%'),'画质分界线');
    await p.locator('#close').click();
    const run=await p.evaluate(()=>museum.begin(4));must(run.frames.length>0&&run.switches.length===2&&run.textureEvents.length===0,'固定路线与纹理');
    await p.locator('#home').click();await p.waitForFunction(()=>museum.state().hall===0);
    await p.setViewportSize({width:390,height:844});await p.waitForTimeout(200);
    must(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'窄屏宽度');
    if(!offline&&out)await p.screenshot({path:path.join(out,'museum-mobile.jpg'),quality:89,fullPage:true});
    must(!offline||network.length===0,'离线版请求了外部 HTTP 资源');
    must(problems.length===0&&!(await p.evaluate(()=>museum.errors.length||museum.textureEvents.length)),'运行时错误 '+problems.join(' / '));
    console.log(offline?'单文件断网':'HTTP 站点','via='+via,'通过 R 循环切厅、零鼠标按键的 E 三轴翻转、右键三轴翻转、松手保留姿态、第一人称免按键转向、准星抓取、退出恢复、21 件目录、63 个热点、翻件、侧展台抓取、拆解、剖切、PNG、三厅切换、漫游暂停、遥测、画质对照和固定路线检查');
  }finally{await ctx.close();}
}
(async()=>{
  checkCollection();
  if(out)fs.mkdirSync(out,{recursive:true});
  const browser=await launchChromium();
  try{for(const via of ['0','1'])for(const offline of [false,true])await test(browser,offline,via);}
  finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
