import * as T from 'three';
import {GalleryStore} from './gallery.js';
import {lighting,studioEnvironment} from './light.js';
import {settings,GpuTimer,route,summarize,mean} from './metrics.js';
import {WebXRInteractable,WebXRDirectInteractor,WebXRSocketInteractor,WorldSpaceLabel,SnapTurnController,computeExactLocalBounds} from './webxrit.js';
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
  app.appStart=performance.now();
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
  const basePixelRatio=cfg.dpr??(cfg.stress?2:query.has('bench')?1:Math.min(devicePixelRatio,1.6));
  const pixelRatio=basePixelRatio*cfg.renderScale;
  renderer.setPixelRatio(pixelRatio);
  if(!cfg.materials){
    renderer.setOpaqueSort((a,b)=>a.groupOrder-b.groupOrder||a.renderOrder-b.renderOrder||a.z-b.z||a.id-b.id);
  }
  renderer.xr.enabled=true;renderer.outputColorSpace=T.SRGBColorSpace;renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=.98;
  renderer.xr.setFramebufferScaleFactor(cfg.renderScale);
  const scene=new T.Scene(),rig=new T.Group(),cam=new T.PerspectiveCamera(42,1,.04,80);
  const stereoCam=new T.StereoCamera();stereoCam.eyeSep=0.064;
  rig.add(cam);scene.add(rig);lighting(scene,renderer);const store=new GalleryStore(renderer,data,cfg);
  const gl=renderer.getContext(), gpu=new GpuTimer(gl), debug=gl.getExtension('WEBGL_debug_renderer_info');
  app.environment={ua:navigator.userAgent,gpu:debug?gl.getParameter(debug.UNMASKED_RENDERER_WEBGL):null,timer:!!gpu.ext,webgl2:gl instanceof WebGL2RenderingContext,pixelRatio,renderScale:cfg.renderScale,stereo:cfg.stereo,stress:cfg.stress};
  app.textureEvents=store.events;

  let yaw=0,pitch=0,hall=-1,destination=-1,loaded=null,ticket=0,held=null,selected=0,spoken=false;
  let prev=0,fpsTime=0,fpsFrames=0,run=null,interactRun=null,inputLatRun=null,finishing=false,lastPulse=-1,pendingInputs=[];
  const keys=new Set(),v=new T.Vector3(),ray=new T.Raycaster(),pointer=new T.Vector2(),forward=new T.Vector3(),tmpPos=new T.Vector3();
  let acoustics=null;
  const events=app.switches;
  let pendingPresent=null, pendingVisit=null;
  const stage=canvas.parentElement;
  $('sheet').onclick=()=>{if(window.museumFile)$('sheet').href=window.museumFile('./assets/collection.jpg');};
  let quiet=false,guideTour=null,studioModule=null;

  // WebXRIT decentralized interaction state for Hall 0 (Celestial Orrery + detachable outer ring)
  let orreryInteractable=null, orrerySocket=null;
  let ringAssembly=null, ringMode=false, ringInteractable=null, ringSocket=null, ringAssemblyPromise=null;
  const worldLabel=new WorldSpaceLabel();scene.add(worldLabel.mesh);
  const snapTurn=new SnapTurnController({angleRad:Math.PI/6});

  // Floor teleport hover indicator for XR raycast
  const teleRing=new T.Mesh(
    new T.RingGeometry(0.18,0.23,32).rotateX(-Math.PI/2),
    new T.MeshBasicMaterial({color:0x9dd8cf,side:T.DoubleSide,transparent:true,opacity:0.75,depthWrite:false})
  );
  teleRing.visible=false;scene.add(teleRing);

  function activeInteractables(){
    if(hall!==0||!loaded)return [];
    if(ringMode&&ringInteractable)return [ringInteractable];
    return orreryInteractable?[orreryInteractable]:[];
  }
  function activeSockets(){
    if(hall!==0||!loaded)return [];
    const list=[];
    if(orrerySocket)list.push(orrerySocket);
    if(ringSocket&&ringMode)list.push(ringSocket);
    return list;
  }
  function configureCulling(root){
    if(!cfg.cull)root.traverse(object=>{object.frustumCulled=false;});
  }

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
  if(query.has('bench')){
    const bw=cfg.benchWidth??(cfg.stress?1440:960), bh=cfg.benchHeight??(cfg.stress?810:540);
    stage.style.width=bw+'px';stage.style.height=bh+'px';
  }
  new ResizeObserver(size).observe(canvas);size();

  function view(){
    rig.position.fromArray(entrance.rig);rig.rotation.set(0,0,0);cam.position.set(0,entrance.height,0);
    yaw=entrance.yaw;pitch=entrance.pitch;cam.rotation.order='YXZ';cam.rotation.set(pitch,yaw,0,'YXZ');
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
  $('tour').onclick=()=>{if(!loaded)return;setRingMode(false,true);release(true);showLabel(false);guideTour={time:hall*8,paused:false};
    stage.querySelector('.tour-controls').hidden=false;$('tourPause').textContent='暂停';};
  $('tourEnd').onclick=()=>{endTour();showLabel(true);feature(selected);};
  $('tourPause').onclick=()=>{if(!guideTour)return;guideTour.paused=!guideTour.paused;$('tourPause').textContent=guideTour.paused?'继续':'暂停';};

  async function studySelected(){if(!loaded)return;
    try{endTour();setRingMode(false,true);release(true);const id=ticket,n=selected,g=loaded,e=g.exhibits[n];await g.complete;
      const lowModel=await g.lowModel(e.base.variant);studioModule??=await import('./studio.js');
      if(id===ticket&&n===selected)await studioModule.openStudio(e.base,e,lowModel,()=>id===ticket&&n===selected);}catch(e){notice('观察台打开失败 · '+e.message);}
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
  function effectNode(){const o=new T.Mesh(sring,smat);o.visible=false;o.frustumCulled=cfg.cull;scene.add(o);return {o,end:0};}
  const effects=cfg.pool?Array.from({length:8},effectNode):[];
  function effect(pos){const t=performance.now();const slot=cfg.pool?(effects.find(s=>!s.o.visible)||effects[0]):effectNode();
    if(!cfg.pool)effects.push(slot);slot.o.position.copy(pos);slot.o.position.y+=.02;slot.o.visible=true;slot.end=t+420;}
  function effectFrame(now){for(let i=effects.length-1;i>=0;i--){const e=effects[i];if(!e.o.visible)continue;
    if(now>=e.end){e.o.visible=false;if(!cfg.pool){scene.remove(e.o);effects.splice(i,1);}}else e.o.scale.setScalar(1+(420-e.end+now)/320);}}

  function speakCurrent(){
    if(!loaded)return;
    if(spoken){stopVoice();return;}
    if(!window.speechSynthesis){notice('当前浏览器不支持语音合成');return;}
    const voices=speechSynthesis.getVoices(),voice=voices.find(vc=>/^zh/i.test(vc.lang));
    if(voices.length&&!voice){notice('未安装中文语音，文字展签见右侧');return;}
    const u=new SpeechSynthesisUtterance(loaded.exhibits[selected].base.title+'。'+loaded.exhibits[selected].base.about);
    u.lang='zh-CN';if(voice)u.voice=voice;spoken=true;$('audio').textContent='□　停止朗读';
    u.onend=stopVoice;u.onerror=()=>{stopVoice();notice('朗读不可用，请阅读文字展签');};speechSynthesis.speak(u);
  }

  function syncWorldLabel(){
    if(!loaded)return;
    const e=loaded.exhibits[selected].base;
    worldLabel.update({
      id:e.id,title:e.title,english:e.english,about:e.about,
      hint:hall===0?'握键近距抓取天球仪 · 松手吸附归位 · 扳机激活导览 · 右摇杆瞬转':'射线抓取展品 · 地板传送 · 右摇杆瞬转'
    });
    worldLabel.placeNear(new T.Vector3(e.x,e.y,e.z),rig.position);
  }

  // Setup WebXRIT Interactable & Socket on Hall 0's Celestial Orrery
  function ensureOrreryWebXRIT(roomObj){
    if(roomObj.orreryRigged)return;
    const orrery=roomObj.exhibits[0];
    if(!orrery.loReady||!orrery.lo.geometry.attributes.position)return;
    roomObj.orreryRigged=true;
    const bounds=computeExactLocalBounds(orrery.lo.geometry);
    orreryInteractable=new WebXRInteractable(orrery.holder,{
      id:orrery.base.id,
      title:orrery.base.title,
      kind:'exhibit',
      localBounds:bounds,
      onSelect:()=>{
        if(selected!==0){stopVoice();select(0);}
        notice('已抓取星衡天球仪 · 靠近展台金色轮廓松手吸附归位',2400);
        effect(orrery.holder.getWorldPosition(tmpPos));
      },
      onDeselect:()=>{},
      onActivate:()=>{speakCurrent();}
    });
    orreryInteractable.captureHome();
    orrerySocket=new WebXRSocketInteractor(roomObj.group,{
      id:'socket-orrery-plinth',
      accepts:'A-01',
      position:new T.Vector3(orrery.base.x,orrery.base.y,orrery.base.z),
      quaternion:new T.Quaternion().setFromEuler(new T.Euler(0,orrery.base.rot,0)),
      scale:new T.Vector3(orrery.base.s,orrery.base.s,orrery.base.s),
      radius:1.45,
      previewGeometry:roomObj.socketPreview||orrery.lo.geometry,
      ringRadius:0.92,
      onSnap:()=>{
        effect(new T.Vector3(orrery.base.x,orrery.base.y+0.02,orrery.base.z));
        if(!run&&!interactRun)notice('星衡天球仪已吸附对齐原展台',1600);
      }
    });
    configureCulling(orrerySocket.group);
    roomObj.orreryInteractable=orreryInteractable;
    roomObj.orrerySocket=orrerySocket;
  }

  // Build detachable outer meridian ring (group 1) from orrery-parts.json with exact drawRange local bounds
  async function ensureRingAssembly(roomObj){
    if(roomObj.ringAssembly)return roomObj.ringAssembly;
    if(ringAssemblyPromise)return ringAssemblyPromise;
    ringAssemblyPromise=(async()=>{
      await roomObj.complete;
      const src='./assets/orrery-parts.json';
      const resp=await fetch(window.museumFile?.(src)??src);
      if(!resp.ok)throw Error('无法读取天球仪装配数据');
      const spec=await resp.json();
      const orrery=roomObj.exhibits[0];
      const hiGeo=orrery.lo.geometry;
      const mat=orrery.lo.material;

      const root=new T.Group();
      root.position.set(orrery.base.x,orrery.base.y,orrery.base.z);
      root.rotation.y=orrery.base.rot;
      root.scale.setScalar(orrery.base.s);
      root.visible=false;
      roomObj.group.add(root);

      const bodyGroup=new T.Group();
      const ringHolder=new T.Group();
      root.add(bodyGroup,ringHolder);

      let ringGeo=null;
      for(const piece of spec.parts){
        const seg=new T.BufferGeometry();
        seg.setIndex(hiGeo.index);
        for(const [k,val] of Object.entries(hiGeo.attributes))seg.setAttribute(k,val);
        seg.setDrawRange(piece.start,piece.count);
        const mesh=new T.Mesh(seg,mat);
        mesh.castShadow=true;mesh.receiveShadow=true;mesh.frustumCulled=cfg.cull;
        if(piece.group===1){
          mesh.userData.ringPart=true;
          ringGeo=seg;
          ringHolder.add(mesh);
        }else{
          bodyGroup.add(mesh);
        }
      }
      // Compute exact bounds strictly over the drawRange indices of group 1 (avoids full-orrery AABB bug)
      const ringBounds=computeExactLocalBounds(ringGeo);
      const rInteract=new WebXRInteractable(ringHolder,{
        id:'A-01-R1',
        title:'外圈经纬轨环',
        kind:'ring',
        localBounds:ringBounds,
        onSelect:()=>{
          notice('已拆下外圈经纬轨环 · 翻看后靠近金色虚影槽松手装回',2600);
          effect(ringHolder.getWorldPosition(tmpPos));
        },
        onDeselect:()=>{},
        onActivate:()=>{speakCurrent();}
      });
      rInteract.captureHome();

      const rSocket=new WebXRSocketInteractor(root,{
        id:'socket-orrery-ring',
        accepts:'A-01-R1',
        position:new T.Vector3(0,0,0),
        quaternion:new T.Quaternion(),
        scale:new T.Vector3(1,1,1),
        radius:1.05,
        previewGeometry:ringGeo,
        ringRadius:0.42,
        onSnap:()=>{
          effect(root.getWorldPosition(tmpPos));
          if(!interactRun)notice('外圈经纬轨环已精准吸附装回！',2200);
        }
      });
      configureCulling(root);

      const pack={root,bodyGroup,ringHolder,ringMesh:ringHolder.children[0],ringBounds,interactable:rInteract,socket:rSocket,detachedOffset:new T.Vector3(0.56,0.30,0.44)};
      roomObj.ringAssembly=pack;
      return pack;
    })();
    try{return await ringAssemblyPromise;}finally{ringAssemblyPromise=null;}
  }

  async function setRingMode(enable,silent=false){
    const btn=$('ringTask');
    if(!enable){
      if(held?.isRing)release(true);
      ringMode=false;
      if(ringAssembly){
        ringAssembly.root.visible=false;
        ringAssembly.socket.previewGroup.visible=false;
      }
      if(loaded&&hall===0)loaded.exhibits[0].lod.visible=true;
      if(btn){btn.setAttribute('aria-pressed','false');btn.textContent='轨环拆装';}
      return;
    }
    if(hall!==0||!loaded){if(!silent)notice('请先切换至星轨厅体验星衡天球仪轨环拆装');return;}
    endTour();release(true);
    const pack=await ensureRingAssembly(loaded);
    if(hall!==0)return;
    ringAssembly=pack;
    ringInteractable=pack.interactable;
    ringSocket=pack.socket;
    ringMode=true;
    loaded.exhibits[0].lod.visible=false;
    pack.root.visible=true;
    pack.ringHolder.position.copy(pack.detachedOffset);
    pack.ringHolder.quaternion.identity();
    pack.ringHolder.scale.set(1,1,1);
    pack.socket.attached=null;
    if(btn){btn.setAttribute('aria-pressed','true');btn.textContent='退出拆装';}
    if(!silent){
      showLabel(false);
      rig.position.set(1.15,0,3.25);cam.position.set(0,1.95,0);yaw=.33;pitch=-.08;cam.rotation.set(pitch,yaw,0,'YXZ');
      notice('轨环拆装模式：点击或用 VR 握键抓起外圈轨环，翻看后点击/松手吸附装回金色轮廓槽',3200);
    }
  }

  $('ringTask').onclick=()=>setRingMode(!ringMode).catch(fail);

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
    syncWorldLabel();
  }
  function info(){
    const r=data.rooms[hall];$('object-list-title').textContent=r.name+'藏品';$('objects').replaceChildren();
    r.exhibits.forEach((e,n)=>{
      const b=document.createElement('button'),image=new Image(),name=document.createElement('strong'),id=document.createElement('small');
      const path='./assets/'+e.model+'-object.jpg';image.alt='';image.src=window.museumFile?.(path)??path;
      b.className='object-card';b.dataset.id=e.id;name.textContent=e.title;id.textContent=e.id;b.append(image,id,name);
      b.onclick=()=>{if(run||interactRun)return;endTour();setRingMode(false,true);release(true);stopVoice();select(n);showLabel(true);feature(n);
        stage.scrollIntoView({block:'start',behavior:'smooth'});};$('objects').append(b);
    });
    select(selected);$('count').textContent='0'+(hall+1)+' / 03';
    cards.forEach((b,i)=>{b.classList.toggle('active',i===hall);b.setAttribute('aria-pressed',String(i===hall));});
    $('ringTask').hidden=hall!==0;
  }
  function stopVoice(){window.speechSynthesis?.cancel();spoken=false;$('audio').textContent='▷　语音展签';}

  function release(instant=false){
    // Release any XR grip-held object first
    for(const di of directInteractors){
      if(di.held)di.release(activeSockets());
    }
    if(!held)return;
    const {e,parent,isRing,interactable,socket}=held;
    held=null;keys.delete('KeyE');$('inspect').innerHTML='拿起展品 <span>↗</span>';
    if(isRing&&ringAssembly){
      if(!instant&&socket&&interactable){
        socket.snap(interactable,true);
      }else{
        ringAssembly.root.add(ringAssembly.ringHolder);
        ringAssembly.ringHolder.position.set(0,0,0);
        ringAssembly.ringHolder.quaternion.identity();
        ringAssembly.ringHolder.scale.set(1,1,1);
        ringAssembly.socket.previewGroup.visible=false;
      }
      return;
    }
    if(!instant&&socket&&interactable&&hall===0&&e===loaded?.exhibits[0]){
      socket.snap(interactable,true);
      return;
    }
    if(orrerySocket)orrerySocket._snapAnim=null;
    parent.add(e.holder);e.holder.position.set(e.base.x,e.base.y,e.base.z);e.holder.scale.setScalar(e.base.s);e.holder.rotation.set(0,e.base.rot,0);
  }

  // Held meshes are children of the camera. Keep their visual centre fixed in camera space.
  const localCenter=new T.Vector3(),gripCenter=new T.Vector3(),gripOffset=new T.Vector3();
  const spinAxis=new T.Vector3(),spinStep=new T.Quaternion();
  function takeRotationControl(){
    if(!held||held.manual)return;
    const holder=held.isRing?ringAssembly.ringHolder:held.e.holder;
    if(held.isRing){
      ringAssembly.ringBounds.box.getCenter(localCenter).multiply(holder.scale);
    }else{
      const mesh=held.e.lo.geometry;
      if(!mesh.boundingBox)mesh.computeBoundingBox();
      mesh.boundingBox.getCenter(localCenter).multiply(holder.scale);
    }
    gripCenter.copy(localCenter).applyQuaternion(holder.quaternion).add(holder.position);
    held.manual=true;
  }
  function rotateHeld(dx,dy,roll=false){
    if(!held)return;
    takeRotationControl();
    if(roll)spinAxis.set(0,0,-dx);else spinAxis.set(dy,dx,0);
    const distance=spinAxis.length();
    if(!distance)return;
    const holder=held.isRing?ringAssembly.ringHolder:held.e.holder;
    spinStep.setFromAxisAngle(spinAxis.divideScalar(distance),distance*.012);
    holder.quaternion.premultiply(spinStep).normalize();
    holder.position.copy(gripCenter).sub(gripOffset.copy(localCenter).applyQuaternion(holder.quaternion));
  }

  function pickRing(anchor=cam){
    if(!ringAssembly)return;
    const holder=ringAssembly.ringHolder;
    ringAssembly.socket._snapAnim=null;
    held={isRing:true,e:{holder,lo:ringAssembly.ringMesh,base:loaded.exhibits[0].base},parent:ringAssembly.root,manual:false,interactable:ringInteractable,socket:ringSocket};
    effect(holder.getWorldPosition(tmpPos));
    anchor.add(holder);
    holder.position.set(0,anchor===cam?-.25:-.08,anchor===cam?-1.18:-.36);
    holder.scale.setScalar(anchor===cam?.58:.22);
    holder.rotation.set(0,0,0);
    $('inspect').innerHTML='装回轨环 <span>↙</span>';
    if(!interactRun)notice('已拿起外圈经纬轨环 · 按住 E 翻看，再次点击自动吸附装回金色槽位',2600);
  }

  function togglePick(index=0,anchor=cam){
    if(!loaded)return;
    if(held){
      const pos=held.e.holder.getWorldPosition(v);
      effect(pos);
      release(!!run); // Keep instant release during original 24s tour; smooth socket snap during interactive & interaction benchmark
      return;
    }
    const e=loaded.exhibits[index];if(!e.loReady)return;
    if(index!==selected){stopVoice();select(index);if(!renderer.xr.isPresenting&&!walking())showLabel(true);}
    if(hall===0&&index===0&&!orrerySocket)ensureOrreryWebXRIT(loaded);
    if(hall===0&&index===0&&orrerySocket)orrerySocket._snapAnim=null;
    held={
      e,parent:e.holder.parent,manual:false,isRing:false,
      interactable:hall===0&&index===0?orreryInteractable:null,
      socket:hall===0&&index===0?orrerySocket:null
    };
    effect(e.holder.position);
    anchor.add(e.holder);e.holder.position.set(0,anchor===cam?-.48:-.16,anchor===cam?-1.45:-.43);
    e.holder.scale.setScalar(anchor===cam?.52:.19);e.holder.rotation.set(0,e.base.rot,0);
    $('inspect').innerHTML='放回展品 <span>↙</span>';
    if(hall===0&&index===0&&!run&&!interactRun){
      notice('展台金色轮廓已亮起 · 按住 E 移动鼠标翻转，再次点击平滑吸附归位',2400);
    }
  }

  async function change(i,reset=true){
    if(i<0||i>=cards.length)return;
    if(loaded&&i===hall&&destination===i){if(reset){await setRingMode(false,true);release(true);if(selected!==0){stopVoice();select(0);}view();}return loaded;}
    const stamp=performance.now(),id=++ticket;destination=i;
    const {ranking,camera}=classifyEntrance(i,reset);
    let next;
    try{next=await store.load(i,ranking);}catch(error){if(id===ticket)destination=hall;throw error;}
    if(id!==ticket)return;
    await setRingMode(false,true);release(true);stopVoice();
    if(loaded)scene.remove(loaded.group);
    loaded=next;hall=i;selected=0;app.ready=false;
    scene.add(next.group);
    orreryInteractable=next.orreryInteractable||null;
    orrerySocket=next.orrerySocket||null;
    ringAssembly=next.ringAssembly||null;
    ringInteractable=ringAssembly?.interactable||null;
    ringSocket=ringAssembly?.socket||null;
    if(reset)view();info();acoustics?.enter(i);
    const record={hall:i,request:stamp,interactive_ms:null,detail_ms:null};events.push(record);pendingPresent=record;
    pendingVisit=createVisit(i,data.rooms[i].key,ranking,stamp,camera);
    app.via.halls[i]=pendingVisit;app.via.visits.push(pendingVisit);
    next.complete.then(()=>{
      if(id===ticket&&i===0)ensureOrreryWebXRIT(next);
    }).catch(error=>{if(id===ticket){destination=-1;fail(error);}});
    $('message').textContent='';return next;
  }
  function transition(i,reset=true){if(i>=0&&i<cards.length&&destination!==i)change(i,reset).catch(fail);}
  function prefetch(i){
    if(cfg.lazy&&cfg.prefetch&&i>=0&&i<3&&!store.cache.has(i)&&(!cfg.via||loaded.assetsReady))
      loadRoom(i).then(r=>r.complete).catch(fail);
  }
  function move(dx,dz){rig.position.x=T.MathUtils.clamp(rig.position.x+dx,-7.25,7.25);rig.position.z=T.MathUtils.clamp(rig.position.z+dz,-8.6,8.6);
    for(const e of loaded.exhibits){const radius=e===loaded.exhibits[0]?1.72:.66;
      const sx=rig.position.x-e.base.x,sz=rig.position.z-e.base.z,len=Math.hypot(sx,sz);
      if(len<radius){rig.position.x=e.base.x+(len?sx/len:1)*radius;rig.position.z=e.base.z+(len?sz/len:0)*radius;}}
    if(rig.position.z<-3.5)prefetch(hall+1);if(rig.position.z>7.7)prefetch(hall-1);
    if(Math.abs(rig.position.x)<2){if(rig.position.z<-8.2)transition(hall+1);if(rig.position.z>8.2)transition(hall-1);}}

  function classifyHit(){
    if(ringMode&&ringAssembly&&!held){
      const ringHits=ray.intersectObject(ringAssembly.ringMesh,false);
      if(ringHits.length)return {ring:true};
    }
    const intersections=ray.intersectObjects(loaded.group.children,true);
    for(const h of intersections){
      if(!h.object.visible||h.object.userData.ignoreRay)continue;
      if(h.object.userData.ringPart&&ringMode)return {ring:true};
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
    if(target.ring){pickRing(activeController||cam);return;}
    if(target.index!==undefined){togglePick(target.index,activeController||cam);return;}
    const floor=target.floor;if(Math.abs(floor.x)<7.6&&Math.abs(floor.z)<8.8){effect(floor);move(floor.x-rig.position.x,floor.z-rig.position.z);}
  }

  // WebXR Dual-Mode Controllers:
  // 1) getController(i) -> raycast distant selection + floor teleport + OnActivate trigger when holding
  // 2) getControllerGrip(i) -> WebXRDirectInteractor (proximity grab via squeeze/grip button)
  let activeController=null;
  const xrControllers=[], directInteractors=[];
  [0,1].forEach(i=>{
    const c=renderer.xr.getController(i);
    const line=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(),new T.Vector3(0,0,-2.4)]),new T.LineBasicMaterial({color:0xe4bf80}));
    c.add(line);rig.add(c);xrControllers.push(c);

    const grip=renderer.xr.getControllerGrip(i);
    rig.add(grip);
    const di=new WebXRDirectInteractor(grip,{index:i,radius:0.30});
    directInteractors.push(di);

    c.addEventListener('squeezestart',()=>{
      if(!renderer.xr.isPresenting||!loaded)return;
      di.updateProximity(activeInteractables());
      const grabbed=di.selectNearest();
      if(grabbed&&grabbed.kind==='exhibit')$('inspect').innerHTML='放回展品 <span>↙</span>';
    });
    c.addEventListener('squeezeend',()=>{
      if(!renderer.xr.isPresenting)return;
      const {item}=di.release(activeSockets());
      if(item)$('inspect').innerHTML='拿起展品 <span>↗</span>';
    });
    c.addEventListener('select',()=>{
      if(!renderer.xr.isPresenting)return;
      if(di.held){di.held.activate(di);return;}
      c.getWorldPosition(ray.ray.origin);c.getWorldDirection(ray.ray.direction).negate();
      activeController=c;hit();activeController=null;
    });
  });

  renderer.xr.addEventListener('sessionstart',()=>{
    for(const di of directInteractors)di.setVisible(true);
    worldLabel.mesh.visible=true;
    syncWorldLabel();
  });
  renderer.xr.addEventListener('sessionend',()=>{
    for(const di of directInteractors){di.release(activeSockets());di.setVisible(false);}
    worldLabel.mesh.visible=false;
    teleRing.visible=false;
  });

  $('inspect').onclick=e=>{
    pendingInputs.push(e.timeStamp);
    if(ringMode&&!held){pickRing();return;}
    togglePick(selected);
  };
  $('sound').onclick=async()=>{try{if(!acoustics){const {RoomSound}=await import('./sound.js');acoustics=new RoomSound();}const on=await acoustics.toggle(Math.max(0,hall));
    $('sound').textContent=on?'关闭声场':'开启声场';$('sound').setAttribute('aria-pressed',String(on));}catch{notice('浏览器未允许音频播放');}};
  $('audio').onclick=speakCurrent;

  let drag=null,lastHover=0,restoreLabel=true;
  const walking=()=>document.pointerLockElement===canvas;
  function exitWalk(){if(walking())document.exitPointerLock();}
  function lockError(){notice('未能进入第一人称，请回到展厅后再按 F。',3000);}
  async function enterWalk(){
    if(!loaded||run||interactRun||finishing||renderer.xr.isPresenting||$('studio').open||$('modal').open)return;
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
      stage.classList.remove('walking');keys.clear();drag=null;release(true);showLabel(restoreLabel);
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
    if(run||interactRun)return;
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
    if(walking()||run||interactRun)return;
    if(!drag){
      if(held&&keys.has('KeyE')&&e.pointerType==='mouse'){
        rotateHeld(e.movementX,e.movementY,e.shiftKey);return;
      }
      if(loaded&&performance.now()-lastHover>90){lastHover=performance.now();aimAtPointer(e);const target=classifyHit();
        canvas.style.cursor=held?'grab':target?.ring||target?.index!==undefined?'pointer':target?.floor?'crosshair':'grab';}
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
    if($('modal').open||$('studio').open||renderer.xr.isPresenting||run||interactRun||e.ctrlKey||e.altKey||e.metaKey)return;
    if(e.code==='KeyE'&&held){
      e.preventDefault();
      if(!e.repeat){keys.add('KeyE');takeRotationControl();}
      return;
    }
    if(e.code==='KeyG'&&hall===0&&loaded){
      e.preventDefault();
      if(!e.repeat)setRingMode(!ringMode).catch(fail);
      return;
    }
    if(e.code==='KeyR'&&loaded){
      e.preventDefault();
      if(!e.repeat){
        if(guideTour){endTour();showLabel(true);}
        setRingMode(false,true);release(true);drag=null;
        const next=(destination+1)%cards.length;
        change(next).then(room=>{if(room&&hall===next)notice(data.rooms[next].name);}).catch(fail);
      }
      return;
    }
    if(e.code==='KeyF'){e.preventDefault();if(!e.repeat){if(walking())exitWalk();else enterWalk();}return;}
    if(walking()&&(e.key==='Escape'||e.key==='Tab')){exitWalk();return;}
    if(e.key==='Escape'){if(held)release(true);else if(ringMode)setRingMode(false,true);}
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

  app.setRingMode=setRingMode;
  app.state=()=>({
    hall,object:loaded?.exhibits[selected].base.id,held:!!held,
    heldOrientation:held?.e.holder.quaternion.toArray(),
    position:rig.position.toArray(),yaw,pitch,walking:walking(),
    cache:[...store.cache.keys()],effects:effects.length,errors:app.errors,
    socketActive:!!(orrerySocket?.previewGroup.visible||ringSocket?.previewGroup.visible),
    ringMode,ringHeld:!!held?.isRing,xrMode:renderer.xr.isPresenting
  });
  app.change=change;

  // Unified cross-platform software input-response latency benchmark (mirrors Unity -museumInputBench 1:1)
  app.beginInputLatency=async(trials=20,intervalMs=350)=>{
    if(run||interactRun||inputLatRun||finishing)throw Error('采样进行中');
    exitWalk();endTour();await setRingMode(false,true);release(true);
    await change(0);await loaded.complete;
    view(); // exact Hall 0 entrance vantage (1.75, 2.15, 4.72) facing Celestial Orrery
    cam.updateWorldMatrix(true,false);
    const t0=performance.now()+250;
    inputLatRun={trials,intervalMs,t0,nextIdx:0,samples:[],pending:null,rows:[],resolve:null};
    return new Promise(resolve=>{inputLatRun.resolve=resolve;});
  };
  // Original 24s three-hall fixed tour benchmark (kept 100% backward compatible)
  app.begin=async(duration=24)=>{
    if(run||interactRun||finishing)throw Error('采样进行中');
    exitWalk();endTour();await setRingMode(false,true);release(true);
    if(acoustics?.enabled){acoustics.stop();$('sound').textContent='开启声场';$('sound').setAttribute('aria-pressed','false');}
    await change(0);await loaded.complete;const t=performance.now();
    run={start:t,duration,rows:[],eventStart:events.length};pendingInputs=[];lastPulse=-1;prev=0;app.last=null;
    return new Promise(resolve=>{run.resolve=resolve;});
  };

  // New real-picking + close-inspection + socket snap + ring assembly benchmark route
  app.beginInteraction=async(duration=12)=>{
    if(run||interactRun||finishing)throw Error('采样进行中');
    exitWalk();endTour();showLabel(false);release(true);
    if(acoustics?.enabled){acoustics.stop();$('sound').textContent='开启声场';$('sound').setAttribute('aria-pressed','false');}
    await change(0);await loaded.complete;
    ensureOrreryWebXRIT(loaded);
    ringAssembly=await ensureRingAssembly(loaded);
    ringInteractable=ringAssembly.interactable;
    ringSocket=ringAssembly.socket;
    await setRingMode(false,true);
    // Fixed close-up vantage facing the Celestial Orrery
    rig.position.set(0.95,0,2.85);rig.rotation.set(0,0,0);cam.position.set(0,1.98,0);
    yaw=Math.atan2(0.95,2.85);pitch=-0.10;cam.rotation.set(pitch,yaw,0,'YXZ');
    const t=performance.now();
    interactRun={
      start:t,duration,rows:[],phase:0,
      pickAttempts:0,pickHits:0,pickMisses:0,pickTimes:[],snapCount:0,ringPickHit:false,ringSnapOk:false,
      ringActivated:false
    };
    pendingInputs=[];prev=0;app.last=null;
    return new Promise(resolve=>{interactRun.resolve=resolve;});
  };

  function renderScene(){
    if(cfg.stereo&&!renderer.xr.isPresenting){
      const w=canvas.clientWidth,h=canvas.clientHeight,half=Math.floor(w/2);
      cam.updateMatrixWorld();
      stereoCam.aspect=half/Math.max(1,h);
      stereoCam.update(cam);
      renderer.setScissorTest(true);
      renderer.setScissor(0,0,half,h);renderer.setViewport(0,0,half,h);
      renderer.render(scene,stereoCam.cameraL);
      renderer.setScissor(half,0,w-half,h);renderer.setViewport(half,0,w-half,h);
      renderer.render(scene,stereoCam.cameraR);
      renderer.setScissorTest(false);
      renderer.setViewport(0,0,w,h);
    }else{
      renderer.render(scene,cam);
    }
  }

  function stepInteractionBench(now,dt){
    const ir=interactRun;
    const progress=Math.min(1,(now-ir.start)/(ir.duration*1000));
    // Phase 0 -> 1: Aim at Celestial Orrery's solid enamel star core (anchors[1]) & execute REAL raycast hit()
    if(progress>=0.08&&ir.phase===0){
      ir.phase=1;
      cam.updateWorldMatrix(true,false);
      const orrery=loaded.exhibits[0];
      orrery.holder.updateWorldMatrix(true,true);
      const core=orrery.base.anchors[1];
      const targetWorld=new T.Vector3(core.x,core.y,core.z).applyMatrix4(orrery.holder.matrixWorld);
      targetWorld.project(cam);
      pointer.set(targetWorld.x,targetWorld.y);
      ray.setFromCamera(pointer,cam);
      const t0=performance.now();
      const res=classifyHit();
      ir.pickTimes.push(performance.now()-t0);
      ir.pickAttempts++;
      pendingInputs.push(now);
      if(res&&res.index===0){ir.pickHits++;togglePick(0,cam);}
      else{ir.pickMisses++;}
    }
    // Phase 1: Close-up multi-axis rotation of held orrery
    if(ir.phase===1&&progress<0.48&&held){
      const step=Math.min(dt,40)*0.09;
      rotateHeld(step,step*0.45,progress>0.34);
    }
    // Phase 2: Release so plinth Socket preview smoothly snaps orrery home
    if(progress>=0.48&&ir.phase===1){
      ir.phase=2;
      if(held){
        pendingInputs.push(now);
        const wasPreview=!!orrerySocket?.previewGroup.visible;
        togglePick();
        if(wasPreview)ir.snapCount++;
      }
    }
    // Phase 3: Activate Ring Assembly task & execute REAL raycast pick on detached outer ring rim
    if(progress>=0.60&&ir.phase===2){
      ir.phase=3;
      if(ringAssembly){
        ringMode=true;
        loaded.exhibits[0].lod.visible=false;
        ringAssembly.root.visible=true;
        ringAssembly.ringHolder.position.copy(ringAssembly.detachedOffset);
        ringAssembly.ringHolder.quaternion.identity();
        ringAssembly.ringHolder.scale.set(1,1,1);
        ringInteractable=ringAssembly.interactable;
        ringSocket=ringAssembly.socket;
      }
    }
    if(progress>=0.66&&ir.phase===3&&ringAssembly){
      ir.phase=4;
      cam.updateWorldMatrix(true,false);
      ringAssembly.root.updateWorldMatrix(true,true);
      // Sample an actual vertex on the ring rim (inside its drawRange) rather than the empty center of the hoop
      const rGeo=ringAssembly.ringMesh.geometry;
      const vi=rGeo.index.getX(rGeo.drawRange.start);
      const rimWorld=new T.Vector3().fromBufferAttribute(rGeo.attributes.position,vi).applyMatrix4(ringAssembly.ringMesh.matrixWorld);
      const ndc=rimWorld.clone().project(cam);
      pointer.set(ndc.x,ndc.y);
      ray.setFromCamera(pointer,cam);
      const t0=performance.now();
      const res=classifyHit();
      ir.pickTimes.push(performance.now()-t0);
      ir.pickAttempts++;
      pendingInputs.push(now);
      if(res&&res.ring){ir.pickHits++;ir.ringPickHit=true;pickRing(cam);}
      else{ir.pickMisses++;}
    }
    // Phase 4: Rotate detached outer ring closely
    if(ir.phase===4&&progress<0.86&&held?.isRing){
      const step=Math.min(dt,40)*0.11;
      rotateHeld(step,-step*0.35,false);
    }
    // Phase 5: Snap detached ring back into its glowing golden Socket
    if(progress>=0.86&&ir.phase===4){
      ir.phase=5;
      if(held?.isRing){
        pendingInputs.push(now);
        const wasPreview=!!ringSocket?.previewGroup.visible;
        release(false);
        if(wasPreview){ir.snapCount++;ir.ringSnapOk=true;}
      }
    }
  }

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
    }else if(interactRun){
      stepInteractionBench(start,dt);
    }else if(inputLatRun){
      const ir=inputLatRun;
      if(ir.nextIdx<ir.trials&&start>=ir.t0+ir.nextIdx*ir.intervalMs){
        const scheduled=ir.t0+ir.nextIdx*ir.intervalMs;
        const handlerStart=performance.now();
        let hitOk=false;
        if(held){
          hitOk=true;release(true);
        }else{
          cam.updateWorldMatrix(true,false);
          const orrery=loaded.exhibits[0];
          orrery.holder.updateWorldMatrix(true,true);
          const core=orrery.base.anchors[1];
          const tw=new T.Vector3(core.x,core.y,core.z).applyMatrix4(orrery.holder.matrixWorld);
          tw.project(cam);
          pointer.set(tw.x,tw.y);
          ray.setFromCamera(pointer,cam);
          const res=classifyHit();
          if(res&&res.index===0){hitOk=true;togglePick(0,cam);}
        }
        const rayMs=performance.now()-handlerStart;
        ir.pending={index:ir.nextIdx,hit:hitOk,heldAfter:!!held,raycast_ms:rayMs,handlerStart,scheduled};
        ir.nextIdx++;
      }
    }else if(guideTour){
      if(!guideTour.paused)guideTour.time+=Math.min(dt,100)/1000;
      if(guideTour.time>=24){endTour();showLabel(true);feature(selected);}
      else{const t=guideTour.time,room=Math.floor(t/8),u=t%8;
        const angle=-.52+u*.145,dist=4.65+.56*Math.cos(u*.62);
        rig.position.set(dist*Math.sin(angle),0,dist*Math.cos(angle));yaw=angle;pitch=-.065+.023*Math.sin(u*.6);
        if(room!==destination){cam.rotation.set(pitch,yaw,0,'YXZ');transition(room,false);}
        if(u>5)prefetch(room+1);
        $('tourTime').textContent=data.rooms[room].name+' · '+Math.floor(t)+' / 24 s';}
    }else if(renderer.xr.isPresenting){
      const items=activeInteractables();
      for(const di of directInteractors)di.updateProximity(items);
      snapTurn.poll(renderer.xr.getSession(),rig);
      // Show floor teleport marker for primary ray when not holding
      const primary=xrControllers[0];
      if(primary&&!directInteractors[0].held&&!held){
        primary.getWorldPosition(ray.ray.origin);primary.getWorldDirection(ray.ray.direction).negate();
        const hitRes=classifyHit();
        if(hitRes?.floor&&Math.abs(hitRes.floor.x)<7.6&&Math.abs(hitRes.floor.z)<8.8){
          teleRing.visible=true;teleRing.position.set(hitRes.floor.x,hitRes.floor.y+0.02,hitRes.floor.z);
        }else teleRing.visible=false;
      }else teleRing.visible=false;
    }else{
      const dz=Number(keys.has('s')||keys.has('arrowdown'))-Number(keys.has('w')||keys.has('arrowup'));
      const dx=Number(keys.has('d')||keys.has('arrowright'))-Number(keys.has('a')||keys.has('arrowleft'));
      if(dx||dz){const l=speed/Math.hypot(dx,dz);move((Math.cos(yaw)*dx+Math.sin(yaw)*dz)*l,(-Math.sin(yaw)*dx+Math.cos(yaw)*dz)*l);}
    }

    // Update WebXRIT Sockets (preview silhouette + smooth snap animation)
    if(hall===0){
      const xrHeldItem=directInteractors.find(d=>d.held)?.held||null;
      const desktopHeldOrrery=held&&!held.isRing&&held.e===loaded.exhibits[0]?orreryInteractable:null;
      const desktopHeldRing=held?.isRing?ringInteractable:null;
      if(orrerySocket){
        orrerySocket.tickSnap(start);
        orrerySocket.updatePreview(xrHeldItem||desktopHeldOrrery,start,!!desktopHeldOrrery&&!run);
      }
      if(ringSocket&&ringMode){
        ringSocket.tickSnap(start);
        const detached=!ringSocket.attached;
        ringSocket.updatePreview(xrHeldItem||desktopHeldRing,start,detached);
      }
    }

    // Direction is also used to ease the rotation of an inspected exhibit.
    const axis=cfg.reuse?forward:new T.Vector3();axis.set(0,1,0);
    if(held&&!held.manual)held.e.holder.rotateOnAxis(axis,Math.min(dt,50)*.00012);
    if(!renderer.xr.isPresenting)cam.rotation.set(pitch,yaw,0,'YXZ');
    effectFrame(start);

    const row={t:start,dt,cpu:0,gpu:null,draws:0,tris:0,heap:null,inputs:[]};
    gpu.begin(row);renderScene();gpu.end();
    const end=performance.now();row.cpu=end-start;row.draws=renderer.info.render.calls;row.tris=renderer.info.render.triangles;
    if(pendingInputs.length){row.inputs=pendingInputs.map(t=>end-t);pendingInputs=[];}
    if(inputLatRun&&inputLatRun.pending){
      const p=inputLatRun.pending;
      inputLatRun.samples.push({
        index:p.index,hit:p.hit,heldAfter:p.heldAfter,raycast_ms:p.raycast_ms,
        handler_to_submit_ms:end-p.handlerStart,event_to_submit_ms:end-p.scheduled
      });
      inputLatRun.pending=null;
    }
    row.heap=performance.memory?.usedJSHeapSize??null;
    if(pendingVisit){
      submitVisit(pendingVisit,loaded,end);
      if(pendingVisit.hall_complete_ms!==null)pendingVisit=null;
    }
    if(loaded.exhibits[0].loReady&&!app.ready){app.ready=true;app.first??=end;app.sceneFirst??=(end-app.appStart);$('walk').disabled=false;}
    if(pendingPresent){
      const p=pendingPresent;
      if(app.ready)p.interactive_ms??=end-p.request;
      if(loaded.assetsReady){p.detail_ms=end-p.request;pendingPresent=null;}
    }
    if(run&&dt>0)run.rows.push(row);
    if(interactRun&&dt>0)interactRun.rows.push(row);
    if(inputLatRun&&dt>0)inputLatRun.rows.push(row);
    app.monitor?.(row);

    if(inputLatRun&&inputLatRun.samples.length>=inputLatRun.trials){
      const done=inputLatRun;inputLatRun=null;finishing=true;release(true);
      setTimeout(()=>{
        gpu.poll();
        const value={
          mode:'input_latency',environment:app.environment,flags:cfg,
          first_ms:app.first,scene_first_ms:app.sceneFirst,
          width:canvas.width,height:canvas.height,frames:done.rows,
          summary:summarize(done.rows),input_samples:done.samples
        };
        app.last=value;finishing=false;done.resolve(value);
      },250);
    }
    if(run&&(end-run.start)/1000>=run.duration){
      const done=run;run=null;finishing=true;release(true);setTimeout(()=>{
        gpu.poll();
        const value={mode:'tour',environment:app.environment,flags:cfg,first_ms:app.first,scene_first_ms:app.sceneFirst,switches:events.slice(done.eventStart),textureEvents:store.events,
          width:canvas.width,height:canvas.height,frames:done.rows,summary:summarize(done.rows)};
        app.last=value;finishing=false;done.resolve(value);
      },300);
    }
    if(interactRun&&(end-interactRun.start)/1000>=interactRun.duration){
      const done=interactRun;interactRun=null;finishing=true;release(true);setRingMode(false,true);
      setTimeout(()=>{
        const value={
          mode:'interaction',environment:app.environment,flags:cfg,first_ms:app.first,textureEvents:store.events,
          width:canvas.width,height:canvas.height,frames:done.rows,summary:summarize(done.rows),
          interaction:{
            pick_attempts:done.pickAttempts,pick_hits:done.pickHits,pick_misses:done.pickMisses,
            pick_eval_ms_mean:mean(done.pickTimes),snap_count:done.snapCount,
            ring_pick_hit:done.ringPickHit,ring_snap_ok:done.ringSnapOk
          }
        };
        app.last=value;finishing=false;done.resolve(value);
      },300);
    }

    fpsFrames++;if(now-fpsTime>500){$('fps').textContent=String(Math.round(fpsFrames*1000/(now-fpsTime)));fpsFrames=0;fpsTime=now;}
  }

  app.snap=async i=>{await change(i);await loaded.complete;await setRingMode(false,true);release(true);view();return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));};
  if(query.has('bench'))app.renderStats=()=>{
    const opaque=renderer.renderLists.get(scene,0).opaque;
    let materialRuns=0,previous=null,cullableMeshes=0;
    const materials=new Set();
    for(const {material} of opaque){
      if(material!==previous)materialRuns++;
      previous=material;materials.add(material);
    }
    scene.traverse(object=>{
      if((object.isMesh||object.isLine||object.isSprite)&&object.frustumCulled)cullableMeshes++;
    });
    const batches=loaded.group.children.filter(object=>object.isInstancedMesh);
    return {
      width:gl.drawingBufferWidth,height:gl.drawingBufferHeight,
      opaqueDraws:opaque.length,opaqueMaterials:materials.size,materialRuns,cullableMeshes,
      batches:batches.length,instances:batches.reduce((total,mesh)=>total+mesh.count,0),
      lodDistances:loaded.exhibits.map(({lod})=>lod.levels?.[1]?.distance??null)
    };
  };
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
  $('guide').onclick=async()=>{dialog('参观指南','<h3>行走与观看</h3><p>按 <kbd>F</kbd> 或点「第一人称」，移动鼠标即可环顾，<kbd>W A S D</kbd> 或方向键行走。用中央准星对准展品或地面，按左键拿取或传送。按 <kbd>R</kbd> 前往下一展厅，从潮汐厅会回到星轨厅。按 <kbd>Esc</kbd> 返回展签和菜单。触屏可滑动环顾、轻点交互。走过展厅尽头中央的通道或点击目录可以换厅。</p><h3>拿起与吸附归位 / 轨环拆装</h3><p>在星轨厅拿起星衡天球仪后，原展台会亮起金色半透明轮廓；按住 <kbd>E</kbd>（或右键）移动鼠标可多轴翻转，再次点击即可平滑吸附归位。点击「轨环拆装」或按 <kbd>G</kbd>，可将外圈经纬轨环独立拆下观察并吸附装回。</p><h3>WebXR 头显操作</h3><p>支持双模手柄交互：靠近星衡天球仪或轨环按住<strong>握键（Grip）</strong>近距抓取，松手在金色虚影处自动吸附；握持时按<strong>扳机（Trigger）</strong>朗读展签；未握持时射线用于远距选择与地面传送，右摇杆支持 ±30° 舒适瞬转，展品旁自动悬浮 3D 展签。</p><button class="go" id="enterxr" disabled>检测沉浸式模式…</button>');
    const b=$('enterxr');try{if(await navigator.xr?.isSessionSupported('immersive-vr')){b.disabled=false;b.textContent='进入沉浸式展厅';b.onclick=async()=>{try{const session=await navigator.xr.requestSession('immersive-vr',{optionalFeatures:['local-floor']});renderer.xr.setReferenceSpaceType(session.enabledFeatures?.includes('local-floor')?'local-floor':'local');await renderer.xr.setSession(session);modal.close();}catch(e){b.textContent=e.message;}};}else b.textContent='当前使用桌面模式';}catch{b.textContent='当前使用桌面模式';}};
  $('lab').onclick=async()=>{keys.clear();const {openLab}=await import('./laboratory.js');openLab(app);};
  configureCulling(scene);
  renderer.setAnimationLoop(frame);
  if(!cfg.lazy)await Promise.all(data.rooms.map((_,i)=>loadRoom(i).then(r=>r.complete)));
  await change(initialHall);
}
start().catch(fail);
