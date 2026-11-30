import * as T from 'three';
import {KTX2Loader} from '../vendor/loaders/KTX2Loader.js';
import {decode} from './mesh.js';
import {objectMaterial} from './light.js';
import {PriorityQueue} from './via.js';

const noArchitectureShadow = new Set(['floor','joint','plaster','oak']);

function place(object, box) {
  const {x,y,z,w,h,d,rx,ry,rz}=box;
  object.position.set(x,y,z);
  object.rotation.set(rx*Math.PI/180,ry*Math.PI/180,rz*Math.PI/180);
  object.scale.set(w,h,d);
}

function batchSections(boxes) {
  if(boxes.length<48)return [boxes];
  const front=[],back=[];
  for(const box of boxes)(box.z<0?back:front).push(box);
  return front.length>=8&&back.length>=8?[front,back]:[boxes];
}

function tintGeometry(geometry, tint) {
  const color=new T.Color(tint);
  const red=Math.round(color.r*65535),green=Math.round(color.g*65535),blue=Math.round(color.b*65535);
  const colors=new Uint16Array(geometry.getAttribute('position').count*3);
  for(let i=0;i<colors.length;i+=3){
    colors[i]=red;
    colors[i+1]=green;
    colors[i+2]=blue;
  }
  geometry.setAttribute('color',new T.BufferAttribute(colors,3,true));
}

