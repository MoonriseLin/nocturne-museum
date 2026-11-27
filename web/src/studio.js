import * as T from 'three';
import {studioEnvironment} from './light.js';

const $=id=>document.getElementById(id);
export async function openStudio(spec,exhibit,lowModel,stillCurrent){
  const anchors=spec.anchors.map(({x,y,z})=>[x,y,z]);
  const dialog=$('studio');if(dialog.open)return;
  let assembly=null;
  if(spec.model==='orrery'){
    const src='./assets/orrery-parts.json';const response=await fetch(window.museumFile?.(src)??src);
    if(!response.ok)throw Error('无法读取机械装配分组');assembly=await response.json();
  }
  if(dialog.open||!stillCurrent())return;
  $('studyTitle').textContent=spec.title;$('studyEnglish').textContent=spec.english;
  $('studyIndex').textContent='馆藏研究　/　'+spec.id;$('studyMedium').textContent=spec.medium;
  $('modes').replaceChildren();$('features').replaceChildren();$('pins').replaceChildren();$('cutControl').hidden=true;
  $('featureNote').textContent='点选编号，转台会停在对应细节。';$('slice').value=10;
  let auto=!matchMedia('(prefers-reduced-motion: reduce)').matches;
  const canvas=$('studyCanvas'),renderer=new T.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.7));renderer.toneMapping=T.ACESFilmicToneMapping;renderer.localClippingEnabled=true;
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(36,1,.03,60);
  scene.background=new T.Color('#142024');scene.fog=new T.FogExp2('#142024',.08);const env=studioEnvironment(renderer,scene);
  scene.add(new T.HemisphereLight(0xffefd3,0x657976,1.05));
  const key=new T.DirectionalLight(0xffdfa9,2.45);key.position.set(-3,5,4);scene.add(key);
  const edge=new T.DirectionalLight(0xb3e4ff,2.0);edge.position.set(3,3,-3);scene.add(edge);
  const geometry=exhibit.lo.geometry,mat=exhibit.lo.material.clone();
  const model=new T.Mesh(geometry,mat);scene.add(model);
  const pieces=[];const exploded=new T.Group();exploded.visible=false;scene.add(exploded);
  if(assembly)for(const piece of assembly.parts){
    const segment=new T.BufferGeometry();segment.setIndex(geometry.index);
    for(const [key,value] of Object.entries(geometry.attributes))segment.setAttribute(key,value);
    segment.setDrawRange(piece.start,piece.count);
    const part=new T.Mesh(segment,mat);pieces.push(part);exploded.add(part);
  }
  function spread(){if(!assembly)return;const amount=Number($('spread').value)/100;
    pieces.forEach((m,j)=>{const d=assembly.offsets[assembly.parts[j].group];m.position.set(d.x*amount,d.y*amount,d.z*amount);});}
  $('spread').value=65;$('spread').oninput=spread;spread();
  const wireMaterial=new T.MeshBasicMaterial({color:0xd5ba7f,wireframe:true,transparent:true,opacity:.80});
  const plane=new T.Plane(new T.Vector3(1,0,0),.10);
  const dial=new T.Group();scene.add(dial);
  const guides=[],mark=[];
  function line(points,color,opacity){
    const g=new T.BufferGeometry().setFromPoints(points),m=new T.LineBasicMaterial({color,transparent:true,opacity});
    const l=new T.LineSegments(g,m);dial.add(l);guides.push([g,m]);
  }
  for(const rad of [1.24,1.27,1.54]){
    const arc=[];for(let i=0;i<160;i++){for(const j of [i,i+1]){const a=j*Math.PI/80;arc.push(new T.Vector3(rad*Math.cos(a),-.008,rad*Math.sin(a)));}}
    line(arc,0x9b865e,.58);
  }
  for(let i=0;i<120;i++){const a=i*Math.PI/60,r=i%10===0?1.12:i%5===0?1.17:1.21;for(const k of [r,1.24])mark.push(new T.Vector3(k*Math.cos(a),-.005,k*Math.sin(a)));}
  line(mark,0xc7a871,.7);
  geometry.computeBoundingBox();const center=geometry.boundingBox.getCenter(new T.Vector3());
  const homeDistance=geometry.boundingSphere.radius*3.45;
  const target=center.clone(),goal=target.clone(),temp=new T.Vector3();
  let angle=.22,latitude=.12,distance=homeDistance,desiredDistance=homeDistance,active=-1,drag=null,raf=0,prior=0,disposed=false;
  const modes=[],notes=[],pins=[];
  function rotation(on){auto=on;$('turn').textContent=auto?'暂停转台':'启动转台';$('turn').setAttribute('aria-pressed',String(on));}
  function mode(i){
    exploded.visible=i===3;model.visible=i!==3;$('explodeControl').hidden=i!==3;
    if(i!==3&&active<0)$('featureNote').textContent='点选编号，转台会停在对应细节。';
    if(i===3){goal.set(0,1,0);desiredDistance=5.45;rotation(false);$('featureNote').textContent='拖动分解间距，沿轴向分开底座、五组轨环与星核。';}
    model.geometry=i===1?lowModel:geometry;model.material=i===1?wireMaterial:mat;
    mat.clippingPlanes=i===2?[plane]:null;mat.needsUpdate=true;
    $('cutControl').hidden=i!==2;modes.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
  }
  for(const [i,label] of (assembly?['材质','线框','剖切','拆解']:['材质','线框','剖切']).entries()){
    const b=document.createElement('button');b.textContent=label;b.onclick=()=>mode(i);modes.push(b);$('modes').append(b);
  }
  function focus(i){
    active=i;if(exploded.visible)mode(0);rotation(false);goal.fromArray(anchors[i]);desiredDistance=homeDistance*.53;angle=[-.52,.33,.70][i];latitude=i===0?.28:.12;
    $('featureNote').textContent=spec.notes[i];notes.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
  }
  for(const [i,name] of spec.labels.entries()){
    const b=document.createElement('button');b.textContent='0'+(i+1)+' '+name;b.onclick=()=>focus(i);notes.push(b);$('features').append(b);
    const pin=document.createElement('button');pin.className='pin';pin.textContent='0'+(i+1);pin.title=name;pin.setAttribute('aria-label',name);pin.onclick=()=>focus(i);pins.push(pin);$('pins').append(pin);
  }
  $('slice').oninput=e=>plane.constant=Number(e.target.value)/100;
  $('turn').onclick=()=>rotation(!auto);
  $('resetStudy').onclick=()=>{active=-1;mode(0);goal.copy(center);desiredDistance=homeDistance;angle=.22;latitude=.12;
    notes.forEach(b=>b.setAttribute('aria-pressed','false'));$('featureNote').textContent='点选编号，转台会停在对应细节。';};
  $('photo').onclick=()=>{renderer.render(scene,camera);canvas.toBlob(blob=>{
    if(!blob)return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=spec.model+'-study.png';a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);},'image/png');};
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY];rotation(false);};
  canvas.onpointermove=e=>{if(!drag)return;angle-=(e.clientX-drag[0])*.009;latitude=T.MathUtils.clamp(latitude+(e.clientY-drag[1])*.006,-1.05,1.35);drag=[e.clientX,e.clientY];};
  canvas.onpointerup=canvas.onpointercancel=()=>drag=null;
  function wheel(e){e.preventDefault();desiredDistance=T.MathUtils.clamp(desiredDistance*Math.exp(e.deltaY*.0014),1.15,6.9);}
  canvas.addEventListener('wheel',wheel,{passive:false});
  function size(){const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();}
  function frame(now){
    if(disposed)return;const dt=Math.min(.05,(now-prior)/1000);prior=now;if(auto)angle+=dt*.18;
    const blend=1-Math.exp(-dt*9);target.lerp(goal,blend);distance=T.MathUtils.lerp(distance,desiredDistance,blend);
    camera.position.set(target.x+distance*Math.cos(latitude)*Math.sin(angle),target.y+distance*Math.sin(latitude),target.z+distance*Math.cos(latitude)*Math.cos(angle));
    camera.lookAt(target);renderer.render(scene,camera);
    pins.forEach((p,i)=>{if(exploded.visible){p.hidden=true;return;}temp.fromArray(anchors[i]).project(camera);p.hidden=temp.z>1||Math.abs(temp.x)>.96||Math.abs(temp.y)>.93;
      p.style.left=((temp.x+1)*50)+'%';p.style.top=((1-temp.y)*50)+'%';p.classList.toggle('on',active===i);});
    raf=requestAnimationFrame(frame);
  }
  const watcher=new ResizeObserver(size);watcher.observe(canvas);
  dialog.addEventListener('close',()=>{
    disposed=true;cancelAnimationFrame(raf);watcher.disconnect();canvas.removeEventListener('wheel',wheel);
    canvas.onpointerdown=canvas.onpointermove=canvas.onpointerup=canvas.onpointercancel=null;
    for(const p of pieces)p.geometry.dispose();for(const [g,m] of guides){g.dispose();m.dispose();}mat.dispose();wireMaterial.dispose();env.dispose();
    renderer.dispose();
    // Re-create the canvas so the next study starts with a clean, available context.
    renderer.forceContextLoss();canvas.replaceWith(canvas.cloneNode(false));$('study').focus({preventScroll:true});
  },{once:true});
  mode(0);rotation(auto);$('endStudy').onclick=()=>dialog.close();dialog.showModal();size();raf=requestAnimationFrame(frame);
}
