// Generate a self-contained file:// preview while keeping the HTTP benchmark site untouched.
const fs=require('node:fs'),path=require('node:path');
const buildTool=require(process.env.ESBUILD||'esbuild');
const root=path.resolve(__dirname,'..'),web=path.join(root,'web');
const read=p=>fs.readFileSync(path.join(web,p),'utf8');
async function main(){
  const files={};
  for(const folder of ['assets','vendor/libs/basis']){
    for(const n of fs.readdirSync(path.join(web,folder))){
      if(!/\.(bin|png|jpg|json|ktx2|wasm|js)$/.test(n))continue;
      const p=folder+'/'+n;
      const mime={png:'image/png',jpg:'image/jpeg',js:'text/javascript',json:'application/json',wasm:'application/wasm'}[n.split('.').at(-1)]||'application/octet-stream';
      files[p]=[mime,fs.readFileSync(path.join(web,p)).toString('base64')];
    }
  }
  const opts={bundle:true,write:false,minify:true,format:'iife',target:'es2020',alias:{three:path.join(web,'vendor/three.js')}};
  const worker=(await buildTool.build({...opts,entryPoints:[path.join(web,'src/worker.js')]})).outputFiles[0].text;
  files['src/worker.js']=['text/javascript',Buffer.from(worker).toString('base64')];
  const plugin={name:'offline-files',setup(builder){
    builder.onLoad({filter:/src[\\/]main\.js$/},args=>{
      let js=fs.readFileSync(args.path,'utf8');
      js=js.replace("fetch('./assets/museum.json')","fetch(window.museumFile('./assets/museum.json'))");
      return {contents:"T.DefaultLoadingManager.setURLModifier(window.museumFile);\n"+js,resolveDir:path.dirname(args.path)};
    });
    builder.onLoad({filter:/src[\\/]gallery\.js$/},args=>{
      const js=fs.readFileSync(args.path,'utf8')
        .replace("new URL('./worker.js',import.meta.url),{type:'module'}","window.museumFile('src/worker.js')")
        .replace("fetch('./assets/'+key+'_'+level+'.bin')","fetch(window.museumFile('./assets/'+key+'_'+level+'.bin'))");
      return {contents:js,resolveDir:path.dirname(args.path)};
    });
  }};
  const bundle=(await buildTool.build({...opts,plugins:[plugin],entryPoints:[path.join(web,'src/main.js')]})).outputFiles[0].text;
  const registry='const embedded='+JSON.stringify(files)+';const objectURLs=new Map();window.museumFile=function(path){const key=path.replace(/^\\.\\//,"");if(!embedded[key])return path;if(!objectURLs.has(key)){const [mime,b64]=embedded[key];const raw=atob(b64);const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));objectURLs.set(key,URL.createObjectURL(new Blob([bytes],{type:mime})));}return objectURLs.get(key);};';
  let html=read('index.html').replace('<link rel="stylesheet" href="./style.css">','<style>'+read('style.css')+'</style>').replace(/<script type="importmap">.*?<\/script>/,'');
  const payload='<script>'+registry+'\n'+bundle.replace(/<\/script/gi,'<\\/script')+'</script>';
  html=html.replace('<script type="module" src="./src/main.js"></script>',()=>payload);
  const notices=fs.readdirSync(path.join(web,'vendor')).filter(k=>k.endsWith('LICENSE.txt')).map(k=>k+'\n'+read('vendor/'+k)).join('\n\n');
  html=html.replace('</body>',()=>'<script type="text/plain" id="third-party-licenses">'+notices+'</script></body>');
  fs.writeFileSync(path.join(root,'打开博物馆.html'),html);
}
main().catch(e=>{console.error(e);process.exitCode=1;});
