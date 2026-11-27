import * as T from 'three';
import {KTX2Loader} from '../vendor/loaders/KTX2Loader.js';
import {decode} from './mesh.js';
import {objectMaterial} from './light.js';
import {PriorityQueue} from './via.js';

export class GalleryStore {
  constructor(renderer, manifest, cfg) {
    this.renderer=renderer;this.data=manifest;this.cfg=cfg;this.cache=new Map();this.serial=0;this.jobs=new Map();
    this.materials=new Map();
    this.box=new T.BoxGeometry();this.cylinder=new T.CylinderGeometry(.5,.5,1,80);this.events=[];
    if(!cfg.via)this.loadStone();
    this.ktx=new KTX2Loader().setTranscoderPath('./vendor/libs/basis/').setWorkerLimit(1).detectSupport(renderer);
    if(cfg.worker){
      this.worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});
      this.worker.onmessage=({data})=>{const job=this.jobs.get(data.id);this.jobs.delete(data.id);if(data.error)job.reject(Error(data.error));else job.resolve(data.mesh);};
      this.worker.onerror=e=>{this.jobs.forEach(job=>job.reject(Error(e.message)));this.jobs.clear();};
    }
  }
  loadStone(){
    this.stoneTexture??=new T.TextureLoader().loadAsync('./assets/basalt.jpg').then(tex=>{
      tex.colorSpace=T.SRGBColorSpace;tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.repeat.set(3,3);
      this.stone=tex;
      for(const key of ['floor','plinth','trim']){
        const mat=this.materials.get(key);
        if(mat){mat.map=tex;mat.bumpMap=tex;mat.needsUpdate=true;}
      }
    }).catch(error=>{this.stoneTexture=null;throw error;});
    // Control starts the shared texture before any room is requested.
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
  async texture(key){
    const src='./assets/'+key;let tex;
    if(this.cfg.ktx){
      try {tex=await this.ktx.loadAsync(src+'.ktx2');}
      catch(e){this.events.push({kind:'textureFallback',key,message:String(e)});}
    }
    if(!tex){tex=await new T.TextureLoader().loadAsync(src+'.png');tex.flipY=false;}
    tex.colorSpace=T.SRGBColorSpace;return tex;
  }
  mat(key,room){
    const color=this.data.palette[key];
    if(!this.materials.has(key)){
      const material=new T.MeshStandardMaterial({color,metalness:key==='brass'?.78:key==='plinth'?.28:.08,roughness:key==='brass'?.33:key==='floor'?.48:.73});
      if(['floor','plinth','trim'].includes(key)){material.map=this.stone;material.bumpMap=this.stone;material.bumpScale=.022;}
      if(key==='lamp'){material.emissive.set('#ffe1a5');material.emissiveIntensity=1.22;}
      this.materials.set(key,material);
    }
    return this.materials.get(key);
  }
  architecture(group,i){
    const groups=new Map(),dummy=new T.Object3D();
    for(const b of this.data.rooms[i].boxes){const batch=b.mat+"/"+b.shape;if(!groups.has(batch))groups.set(batch,[]);groups.get(batch).push(b);}
    for(const boxes of groups.values()){
      const key=boxes[0].mat,geometry=boxes[0].shape==="cyl"?this.cylinder:this.box;
      const mat=this.mat(key,i);
      if(this.cfg.instances){
        const mesh=new T.InstancedMesh(geometry,mat,boxes.length);
        boxes.forEach((b,j)=>{dummy.position.set(b.x,b.y,b.z);dummy.rotation.set(b.rx*Math.PI/180,b.ry*Math.PI/180,b.rz*Math.PI/180);dummy.scale.set(b.w,b.h,b.d);dummy.updateMatrix();mesh.setMatrixAt(j,dummy.matrix);});
        mesh.userData.surface=key;mesh.computeBoundingSphere();group.add(mesh);mesh.frustumCulled=this.cfg.cull;
        mesh.receiveShadow=true;mesh.castShadow=!['floor','joint','plaster','oak'].includes(key);
      }else{
        for(const b of boxes){const m=new T.Mesh(geometry,mat);m.position.set(b.x,b.y,b.z);m.rotation.set(b.rx*Math.PI/180,b.ry*Math.PI/180,b.rz*Math.PI/180);m.scale.set(b.w,b.h,b.d);m.frustumCulled=this.cfg.cull;m.userData.surface=key;m.receiveShadow=true;m.castShadow=!['floor','joint','plaster','oak'].includes(key);group.add(m);}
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
  exhibit(group, i, e, geometry, tex){
    const mat=objectMaterial(i,tex);mat.color.set(e.tint);
    const holder=new T.Group(),lod=new T.LOD(),lo=new T.Mesh(geometry,mat);
    lo.castShadow=true;lo.receiveShadow=true;lo.frustumCulled=this.cfg.cull;
    lod.addLevel(lo,0);holder.add(lod);
    holder.position.set(e.x,e.y,e.z);holder.rotation.y=e.rot;holder.scale.setScalar(e.s);group.add(holder);
    return {holder,lod,lo,base:e,loReady:false,hiReady:false};
  }
  mural(group, plate){
    const mural=new T.Mesh(new T.PlaneGeometry(15.4,7.7),new T.MeshBasicMaterial({
      map:plate,color:plate?0xe4e6db:0x253438
    }));
    mural.position.set(0,3.72,-8.84);group.add(mural);
    return mural.material;
  }
  async plate(room){
    const plate=await new T.TextureLoader().loadAsync('./assets/'+room.key+'-plate.jpg');
    plate.colorSpace=T.SRGBColorSpace;
    return plate;
  }
  async model(e, level, assetTimes){
    const times=assetTimes[e.variant];
    times[level+'FetchStart_ms']=performance.now();
    const model=await this.geometry(e.model,level);
    times[level+'Decoded_ms']=performance.now();
    return model;
  }
  upgrade(e, hi){
    const lo=e.lo.geometry;
    e.lo.geometry=hi;
    if(this.cfg.lod){
      const far=e.lo.clone();far.geometry=lo;e.lod.addLevel(far,8,.08);
    }
    e.hiReady=true;
  }
  async create(i, ranking){
    const room=this.data.rooms[i],group=new T.Group();
    const assetTimes=Array.from({length:room.exhibits.length},()=>({}));
    if(this.cfg.via)return this.stream(i,room,group,assetTimes,ranking);

    const models=level=>Promise.all(room.exhibits.map(e=>this.model(e,level,assetTimes)));
    const [lowModels,tex,plate]=await Promise.all([models('lo'),this.texture(room.key),this.plate(room)]);
    this.mural(group,plate);
    await this.loadStone();this.architecture(group,i);
    const exhibits=room.exhibits.map(e=>{
      const exhibit=this.exhibit(group,i,e,lowModels[e.variant],tex);
      exhibit.loReady=true;
      return exhibit;
    });
    const gallery={group,exhibits,lowModels,assetTimes,assetsReady:false};
    gallery.complete=models('hi').then(models=>{
      exhibits.forEach(e=>this.upgrade(e,models[e.base.variant]));
      gallery.assetsReady=true;
    });
    return gallery;
  }
  stream(i, room, group, assetTimes, ranking){
    const mural=this.mural(group,null), placeholder=new T.BufferGeometry();
    this.architecture(group,i);
    const exhibits=Array(room.exhibits.length),lowModels=Array(exhibits.length);
    for(const e of room.exhibits){
      const exhibit=this.exhibit(group,i,e,placeholder,null);
      exhibit.lo.visible=false;exhibit.lod.autoUpdate=false;
      exhibits[e.variant]=exhibit;
    }
    const gallery={group,exhibits,lowModels,assetTimes,assetsReady:false};
    const queue=new PriorityQueue(3);
    queue.add(0,async()=>{
      const tex=await this.texture(room.key);
      for(const e of exhibits){e.lo.material.map=tex;e.lo.material.needsUpdate=true;}
    });
    for(const {variant,inView} of ranking.ordered){
      const e=exhibits[variant];
      queue.add(inView?1:3,async()=>{
        const lo=await this.model(e.base,'lo',assetTimes);
        lowModels[variant]=lo;e.lo.geometry=lo;e.lo.visible=true;
        e.lod.autoUpdate=true;e.loReady=true;
      });
      queue.add(inView?2:4,async()=>this.upgrade(e,await this.model(e.base,'hi',assetTimes)));
    }
    queue.add(3,async()=>{
      mural.map=await this.plate(room);mural.color.setHex(0xe4e6db);mural.needsUpdate=true;
    });
    queue.add(3,()=>this.loadStone());
    gallery.complete=queue.run().then(()=>{gallery.assetsReady=true;});
    return gallery;
  }
}