export class GalleryStore {
  constructor(renderer, manifest, cfg) {
    this.data=manifest;this.cfg=cfg;this.cache=new Map();this.serial=0;this.jobs=new Map();
    this.materials=new Map();this.stoneMaterials=[];this.events=[];
    this.textureLoader=new T.TextureLoader();
    this.ktx=cfg.ktx?new KTX2Loader().setTranscoderPath('./vendor/libs/basis/').setWorkerLimit(1).detectSupport(renderer):null;
    this.box=new T.BoxGeometry();this.cylinder=new T.CylinderGeometry(.5,.5,1,80);
    if(!cfg.via)this.loadStone();
    if(cfg.worker){
      this.worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});
      this.worker.onmessage=({data})=>{const job=this.jobs.get(data.id);this.jobs.delete(data.id);if(data.error)job.reject(Error(data.error));else job.resolve(data.mesh);};
      this.worker.onerror=e=>{this.jobs.forEach(job=>job.reject(Error(e.message)));this.jobs.clear();};
    }
  }
  loadStone(){
    this.stoneTexture??=this.texture('basalt','jpg').then(tex=>{
      tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.repeat.set(3,3);
      this.stone=tex;
      for(const mat of this.stoneMaterials){
        mat.map=tex;mat.bumpMap=tex;mat.needsUpdate=true;
      }
      return tex;
    }).catch(error=>{this.stoneTexture=null;throw error;});
    this.stoneTexture.catch(()=>{});
    return this.stoneTexture;
  }
  async geometry(key,level){
    const response=await fetch('./assets/'+key+'_'+level+'.bin');if(!response.ok)throw Error(response.statusText);
    const buf=await response.arrayBuffer();
    let data;
    if(this.worker){const id=++this.serial;
      data=await new Promise((resolve,reject)=>{this.jobs.set(id,{resolve,reject});this.worker.postMessage({id,buffer:buf},[buf]);});
    }else data=decode(buf);
    const g=new T.BufferGeometry();
    for(const [name,attr,size] of [['position','pos',3],['normal','normal',3],['uv','uv',2]])g.setAttribute(name,new T.BufferAttribute(data[attr],size));
    g.setIndex(new T.BufferAttribute(data.index,1));g.computeBoundingSphere();return g;
  }
  async texture(key,extension='png'){
    const src='./assets/'+key;let tex;
    if(this.ktx){
      try {tex=await this.ktx.loadAsync(src+'.ktx2');}
      catch(e){this.events.push({kind:'textureFallback',key,message:String(e)});}
    }
    if(!tex){tex=await this.textureLoader.loadAsync(src+'.'+extension);tex.flipY=extension==='jpg';}
    tex.colorSpace=T.SRGBColorSpace;return tex;
  }
  architectureMaterial(key,tinted=false){
    const cacheKey=tinted?'painted':key;
    if(this.cfg.materials&&this.materials.has(cacheKey))return this.materials.get(cacheKey);
    const color=tinted?0xffffff:this.data.palette[key];
    const material=new T.MeshStandardMaterial({color,metalness:key==='brass'?.78:key==='plinth'?.28:.08,roughness:key==='brass'?.33:key==='floor'?.48:.73});
    if(['floor','plinth','trim'].includes(key)){
      material.map=this.stone??null;material.bumpMap=this.stone??null;material.bumpScale=.022;
      this.stoneMaterials.push(material);
    }
    if(key==='lamp'){material.emissive.set('#ffe1a5');material.emissiveIntensity=1.22;}
    if(this.cfg.materials)this.materials.set(cacheKey,material);
    return material;
  }
  architecture(group,i){
    const boxes=this.data.rooms[i].boxes;
    const geometryFor=box=>box.shape==='cyl'?this.cylinder:this.box;
    const add=(mesh,key)=>{
      mesh.userData.surface=key;
      mesh.receiveShadow=true;
      mesh.castShadow=!noArchitectureShadow.has(key);
      mesh.frustumCulled=this.cfg.cull;
      group.add(mesh);
    };
    if(!this.cfg.instances){
      for(const box of boxes){
        const mesh=new T.Mesh(geometryFor(box),this.architectureMaterial(box.mat));
        place(mesh,box);add(mesh,box.mat);
      }
      return;
    }
    const batches=new Map(),dummy=new T.Object3D(),color=new T.Color();
    for(const box of boxes){
      // These two finishes share PBR parameters and shadow flags. Floor and joints retain their picking tags.
      const materialKey=box.mat==='oak'?'plaster':box.mat;
      const key=materialKey+'/'+box.shape;
      if(!batches.has(key))batches.set(key,{materialKey,boxes:[]});
      batches.get(key).boxes.push(box);
    }
    for(const {materialKey,boxes:batch} of batches.values()){
      const painted=materialKey==='plaster';
      for(const section of batchSections(batch)){
        const mesh=new T.InstancedMesh(geometryFor(section[0]),this.architectureMaterial(materialKey,painted),section.length);
        for(const [j,box] of section.entries()){
          place(dummy,box);dummy.updateMatrix();mesh.setMatrixAt(j,dummy.matrix);
          if(painted)mesh.setColorAt(j,color.set(this.data.palette[box.mat]));
        }
        // Bound the transformed geometry before enclosing it in a sphere, especially for thin beams.
        mesh.computeBoundingBox();
        mesh.boundingSphere=mesh.boundingBox.getBoundingSphere(new T.Sphere());
        add(mesh,materialKey);
      }
    }
  }
  load(i, ranking) {
    if(!this.cache.has(i)){
      const task=Promise.resolve().then(()=>this.create(i,ranking)).then(gallery=>{
        gallery.complete.catch(()=>{if(this.cache.get(i)===task)this.cache.delete(i);});
        return gallery;
      }).catch(error=>{if(this.cache.get(i)===task)this.cache.delete(i);throw error;});
      this.cache.set(i,task);
    }
    return this.cache.get(i);
  }
  exhibit(group, i, e, geometry, shared, tex){
    const mat=shared??objectMaterial(i,tex);
    if(shared){
      if(geometry.attributes.position)tintGeometry(geometry,e.tint);
    }else{
      mat.color.set(e.tint);
    }
    const useLOD=this.cfg.lod;
    const holder=new T.Group(),lod=useLOD?new T.LOD():new T.Group(),lo=new T.Mesh(geometry,mat);
    lo.castShadow=true;lo.receiveShadow=true;lo.frustumCulled=this.cfg.cull;
    if(useLOD)lod.addLevel(lo,0);else lod.add(lo);
    holder.add(lod);
    holder.position.set(e.x,e.y,e.z);holder.rotation.y=e.rot;holder.scale.setScalar(e.s);group.add(holder);
    return {holder,lod,lo,base:e,loReady:false,hiReady:false};
  }
  mural(group, plate){
    const mural=new T.Mesh(new T.PlaneGeometry(15.4,7.7),new T.MeshBasicMaterial({
      map:plate,color:plate?0xe4e6db:0x253438
    }));
    mural.position.set(0,3.72,-8.84);mural.frustumCulled=this.cfg.cull;group.add(mural);
    return mural.material;
  }
  async plate(room){
    return this.texture(room.key+'-plate','jpg');
  }
  async model(e, level, assetTimes){
    const times=assetTimes[e.variant];
    times[level+'FetchStart_ms']=performance.now();
    const model=await this.geometry(e.model,level);
    times[level+'Decoded_ms']=performance.now();
    return model;
  }
  upgrade(e, hi, shared){
    if(shared)tintGeometry(hi,e.base.tint);
    const lo=e.lo.geometry;
    e.lo.geometry=hi;
    if(this.cfg.lod){
      const worldRadius=hi.boundingSphere.radius*e.base.s;
      const distance=T.MathUtils.clamp(worldRadius*8,4.8,12);
      const far=e.lo.clone();
      far.geometry=lo;
      far.visible=false;
      far.frustumCulled=this.cfg.cull;
      e.lod.addLevel(far,distance,.08);
    }
    e.hiReady=true;
  }
  async create(i, ranking){
    const room=this.data.rooms[i],group=new T.Group();
    const keys=room.exhibits.map(e=>e.model);
    const assetTimes=Array.from({length:room.exhibits.length},()=>({}));
    if(this.cfg.via&&ranking)return this.stream(i,room,keys,group,assetTimes,ranking);

    const useLOD=this.cfg.lod;
    const models=level=>Promise.all(room.exhibits.map(e=>this.model(e,level,assetTimes)));
    const [initialModels,tex,plate,socketPreview]=await Promise.all([
      models(useLOD?'lo':'hi'),
      this.texture(room.key),
      this.plate(room),
      !useLOD&&i===0?this.geometry(keys[0],'lo'):null
    ]);
    this.mural(group,plate);
    await this.loadStone();this.architecture(group,i);
    const shared=this.cfg.materials?objectMaterial(i,tex):null;
    if(shared)shared.vertexColors=true;
    const exhibits=room.exhibits.map(e=>{
      const exhibit=this.exhibit(group,i,e,initialModels[e.variant],shared,tex);
      exhibit.loReady=true;
      if(!useLOD)exhibit.hiReady=true;
      return exhibit;
    });
    if(!this.cfg.cull)group.traverse(object=>{object.frustumCulled=false;});
    const lowModels=useLOD?initialModels.map(model=>Promise.resolve(model)):[];
    if(socketPreview)lowModels[0]=Promise.resolve(socketPreview);
    const lowModel=variant=>{
      lowModels[variant]??=this.geometry(keys[variant],'lo').catch(error=>{delete lowModels[variant];throw error;});
      return lowModels[variant];
    };
    const gallery={
      group,exhibits,lowModels,lowModel,assetTimes,assetsReady:false,
      socketPreview:i===0?socketPreview??initialModels[0]:null
    };
    gallery.complete=useLOD?models('hi').then(highModels=>{
      exhibits.forEach(e=>this.upgrade(e,highModels[e.base.variant],shared));
      gallery.assetsReady=true;
    }):Promise.resolve().then(()=>{gallery.assetsReady=true;});
    gallery.complete.catch(()=>{});
    return gallery;
  }
  stream(i, room, keys, group, assetTimes, ranking){
    const useLOD=this.cfg.lod;
    const mural=this.mural(group,null), placeholder=new T.BufferGeometry();
    this.architecture(group,i);
    const shared=this.cfg.materials?objectMaterial(i,null):null;
    if(shared)shared.vertexColors=true;
    const exhibits=Array(room.exhibits.length), lowModels=Array(exhibits.length);
    for(const e of room.exhibits){
      const exhibit=this.exhibit(group,i,e,placeholder,shared,null);
      exhibit.lo.visible=false;
      if(useLOD)exhibit.lod.autoUpdate=false;
      exhibits[e.variant]=exhibit;
    }
    if(!this.cfg.cull)group.traverse(object=>{object.frustumCulled=false;});
    const lowModel=variant=>{
      if(lowModels[variant])return Promise.resolve(lowModels[variant]);
      lowModels[variant]=this.geometry(keys[variant],'lo').catch(error=>{delete lowModels[variant];throw error;});
      return lowModels[variant];
    };
    const gallery={group,exhibits,lowModels,lowModel,assetTimes,assetsReady:false,socketPreview:null};
    const queue=new PriorityQueue(3);
    queue.add(0,async()=>{
      const tex=await this.texture(room.key);
      if(shared){
        shared.map=tex;shared.needsUpdate=true;
      }else{
        for(const e of exhibits){e.lo.material.map=tex;e.lo.material.needsUpdate=true;}
      }
    });
    for(const {variant,inView} of ranking.ordered){
      const e=exhibits[variant];
      if(useLOD){
        queue.add(inView?1:3,async()=>{
          const lo=await this.model(e.base,'lo',assetTimes);
          if(shared)tintGeometry(lo,e.base.tint);
          lowModels[variant]=lo;
          if(i===0&&variant===0)gallery.socketPreview=lo;
          e.lo.geometry=lo;e.lo.visible=true;
          e.lod.autoUpdate=true;e.loReady=true;
        });
        queue.add(inView?2:4,async()=>this.upgrade(e,await this.model(e.base,'hi',assetTimes),shared));
      }else{
        queue.add(inView?1:3,async()=>{
          const hi=await this.model(e.base,'hi',assetTimes);
          if(shared)tintGeometry(hi,e.base.tint);
          e.lo.geometry=hi;e.lo.visible=true;
          e.loReady=true;e.hiReady=true;
        });
      }
    }
    if(!useLOD&&i===0){
      queue.add(3,async()=>{
        const lo=await this.geometry(keys[0],'lo');
        lowModels[0]=lo;gallery.socketPreview=lo;
      });
    }
    queue.add(3,async()=>{
      mural.map=await this.plate(room);mural.color.setHex(0xe4e6db);mural.needsUpdate=true;
    });
    queue.add(3,()=>this.loadStone());
    gallery.complete=queue.run().then(()=>{gallery.assetsReady=true;});
    gallery.complete.catch(()=>{});
    return gallery;
  }
}
