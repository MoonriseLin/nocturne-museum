import {decode} from './mesh.js';
self.onmessage = ({data:{id,buffer}}) => {
  try {
    const mesh=decode(buffer);
    self.postMessage({id,mesh},Object.values(mesh).map(a=>a.buffer));
  } catch(e) { self.postMessage({id,error:e.message}); }
};
