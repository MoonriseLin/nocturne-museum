import * as T from 'three';
import {KTX2Loader} from '../vendor/loaders/KTX2Loader.js';
import {decode} from './mesh.js';
import {objectMaterial} from './light.js';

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
    this.materials=new Map();this.events=[];
    this.textureLoader=new T.TextureLoader();
    this.ktx=cfg.ktx?new KTX2Loader().setTranscoderPath('./vendor/libs/basis/').setWorkerLimit(1).detectSupport(renderer):null;
    this.stoneTexture=this.texture('basalt','jpg').then(tex=>{
      tex.wrapS=tex.wrapT=T.RepeatWrapping;tex.repeat.set(3,3);this.stone=tex;
    });
    this.box=new T.BoxGeometry();this.cylinder=new T.CylinderGeometry(.5,.5,1,80);
    if(cfg.worker){
      this.worker=new Worker(new URL('./worker.js',import.meta.url),{type:'module'});
      this.worker.onmessage=({data})=>{const job=this.jobs.get(data.id);this.jobs.delete(data.id);if(data.error)job.reject(Error(data.error));else job.resolve(data.mesh);};
      this.worker.onerror=e=>{this.jobs.forEach(job=>job.reject(Error(e.message)));this.jobs.clear();};
    }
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
    if(this.materials.has(cacheKey))return this.materials.get(cacheKey);
    const color=tinted?0xffffff:this.data.palette[key];
    const material=new T.MeshStandardMaterial({color,metalness:key==='brass'?.78:key==='plinth'?.28:.08,roughness:key==='brass'?.33:key==='floor'?.48:.73});
    if(['floor','plinth','trim'].includes(key)){material.map=this.stone;material.bumpMap=this.stone;material.bumpScale=.022;}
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
  load(i) {
    if(!this.cache.has(i)){
      const task=this.create(i).catch(e=>{this.cache.delete(i);throw e;});
      this.cache.set(i,task);
    }return this.cache.get(i);
  }
  async create(i){
    const room=this.data.rooms[i], group=new T.Group();
    const keys=room.exhibits.map(e=>e.model);
    const useLOD=this.cfg.lod;
    const [models,tex,plate,socketPreview]=await Promise.all([
      Promise.all(keys.map(key=>this.geometry(key,useLOD?'lo':'hi'))),
      this.texture(room.key),this.texture(room.key+'-plate','jpg'),
      !useLOD&&i===0?this.geometry(keys[0],'lo'):null
    ]);
    const mural=new T.Mesh(new T.PlaneGeometry(15.4,7.7),new T.MeshBasicMaterial({map:plate,color:0xe4e6db}));
    mural.position.set(0,3.72,-8.84);group.add(mural);
    await this.stoneTexture;this.architecture(group,i);
    const shared=this.cfg.materials?objectMaterial(i,tex):null;
    if(shared)shared.vertexColors=true;
    const exhibits=room.exhibits.map(e=>{
      const mat=shared??objectMaterial(i,tex),geometry=models[e.variant];
      if(shared)tintGeometry(geometry,e.tint);else mat.color.set(e.tint);
      const holder=new T.Group(),lod=useLOD?new T.LOD():new T.Group(),m=new T.Mesh(geometry,mat);
      m.castShadow=true;m.receiveShadow=true;
      if(useLOD)lod.addLevel(m,0);else lod.add(m);
      holder.add(lod);holder.position.set(e.x,e.y,e.z);holder.rotation.y=e.rot;holder.scale.setScalar(e.s);group.add(holder);
      return {holder,lod,lo:m,base:e};
    });
    if(!this.cfg.cull)group.traverse(object=>{object.frustumCulled=false;});
    const complete=useLOD?Promise.all(keys.map(key=>this.geometry(key,'hi'))).then(highModels=>{
      for(const e of exhibits){
        const hi=highModels[e.base.variant];
        if(shared)tintGeometry(hi,e.base.tint);
        const worldRadius=hi.boundingSphere.radius*e.base.s;
        const distance=T.MathUtils.clamp(worldRadius*8,4.8,12);
        const far=e.lo.clone();
        far.visible=false;
        e.lo.geometry=hi;
        e.lod.addLevel(far,distance,.08);
      }
    }):Promise.resolve();
    complete.catch(()=>{});
    const lowModels=useLOD?models.map(model=>Promise.resolve(model)):[];
    if(socketPreview)lowModels[0]=Promise.resolve(socketPreview);
    const lowModel=variant=>{
      lowModels[variant]??=this.geometry(keys[variant],'lo').catch(error=>{delete lowModels[variant];throw error;});
      return lowModels[variant];
    };
    return {group,exhibits,complete,lowModel,socketPreview:i===0?socketPreview??models[0]:null};
  }
}
