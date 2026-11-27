// Record real browser interaction. Set FFMPEG to a local H.264-capable FFmpeg executable.
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),cp=require('node:child_process');
const {chromium}=require(process.env.PLAYWRIGHT||'playwright-core');
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function main(){
 const root=path.resolve(__dirname,'..'),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'nocturne-film-'));
 const b=await chromium.launch({executablePath:process.env.EDGE||'/usr/bin/microsoft-edge',args:['--use-gl=angle','--use-angle=gl']});
 try{
  const p=await b.newPage({viewport:{width:1280,height:800},deviceScaleFactor:1});p.setDefaultTimeout(10000);
  await p.addInitScript(()=>{
    const connect=AudioNode.prototype.connect;
    AudioNode.prototype.connect=function(destination,...options){
      if(destination===this.context.destination){
        if(!window.recordedRoom){
          const stream=this.context.createMediaStreamDestination(),rec=new MediaRecorder(stream.stream,{mimeType:'audio/webm;codecs=opus'}),chunks=[];
          const finished=new Promise(resolve=>{rec.ondataavailable=e=>chunks.push(e.data);rec.onstop=()=>resolve(new Blob(chunks,{type:'audio/webm'}));});
          window.recordedRoom={stream,rec,start:Date.now()/1000,finished};rec.start();
        }
        connect.call(this,window.recordedRoom.stream);
      }
      return connect.call(this,destination,...options);
    };
  });
  await p.goto(process.env.MUSEUM_URL||'http://127.0.0.1:8025/');await p.waitForFunction(()=>window.museum?.ready);
  await p.evaluate(()=>museum.snap(0));await p.waitForTimeout(500);
  const session=await p.context().newCDPSession(p),timeline=[];let last=-1;
  session.on('Page.screencastFrame',({data,metadata,sessionId})=>{
   session.send('Page.screencastFrameAck',{sessionId}).catch(()=>{});
   if(metadata.timestamp-last<.035)return;
   const filename='f'+String(timeline.length).padStart(5,'0')+'.jpg';
   fs.writeFileSync(path.join(tmp,filename),Buffer.from(data,'base64'));timeline.push([filename,metadata.timestamp]);last=metadata.timestamp;
  });
  await session.send('Page.startScreencast',{format:'jpeg',quality:88,maxWidth:1280,maxHeight:800,everyNthFrame:1});
  async function slider(id,from,to,steps,delay){const handle=p.locator(id);
    for(let k=0;k<=steps;k++){await handle.evaluate((el,n)=>{el.value=n;el.dispatchEvent(new Event('input',{bubbles:true}));},Math.round(from+(to-from)*k/steps));await pause(delay);}}
  await p.locator('#sound').click();await p.waitForFunction(()=>!!window.recordedRoom);await pause(950);
  await p.mouse.move(620,320);await p.keyboard.press('f');await p.waitForFunction(()=>museum.state().walking);
  await p.mouse.down();await p.mouse.up();await p.waitForFunction(()=>museum.state().held);
  await p.keyboard.down('e');await p.mouse.move(737,430,{steps:36});await pause(400);
  await p.mouse.move(737,290,{steps:34});await p.keyboard.up('e');await pause(420);
  for(const next of [1,2,0]){await p.keyboard.press('r');await p.waitForFunction(i=>museum.state().hall===i,next);await pause(630);}
  await p.keyboard.down('w');await p.mouse.move(733,337,{steps:24});await pause(240);await p.keyboard.up('w');
  await p.mouse.move(571,302,{steps:32});await pause(320);await p.mouse.move(620,320,{steps:18});
  await p.keyboard.press('Escape');await p.waitForFunction(()=>!museum.state().walking);await pause(520);
  await p.locator('#study').click();await pause(1600);
  await p.getByRole('button',{name:'拆解',exact:true}).click();await slider('#spread',10,100,25,54);await pause(900);
  await p.locator('#features button').nth(1).click();await pause(1400);await p.getByRole('button',{name:'剖切',exact:true}).click();
  await slider('#slice',45,-22,18,45);await pause(750);await p.locator('#endStudy').click();
  await p.locator('.room').nth(1).click();await p.locator('.object-card[data-id="P-04"]').scrollIntoViewIfNeeded();await pause(1400);
  await p.locator('.object-card[data-id="P-04"]').click();await pause(1400);await p.locator('#study').click();await pause(1000);
  await p.locator('#features button').nth(1).click();await pause(1100);await p.getByRole('button',{name:'线框',exact:true}).click();await pause(1100);await p.locator('#nextPiece').click();
  await p.waitForFunction(()=>document.querySelector('#studio').open&&document.querySelector('#studyTitle').textContent==='双耳抱月扁壶');await pause(1350);await p.locator('#endStudy').click();
  await p.locator('.room').nth(2).click();await p.locator('.object-card[data-id="T-03"]').click();await pause(1150);await p.locator('#study').click();
  await p.locator('#features button').nth(1).click();await pause(1250);await p.locator('#endStudy').click();await p.locator('#tour').click();await pause(2000);await p.locator('#tourEnd').click();
  await p.locator('#lab').click();await pause(1800);await p.locator('[data-tab=image]').click();await pause(450);
  await slider('#wipe-range',17,86,24,45);await pause(850);await p.locator('#close').click();await p.locator('#home').click();await pause(1300);
  await session.send('Page.stopScreencast');if(timeline.length<90)throw Error('Insufficient captured frames');
  const list=[];timeline.forEach(([file,time],i)=>{list.push("file '"+file+"'");list.push('duration '+String(i+1<timeline.length?Math.max(.015,timeline[i+1][1]-time):.6));});
  list.push("file '"+timeline.at(-1)[0]+"'");fs.writeFileSync(path.join(tmp,'frames.txt'),list.join('\n'));
  const audio=await p.evaluate(async()=>{const r=window.recordedRoom;r.rec.stop();const blob=await r.finished;
    const data=await new Promise(resolve=>{const fr=new FileReader();fr.onload=()=>resolve(fr.result.split(',')[1]);fr.readAsDataURL(blob);});
    return {data,start:r.start};});
  fs.writeFileSync(path.join(tmp,'sound.webm'),Buffer.from(audio.data,'base64'));
  const offset=Math.max(0,audio.start-timeline[0][1]);
  const target=path.join(root,'夜航藏室-实机演示.mp4');
  cp.execFileSync(process.env.FFMPEG||'ffmpeg',['-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',path.join(tmp,'frames.txt'),'-itsoffset',String(offset),'-i',path.join(tmp,'sound.webm'),'-map','0:v','-map','1:a','-c:a','aac','-b:a','96k','-af','volume=12dB,apad','-shortest','-vf','fps=24,format=yuv420p','-c:v','libx264','-threads','3','-preset','fast','-crf','19','-movflags','+faststart',target]);
  console.log(timeline.length,'frames recorded',target);
 }finally{await b.close();fs.rmSync(tmp,{recursive:true,force:true});}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
