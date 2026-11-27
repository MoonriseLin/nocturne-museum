import * as T from 'three';

// A procedurally lit studio panorama. High-luminance rectangular softboxes produce
// readable reflections on metal even when the surrounding exhibition space is dark.
export function studioEnvironment(renderer,scene){
  const w=256,h=128,buffer=new Float32Array(w*h*4);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const u=x/w,v=y/h,i=(y*w+x)*4;
    const panel=(cx,cy,wx,wy)=>Math.exp(-((Math.sin((u-cx)*Math.PI)/wx)**6+((v-cy)/wy)**6));
    const warm=panel(.12,.68,.34,.14),cool=panel(.69,.57,.24,.19),rim=panel(.40,.75,.045,.17),horizon=.12*Math.exp(-((v-.53)**2)/.002);
    buffer[i]=.095+horizon+4.2*warm+2.6*cool+5*rim;
    buffer[i+1]=.12+horizon+3.3*warm+3.0*cool+4.8*rim;
    buffer[i+2]=.16+horizon+2.4*warm+3.8*cool+4.2*rim;buffer[i+3]=1;
  }
  const tex=new T.DataTexture(buffer,w,h,T.RGBAFormat,T.FloatType);tex.mapping=T.EquirectangularReflectionMapping;tex.needsUpdate=true;
  const pm=new T.PMREMGenerator(renderer),env=pm.fromEquirectangular(tex);scene.environment=env.texture;
  pm.dispose();tex.dispose();return env;
}
export function objectMaterial(room,tex){
  return new T.MeshPhysicalMaterial({map:tex,side:T.DoubleSide,
    roughness:[.28,.28,.46][room],metalness:[.76,.02,.05][room],clearcoat:[.35,.92,.16][room],clearcoatRoughness:.19,envMapIntensity:[1.22,.83,.74][room]});
}
export function lighting(scene,renderer){
  scene.background=new T.Color('#111b21');scene.fog=new T.FogExp2('#122027',.027);
  studioEnvironment(renderer,scene);
  scene.add(new T.HemisphereLight(0xe5f2fa,0x53463c,.82));
  const key=new T.DirectionalLight(0xffdfae,2.7);key.position.set(-3.9,7.8,4.8);key.castShadow=true;key.shadow.mapSize.set(1024,1024);
  Object.assign(key.shadow.camera,{left:-8,right:8,top:8,bottom:-8,far:32});key.shadow.camera.updateProjectionMatrix();key.shadow.normalBias=.014;key.shadow.bias=-.0001;scene.add(key);
  const rim=new T.DirectionalLight(0x9ddfff,2.0);rim.position.set(3.6,4.5,-3.8);scene.add(rim);
  const spot=new T.SpotLight(0xffe7c1,85,16,.43,.62,2);spot.position.set(-1.8,5.7,1.5);spot.target.position.set(0,1.1,0);scene.add(spot,spot.target);
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
}
