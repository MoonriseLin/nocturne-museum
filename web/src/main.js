import * as T from 'three';
import {GalleryStore} from './gallery.js';
import {lighting,studioEnvironment} from './light.js';
import {settings,GpuTimer,route,summarize} from './metrics.js';
import {createVisit,rankExhibits,submitVisit} from './via.js';
const $=id=>document.getElementById(id), cfg=settings(), query=new URLSearchParams(location.search);
const app=window.museum={cfg,errors:[],switches:[],ready:false,last:null};
const views={
  default:{rig:[1.75,0,4.72],height:2.15,yaw:.354,pitch:-.055,fov:42},
  narrow:{rig:[2.8,0,5.2],height:2.15,yaw:-1.17,pitch:-.28,fov:42},
  wide:{rig:[0,0,8.4],height:2.6,yaw:0,pitch:-.12,fov:68}
};
function entranceView(){
  const requested=query.get('view');
  if(Object.hasOwn(views,requested))return {name:requested,...views[requested]};
  // Custom eye position in metres, yaw/pitch in radians, vertical FOV in degrees.
  if(requested==='custom'){
    const spec=(query.get('camera')??'').split(',');
    if(spec.length===6&&spec.every(value=>value.trim()!==''&&Number.isFinite(Number(value)))){
      const [x,height,z,yaw,pitch,fov]=spec.map(Number);
      if(height>0&&Math.abs(pitch)<=Math.PI/2&&fov>0&&fov<180)
        return {name:'custom',rig:[x,0,z],height,yaw,pitch,fov};
    }
  }
  return {name:'default',...views.default};
}
const entrance=entranceView(),viewName=entrance.name,hallParam=query.get('hall');
const initialHall=/^[012]$/.test(hallParam)?Number(hallParam):0;
app.via={enabled:cfg.via,viewPreset:viewName,halls:{},visits:[]};
let noticeTimer;
function notice(text,ms=1500){clearTimeout(noticeTimer);$('message').textContent=text;if(ms)noticeTimer=setTimeout(()=>$('message').textContent='',ms);}
function fail(err){console.error(err);app.errors.push(String(err));notice('加载失败 · '+err.message,0);}
async function start(){
  const boundsURL='./assets/via-bounds.json';
  const readBounds=fetch(window.museumFile?.(boundsURL)??boundsURL).then(response=>{
    if(!response.ok)throw Error('无法读取 VIA 包围盒');
    return response.json();
  });
  const readManifest=fetch('./assets/museum.json').then(response=>{
    if(!response.ok)throw Error('无法读取展厅目录');
    return response.json();
  });
  const [data,bounds]=await Promise.all([readManifest,readBounds]),canvas=$('view');
  const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance'});
  renderer.setPixelRatio(query.has('bench')?1:Math.min(devicePixelRatio,1.6));
  renderer.xr.enabled=true;renderer.outputColorSpace=T.SRGBColorSpace;renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=.98;
  const scene=new T.Scene(),rig=new T.Group(),cam=new T.PerspectiveCamera(42,1,.04,80);
  rig.add(cam);scene.add(rig);lighting(scene,renderer);const store=new GalleryStore(renderer,data,cfg);
  const gl=renderer.getContext(), gpu=new GpuTimer(gl), debug=gl.getExtension('WEBGL_debug_renderer_info');
  app.environment={ua:navigator.userAgent,gpu:debug?gl.getParameter(debug.UNMASKED_RENDERER_WEBGL):null,timer:!!gpu.ext,webgl2:gl instanceof WebGL2RenderingContext};
  app.textureEvents=store.events;
  let yaw=0,pitch=0,hall=-1,destination=-1,loaded=null,ticket=0,held=null,selected=0,spoken=false;
  let prev=0,fpsTime=0,fpsFrames=0,run=null,finishing=false,lastPulse=-1,pendingInputs=[];
  const keys=new Set(),v=new T.Vector3(),ray=new T.Raycaster(),pointer=new T.Vector2(),forward=new T.Vector3();
  let acoustics=null;
  const events=app.switches;
  let pendingPresent=null, pendingVisit=null;
  const stage=canvas.parentElement;
  $('sheet').onclick=()=>{if(window.museumFile)$('sheet').href=window.museumFile('./assets/collection.jpg');};
  let quiet=false,guideTour=null,studioModule=null;
  function size(){
    if(renderer.xr.isPresenting)return;const w=canvas.clientWidth,h=canvas.clientHeight;
    renderer.setSize(w,h,false);cam.clearViewOffset();cam.aspect=w/h;
    cam.fov=innerWidth<=620&&!query.has('bench')&&!quiet&&viewName==='default'?59:entrance.fov;
    if(!query.has('bench')&&!quiet){
      const mobile=window.innerWidth<=620;
      cam.setViewOffset(w,h,mobile?0:-w*.14,mobile?h*.16:0,w,h);
    }
    cam.updateProjectionMatrix();
  }
  function showLabel(show){quiet=!show;stage.classList.toggle('quiet',quiet);$('labeltoggle').setAttribute('aria-pressed',String(show));
    $('labeltoggle').textContent=show?'收起展签':'展开展签';size();}
  $('labeltoggle').onclick=()=>showLabel(quiet);
  if(query.has('bench')){stage.style.width='960px';stage.style.height='540px';}
  new ResizeObserver(size).observe(canvas);size();
  function view(){
    rig.position.fromArray(entrance.rig);cam.position.set(0,entrance.height,0);
    yaw=entrance.yaw;pitch=entrance.pitch;cam.rotation.set(pitch,yaw,0,'YXZ');
    cam.updateWorldMatrix(true,false);
  }
  view();
  const rankCamera=new T.PerspectiveCamera();
  function classifyEntrance(i, reset){
    // Use the intended entrance pose without moving the displayed room while it is loading.
    rankCamera.copy(cam,false);
    if(reset){
      rankCamera.position.fromArray(entrance.rig);rankCamera.position.y+=entrance.height;
      rankCamera.rotation.set(entrance.pitch,entrance.yaw,0,'YXZ');
    }else{
      cam.getWorldPosition(rankCamera.position);cam.getWorldQuaternion(rankCamera.quaternion);
    }
    const room=data.rooms[i];
    return {ranking:rankExhibits(room,rankCamera,bounds.rooms[room.key]),
      camera:{position:rankCamera.position.toArray(),yaw:rankCamera.rotation.y,pitch:rankCamera.rotation.x,
        fov:rankCamera.fov,aspect:rankCamera.aspect}};
  }
  function loadRoom(i){
    return store.load(i,cfg.via?classifyEntrance(i,true).ranking:null);
  }
  const cards=data.rooms.map((r,i)=>{
    const b=document.createElement('button');b.className='room';b.innerHTML='<img alt=""><div><small class="room-tag">GALLERY 0'+(i+1)+'</small><strong>'+r.name+'</strong><span class="subtitle">'+r.en+'</span></div><span class="arrow">↗</span>';
    const thumb='./assets/'+r.key+'-thumb.jpg';b.querySelector('img').src=window.museumFile?.(thumb)??thumb;
    b.onclick=()=>{endTour();showLabel(true);change(i).catch(fail);if(stage.getBoundingClientRect().top<-30)stage.scrollIntoView({block:'start',behavior:'smooth'});};$('rooms').append(b);return b;
  });
  function endTour(){guideTour=null;stage.querySelector('.tour-controls').hidden=true;$('tour').innerHTML='自动漫游 <span>▷</span>';}
  $('tour').onclick=()=>{if(!loaded)return;release();showLabel(false);guideTour={time:hall*8,paused:false};
    stage.querySelector('.tour-controls').hidden=false;$('tourPause').textContent='暂停';};
  $('tourEnd').onclick=()=>{endTour();showLabel(true);feature(selected);};
  $('tourPause').onclick=()=>{if(!guideTour)return;guideTour.paused=!guideTour.paused;$('tourPause').textContent=guideTour.paused?'继续':'暂停';};
  async function studySelected(){if(!loaded)return;
    try{endTour();release();const id=ticket,n=selected,g=loaded,e=g.exhibits[n];await g.complete;studioModule??=await import('./studio.js');
      if(id===ticket&&n===selected)await studioModule.openStudio(e.base,e,g.lowModels[e.base.variant],()=>id===ticket&&n===selected);}catch(e){notice('观察台打开失败 · '+e.message);}
  }
  $('study').onclick=studySelected;
  function browsePiece(step){
    const dialog=$('studio');
    if(!dialog.open||!loaded)return;
    const next=(selected+step+loaded.exhibits.length)%loaded.exhibits.length;
    dialog.addEventListener('close',()=>{
      stopVoice();select(next);feature(next);studySelected();
    },{once:true});
    dialog.close();
  }
  $('prevPiece').onclick=()=>browsePiece(-1);
  $('nextPiece').onclick=()=>browsePiece(1);
  const sring=new T.RingGeometry(.19,.21,36);sring.rotateX(-Math.PI/2);
  const smat=new T.MeshBasicMaterial({color:0xf9c367,side:T.DoubleSide,transparent:true,opacity:.9,depthWrite:false});
  function effectNode(){const o=new T.Mesh(sring,smat);o.visible=false;scene.add(o);return {o,end:0};}
  const effects=cfg.pool?Array.from({length:8},effectNode):[];
  function effect(pos){const t=performance.now();const slot=cfg.pool?(effects.find(s=>!s.o.visible)||effects[0]):effectNode();
    if(!cfg.pool)effects.push(slot);slot.o.position.copy(pos);slot.o.position.y+=.02;slot.o.visible=true;slot.end=t+420;}
  function effectFrame(now){for(let i=effects.length-1;i>=0;i--){const e=effects[i];if(!e.o.visible)continue;
    if(now>=e.end){e.o.visible=false;if(!cfg.pool){scene.remove(e.o);effects.splice(i,1);}}else e.o.scale.setScalar(1+(420-e.end+now)/320);}}
  function feature(n){
    const e=loaded.exhibits[n].base;
    if(n===0){view();return;}
    const offsetX=e.x<0?1.42:-1.42,offsetZ=1.93;
    rig.position.set(e.x+offsetX,0,e.z+offsetZ);cam.position.set(0,e.y+.72,0);
    yaw=Math.atan2(offsetX,offsetZ);pitch=-.10;cam.rotation.set(pitch,yaw,0,'YXZ');
  }
  function select(n){
    const e=loaded.exhibits[n].base;selected=n;
    $('location').textContent=data.rooms[hall].name+'　／　'+e.id;
    $('item').textContent=e.title;$('ename').textContent=e.english;$('about').textContent=e.about;
    Array.from($('objects').children).forEach((b,j)=>b.setAttribute('aria-pressed',String(j===n)));
  }
  function info(){
    const r=data.rooms[hall];$('object-list-title').textContent=r.name+'藏品';$('objects').replaceChildren();
    r.exhibits.forEach((e,n)=>{
      const b=document.createElement('button'),image=new Image(),name=document.createElement('strong'),id=document.createElement('small');
      const path='./assets/'+e.model+'-object.jpg';image.alt='';image.src=window.museumFile?.(path)??path;
      b.className='object-card';b.dataset.id=e.id;name.textContent=e.title;id.textContent=e.id;b.append(image,id,name);
      b.onclick=()=>{if(run)return;endTour();release();stopVoice();select(n);showLabel(true);feature(n);
        stage.scrollIntoView({block:'start',behavior:'smooth'});};$('objects').append(b);
    });
    select(selected);$('count').textContent='0'+(hall+1)+' / 03';
    cards.forEach((b,i)=>{b.classList.toggle('active',i===hall);b.setAttribute('aria-pressed',String(i===hall));});
  }
  function stopVoice(){window.speechSynthesis?.cancel();spoken=false;$('audio').textContent='▷　语音展签';}
  function release(){if(!held)return;const {e,parent}=held;parent.add(e.holder);e.holder.position.set(e.base.x,e.base.y,e.base.z);e.holder.scale.setScalar(e.base.s);e.holder.rotation.set(0,e.base.rot,0);held=null;keys.delete('KeyE');$('inspect').innerHTML='拿起展品 <span>↗</span>';}
  // Held meshes are children of the camera. Keep their visual centre fixed in camera space.
  const localCenter=new T.Vector3(),gripCenter=new T.Vector3(),gripOffset=new T.Vector3();
  const spinAxis=new T.Vector3(),spinStep=new T.Quaternion();
  function takeRotationControl(){
    if(held.manual)return;
    const mesh=held.e.lo.geometry,holder=held.e.holder;
    if(!mesh.boundingBox)mesh.computeBoundingBox();
    mesh.boundingBox.getCenter(localCenter).multiply(holder.scale);
    gripCenter.copy(localCenter).applyQuaternion(holder.quaternion).add(holder.position);
    held.manual=true;
  }
  function rotateHeld(dx,dy,roll=false){
    takeRotationControl();
    if(roll)spinAxis.set(0,0,-dx);else spinAxis.set(dy,dx,0);
    const distance=spinAxis.length();
    if(!distance)return;
    const holder=held.e.holder;
    spinStep.setFromAxisAngle(spinAxis.divideScalar(distance),distance*.012);
    holder.quaternion.premultiply(spinStep).normalize();
    holder.position.copy(gripCenter).sub(gripOffset.copy(localCenter).applyQuaternion(holder.quaternion));
  }
  function togglePick(index=0,anchor=cam){
    if(!loaded)return;
    if(held){effect(held.e.holder.getWorldPosition(v));release();return;}
    const e=loaded.exhibits[index];if(!e.loReady)return;
    if(index!==selected){stopVoice();select(index);if(!renderer.xr.isPresenting&&!walking())showLabel(true);}
    held={e,parent:e.holder.parent,manual:false};effect(e.holder.position);
    anchor.add(e.holder);e.holder.position.set(0,anchor===cam?-.48:-.16,anchor===cam?-1.45:-.43);
    e.holder.scale.setScalar(anchor===cam?.52:.19);e.holder.rotation.set(0,e.base.rot,0);
    $('inspect').innerHTML='放回展品 <span>↙</span>';
  }
  async function change(i,reset=true){
    if(i<0||i>=cards.length)return;
    if(loaded&&i===hall&&destination===i){if(reset){release();if(selected!==0){stopVoice();select(0);}view();}return loaded;}
    const stamp=performance.now(),id=++ticket;destination=i;
    const {ranking,camera}=classifyEntrance(i,reset);
    let next;
    try{next=await store.load(i,ranking);}catch(error){if(id===ticket)destination=hall;throw error;}
    if(id!==ticket)return;
    release();stopVoice();if(loaded)scene.remove(loaded.group);loaded=next;hall=i;selected=0;app.ready=false;
    scene.add(next.group);if(reset)view();info();acoustics?.enter(i);
    const record={hall:i,request:stamp,interactive_ms:null,detail_ms:null};events.push(record);pendingPresent=record;
    pendingVisit=createVisit(i,data.rooms[i].key,ranking,stamp,camera);
    app.via.halls[i]=pendingVisit;app.via.visits.push(pendingVisit);
    next.complete.catch(error=>{if(id===ticket){destination=-1;fail(error);}});
    $('message').textContent='';return next;
  }
  function transition(i,reset=true){if(i>=0&&i<cards.length&&destination!==i)change(i,reset).catch(fail);}
  function prefetch(i){
    if(cfg.lazy&&cfg.prefetch&&i>=0&&i<3&&!store.cache.has(i)&&(!cfg.via||loaded.assetsReady))
      loadRoom(i).then(r=>r.complete).catch(fail);
  }
  function move(dx,dz){rig.position.x=T.MathUtils.clamp(rig.position.x+dx,-7.25,7.25);rig.position.z=T.MathUtils.clamp(rig.position.z+dz,-8.6,8.6);
    // Project onto the edge of a plinth when a walking step reaches its footprint.
    for(const e of loaded.exhibits){const radius=e===loaded.exhibits[0]?1.72:.66;
      const sx=rig.position.x-e.base.x,sz=rig.position.z-e.base.z,len=Math.hypot(sx,sz);
      if(len<radius){rig.position.x=e.base.x+(len?sx/len:1)*radius;rig.position.z=e.base.z+(len?sz/len:0)*radius;}}
    if(rig.position.z<-3.5)prefetch(hall+1);if(rig.position.z>7.7)prefetch(hall-1);
    if(Math.abs(rig.position.x)<2){if(rig.position.z<-8.2)transition(hall+1);if(rig.position.z>8.2)transition(hall-1);}}
  function classifyHit(){
    const intersections=ray.intersectObjects(loaded.group.children,true);
    for(const h of intersections){
      if(!h.object.visible)continue;
      const index=loaded.exhibits.findIndex(e=>e.lod.children.includes(h.object));
      if(index>=0)return {index};
      if(h.object.userData.surface==='floor'||h.object.userData.surface==='joint')return {floor:h.point};
      return null;
    }
    return null;
  }
  function hit(){if(!loaded)return;
    if(held){togglePick();return;}
    const target=classifyHit();if(!target)return;
    if(target.index!==undefined){togglePick(target.index,activeController||cam);return;}
    const floor=target.floor;if(Math.abs(floor.x)<7.6&&Math.abs(floor.z)<8.8){effect(floor);move(floor.x-rig.position.x,floor.z-rig.position.z);}
  }
  let activeController=null;
  [0,1].forEach(i=>{const c=renderer.xr.getController(i);const line=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(),new T.Vector3(0,0,-1.8)]),new T.LineBasicMaterial({color:0xe4bf80}));
    c.add(line);rig.add(c);c.addEventListener('select',()=>{if(!renderer.xr.isPresenting)return;c.getWorldPosition(ray.ray.origin);c.getWorldDirection(ray.ray.direction).negate();activeController=c;hit();activeController=null;});});
  $('inspect').onclick=e=>{pendingInputs.push(e.timeStamp);togglePick(selected);};
  $('sound').onclick=async()=>{try{if(!acoustics){const {RoomSound}=await import('./sound.js');acoustics=new RoomSound();}const on=await acoustics.toggle(Math.max(0,hall));
    $('sound').textContent=on?'关闭声场':'开启声场';$('sound').setAttribute('aria-pressed',String(on));}catch{notice('浏览器未允许音频播放');}};
  $('audio').onclick=()=>{if(spoken){stopVoice();return;}if(!loaded)return;if(!window.speechSynthesis){notice('当前浏览器不支持语音合成');return;}
    const voices=speechSynthesis.getVoices(),voice=voices.find(v=>/^zh/i.test(v.lang));if(voices.length&&!voice){notice('未安装中文语音，文字展签见右侧');return;}
    const u=new SpeechSynthesisUtterance(loaded.exhibits[selected].base.title+'。'+loaded.exhibits[selected].base.about);u.lang='zh-CN';if(voice)u.voice=voice;spoken=true;$('audio').textContent='□　停止朗读';u.onend=stopVoice;u.onerror=()=>{stopVoice();notice('朗读不可用，请阅读文字展签');};speechSynthesis.speak(u);};
  let drag=null,lastHover=0,restoreLabel=true;
  const walking=()=>document.pointerLockElement===canvas;
  function exitWalk(){if(walking())document.exitPointerLock();}
  function lockError(){notice('未能进入第一人称，请回到展厅后再按 F。',3000);}
  async function enterWalk(){
    if(!loaded||run||finishing||renderer.xr.isPresenting||$('studio').open||$('modal').open)return;
    if(!canvas.requestPointerLock){notice('当前浏览器仅支持拖动环顾。',3000);return;}
    try{await canvas.requestPointerLock();}catch{lockError();}
  }
  $('walk').onclick=enterWalk;
  document.addEventListener('pointerlockerror',lockError);
  document.addEventListener('pointerlockchange',()=>{
    if(walking()){
      endTour();restoreLabel=!quiet;showLabel(false);drag=null;keys.clear();
      stage.classList.add('walking');stage.scrollIntoView({block:'center',behavior:'instant'});
      canvas.focus({preventScroll:true});
    }else if(stage.classList.contains('walking')){
      stage.classList.remove('walking');keys.clear();drag=null;release();showLabel(restoreLabel);
    }
  });
  function turn(dx,dy,sensitivity){
    yaw-=dx*sensitivity;pitch=T.MathUtils.clamp(pitch-dy*sensitivity,-1.25,1.25);
    cam.rotation.set(pitch,yaw,0,'YXZ');
  }
  document.addEventListener('mousemove',e=>{
    if(!walking())return;
    if(held&&(keys.has('KeyE')||(e.buttons&2)))rotateHeld(e.movementX,e.movementY,e.shiftKey);
    else turn(e.movementX,e.movementY,.0024);
  });
  canvas.addEventListener('contextmenu',e=>{if(held||walking())e.preventDefault();});
  canvas.addEventListener('wheel',e=>{if(walking())e.preventDefault();},{passive:false});
  function aimAtPointer(e){
    const b=canvas.getBoundingClientRect();pointer.set((e.clientX-b.left)/b.width*2-1,1-(e.clientY-b.top)/b.height*2);ray.setFromCamera(pointer,cam);
  }
  canvas.onpointerdown=e=>{
    if(run)return;
    if(e.button===2&&held){
      takeRotationControl();
      if(!walking()){
        canvas.setPointerCapture(e.pointerId);drag={button:2,x:e.clientX,y:e.clientY,d:0};
      }
      return;
    }
    if(e.button!==0)return;
    if(walking()){
      cam.updateWorldMatrix(true,false);ray.setFromCamera(pointer.set(0,0),cam);
      pendingInputs.push(e.timeStamp);hit();return;
    }
    endTour();canvas.focus();canvas.setPointerCapture(e.pointerId);drag={button:0,x:e.clientX,y:e.clientY,d:0};
  };
  canvas.onpointermove=e=>{
    if(walking()||run)return;
    if(!drag){
      if(held&&keys.has('KeyE')&&e.pointerType==='mouse'){
        rotateHeld(e.movementX,e.movementY,e.shiftKey);return;
      }
      if(loaded&&performance.now()-lastHover>90){lastHover=performance.now();aimAtPointer(e);const target=classifyHit();
        canvas.style.cursor=held?'grab':target?.index!==undefined?'pointer':target?.floor?'crosshair':'grab';}
      return;
    }
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;drag.d+=Math.abs(dx)+Math.abs(dy);drag.x=e.clientX;drag.y=e.clientY;
    if(drag.button===2){
      if(held&&(keys.has('KeyE')||(e.buttons&2)))rotateHeld(dx,dy,e.shiftKey);
      return;
    }
    if(drag.d>6&&!quiet&&!held)showLabel(false);
    if(held)rotateHeld(dx,dy);else turn(dx,dy,.004);
  };
  canvas.onlostpointercapture=canvas.onpointercancel=()=>drag=null;
  canvas.onpointerup=e=>{if(e.button===0&&drag?.button===0&&drag.d<5){aimAtPointer(e);pendingInputs.push(e.timeStamp);hit();}drag=null;};
  window.addEventListener('keydown',e=>{
    if($('modal').open||$('studio').open||renderer.xr.isPresenting||run||e.ctrlKey||e.altKey||e.metaKey)return;
    if(e.code==='KeyE'&&held){
      e.preventDefault();
      if(!e.repeat){keys.add('KeyE');takeRotationControl();}
      return;
    }
    if(e.code==='KeyR'&&loaded){
      e.preventDefault();
      if(!e.repeat){
        if(guideTour){endTour();showLabel(true);}
        release();drag=null;
        const next=(destination+1)%cards.length;
        change(next).then(room=>{if(room&&hall===next)notice(data.rooms[next].name);}).catch(fail);
      }
      return;
    }
    if(e.code==='KeyF'){e.preventDefault();if(!e.repeat){if(walking())exitWalk();else enterWalk();}return;}
    if(walking()&&(e.key==='Escape'||e.key==='Tab')){exitWalk();return;}
    if(e.key==='Escape')release();
    const key=e.key.toLowerCase();
    if(['w','a','s','d','arrowup','arrowdown','arrowleft','arrowright'].includes(key)){endTour();if(!quiet)showLabel(false);e.preventDefault();keys.add(key);}
  });
  window.addEventListener('keyup',e=>{
    if(e.code==='KeyE')keys.delete('KeyE');
    else keys.delete(e.key.toLowerCase());
  });
  window.addEventListener('blur',()=>{keys.clear();drag=null;exitWalk();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden){keys.clear();exitWalk();}});
  $('full').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await canvas.parentElement.requestFullscreen();}catch{notice('浏览器未允许全屏');}};
  app.change=change;app.state=()=>({hall,object:loaded?.exhibits[selected].base.id,held:!!held,heldOrientation:held?.e.holder.quaternion.toArray(),position:rig.position.toArray(),yaw,pitch,walking:walking(),cache:[...store.cache.keys()],effects:effects.length,errors:app.errors});
  app.begin=async(duration=24)=>{
    if(run||finishing)throw Error('采样进行中');exitWalk();endTour();if(acoustics?.enabled){acoustics.stop();$('sound').textContent='开启声场';$('sound').setAttribute('aria-pressed','false');}await change(0);await loaded.complete;const t=performance.now();
    run={start:t,duration,rows:[],eventStart:events.length};pendingInputs=[];lastPulse=-1;prev=0;app.last=null;
    return new Promise(resolve=>{run.resolve=resolve;});
  };
  function frame(now){
    if(!loaded)return;
    if($('studio').open){prev=0;fpsTime=now;fpsFrames=0;return;}
    const start=performance.now(),dt=prev?now-prev:0;prev=now;
    const speed=2.5*Math.min(dt/1000,.08);
    if(run){
      const t=(start-run.start)/1000,logical=Math.min(23.999,24*t/run.duration),p=route(logical);
      rig.position.set(p.x,0,p.z);yaw=p.yaw;pitch=p.pitch;
      if(p.hall!==destination){cam.rotation.set(pitch,yaw,0,'YXZ');transition(p.hall,false);}
      if(logical%8>5)prefetch(p.hall+1);
      const pulse=Math.floor(logical*2);if(pulse!==lastPulse){lastPulse=pulse;$('inspect').click();}
    }else if(guideTour){
      if(!guideTour.paused)guideTour.time+=Math.min(dt,100)/1000;
      if(guideTour.time>=24){endTour();showLabel(true);feature(selected);}
      else{const t=guideTour.time,room=Math.floor(t/8),u=t%8;
        const angle=-.52+u*.145,dist=4.65+.56*Math.cos(u*.62);
        rig.position.set(dist*Math.sin(angle),0,dist*Math.cos(angle));yaw=angle;pitch=-.065+.023*Math.sin(u*.6);
        if(room!==destination){cam.rotation.set(pitch,yaw,0,'YXZ');transition(room,false);}
        if(u>5)prefetch(room+1);
        $('tourTime').textContent=data.rooms[room].name+' · '+Math.floor(t)+' / 24 s';}
    }else{
      const dz=Number(keys.has('s')||keys.has('arrowdown'))-Number(keys.has('w')||keys.has('arrowup'));
      const dx=Number(keys.has('d')||keys.has('arrowright'))-Number(keys.has('a')||keys.has('arrowleft'));
      if(dx||dz){const l=speed/Math.hypot(dx,dz);move((Math.cos(yaw)*dx+Math.sin(yaw)*dz)*l,(-Math.sin(yaw)*dx+Math.cos(yaw)*dz)*l);}
    }
    // Direction is also used to ease the rotation of an inspected exhibit.
    const axis=cfg.reuse?forward:new T.Vector3();axis.set(0,1,0);
    if(held&&!held.manual)held.e.holder.rotateOnAxis(axis,Math.min(dt,50)*.00012);
    if(!renderer.xr.isPresenting)cam.rotation.set(pitch,yaw,0,'YXZ');
    effectFrame(start);
    const row={t:start,dt,cpu:0,gpu:null,draws:0,tris:0,heap:null,inputs:[]};
    gpu.begin(row);renderer.render(scene,cam);gpu.end();
    const end=performance.now();row.cpu=end-start;row.draws=renderer.info.render.calls;row.tris=renderer.info.render.triangles;
    if(pendingInputs.length){row.inputs=pendingInputs.map(t=>end-t);pendingInputs=[];}
    row.heap=performance.memory?.usedJSHeapSize??null;
    if(pendingVisit){
      submitVisit(pendingVisit,loaded,end);
      if(pendingVisit.hall_complete_ms!==null)pendingVisit=null;
    }
    if(loaded.exhibits[0].loReady&&!app.ready){app.ready=true;app.first??=end;$('walk').disabled=false;}
    if(pendingPresent){
      const p=pendingPresent;
      if(app.ready)p.interactive_ms??=end-p.request;
      if(loaded.assetsReady){p.detail_ms=end-p.request;pendingPresent=null;}
    }
    if(run&&dt>0)run.rows.push(row);
    app.monitor?.(row);
    if(run&&(end-run.start)/1000>=run.duration){
      const done=run;run=null;finishing=true;release();setTimeout(()=>{
        const value={environment:app.environment,flags:cfg,first_ms:app.first,switches:events.slice(done.eventStart),textureEvents:store.events,
          width:canvas.width,height:canvas.height,frames:done.rows,summary:summarize(done.rows)};
        app.last=value;finishing=false;done.resolve(value);
      },300);
    }
    fpsFrames++;if(now-fpsTime>500){$('fps').textContent=String(Math.round(fpsFrames*1000/(now-fpsTime)));fpsFrames=0;fpsTime=now;}
  }
  app.snap=async i=>{await change(i);await loaded.complete;release();view();return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));};
  app.portraits=async i=>{
    const g=await loadRoom(i);await g.complete;
    const r=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});r.setSize(320,240);r.toneMapping=T.ACESFilmicToneMapping;
    const s=new T.Scene(),env=studioEnvironment(r,s);s.background=new T.Color(['#253338','#485453','#364542'][i]);
    s.add(new T.HemisphereLight(0xfff4e4,0x6b7778,1.10));const lamp=new T.DirectionalLight(0xffe8ba,2.7);lamp.position.set(-3,5,4);s.add(lamp);
    const camera=new T.PerspectiveCamera(32,4/3,.01,30),photos=[];
    try{for(const e of g.exhibits){
      const mesh=e.lo.clone();mesh.visible=true;s.add(mesh);mesh.geometry.computeBoundingBox();
      const box=mesh.geometry.boundingBox,target=box.getCenter(new T.Vector3());
      const direction=new T.Vector3(.39,.26,1);
      if(e.base.model==='porcelain4')direction.set(.78,.32,1);
      if(e.base.model==='tidal3')direction.set(1.25,.30,1);
      direction.normalize();
      const right=new T.Vector3().crossVectors(camera.up,direction).normalize();
      const up=new T.Vector3().crossVectors(direction,right),vertex=new T.Vector3();
      const positions=mesh.geometry.attributes.position,tangent=Math.tan(T.MathUtils.degToRad(camera.fov*.5));
      let distance=0;
      for(let j=0;j<positions.count;j++){
        vertex.fromBufferAttribute(positions,j).sub(target);
        const required=Math.max(Math.abs(vertex.dot(up)),Math.abs(vertex.dot(right))/camera.aspect);
        distance=Math.max(distance,vertex.dot(direction)+required/(tangent*.84));
      }
      camera.position.copy(target).addScaledVector(direction,distance);
      camera.lookAt(target);r.render(s,camera);photos.push({model:e.base.model,image:r.domElement.toDataURL('image/jpeg',.92)});s.remove(mesh);
    }}finally{env.dispose();r.dispose();r.forceContextLoss();}return photos;
  };
  app.thumbnail=async i=>{
    const g=await loadRoom(i);await g.complete;
    const r=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});r.setSize(720,280);r.toneMapping=T.ACESFilmicToneMapping;
    const s=new T.Scene();s.background=new T.Color(['#25383f','#4d626a','#44544e'][i]);const env=studioEnvironment(r,s);
    const obj=g.exhibits[0].lo.clone();obj.position.y=-1.04;obj.rotation.set(.02,[.04,-.12,.28][i],i===0?-.16:0);s.add(obj);
    s.add(new T.HemisphereLight(0xfff3de,0x62716f,1.18));const light=new T.DirectionalLight(0xffe6b4,3);light.position.set(-3,4,3);s.add(light);
    const c=new T.PerspectiveCamera(33,720/280,.1,30);c.position.set(.28,.12,[2.73,2.65,2.75][i]);c.lookAt(-.76,.12,0);
    r.render(s,c);const url=r.domElement.toDataURL('image/jpeg',.94);env.dispose();r.dispose();r.forceContextLoss();return url;
  };
  $('home').onclick=()=>{endTour();showLabel(true);change(0).catch(fail);window.scrollTo({top:0,behavior:'smooth'});};
  const modal=$('modal');$('close').onclick=()=>modal.close();
  function dialog(title,html){keys.clear();$('dlg-title').textContent=title;$('dlg-body').innerHTML=html;modal.showModal();}
  $('guide').onclick=async()=>{dialog('参观指南','<h3>行走与观看</h3><p>按 <kbd>F</kbd> 或点「第一人称」，移动鼠标即可环顾，<kbd>W A S D</kbd> 或方向键行走。用中央准星对准展品或地面，按左键拿取或传送。按 <kbd>R</kbd> 前往下一展厅，从潮汐厅会回到星轨厅。按 <kbd>Esc</kbd> 返回展签和菜单。触屏可滑动环顾、轻点交互。走过展厅尽头中央的通道或点击目录可以换厅。</p><h3>拿起一件展品</h3><p>点选任意展品或点击“拿起展品”。拿起后，把鼠标放在展厅画面上，按住 <kbd>E</kbd> 移动鼠标。左右移动看侧面，上下移动看顶部和底部。同时按住 Shift 可绕视线旋转。松开 E 保留角度，左键放回。也可按住右键拖动。若拖动时出现蓝线和“前进”，请用 E，或在浏览器设置中关闭鼠标手势后再用右键。语音展签使用系统中文语音。</p><button class="go" id="enterxr" disabled>检测沉浸式模式…</button>');
    const b=$('enterxr');try{if(await navigator.xr?.isSessionSupported('immersive-vr')){b.disabled=false;b.textContent='进入沉浸式展厅';b.onclick=async()=>{try{const session=await navigator.xr.requestSession('immersive-vr',{optionalFeatures:['local-floor']});renderer.xr.setReferenceSpaceType(session.enabledFeatures?.includes('local-floor')?'local-floor':'local');await renderer.xr.setSession(session);modal.close();}catch(e){b.textContent=e.message;}};}else b.textContent='当前使用桌面模式';}catch{b.textContent='当前使用桌面模式';}};
  $('lab').onclick=async()=>{keys.clear();const {openLab}=await import('./laboratory.js');openLab(app);};
  renderer.setAnimationLoop(frame);
  if(!cfg.lazy)await Promise.all(data.rooms.map((_,i)=>loadRoom(i).then(r=>r.complete)));
  await change(initialHall);
}
start().catch(fail);
