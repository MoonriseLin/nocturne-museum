// QMS1 stores positions and UVs as unsigned 16-bit values and normals as signed 16-bit.
export function decode(buffer) {
  const header = new DataView(buffer);
  if (header.getUint32(0) !== 0x514d5331) throw Error("无效的 QMS1 模型");
  const count = header.getUint32(4, true), indices = header.getUint32(8, true);
  if (buffer.byteLength !== 36 + count * 16 + indices * 2) throw Error("模型长度错误");
  const min = [], span = [];
  for (let j = 0; j < 3; j++) { min.push(header.getFloat32(12+4*j,true)); span.push(header.getFloat32(24+4*j,true)); }
  const qpos = new Uint16Array(buffer,36,count*3), qnorm = new Int16Array(buffer,36+count*6,count*3);
  const quv = new Uint16Array(buffer,36+count*12,count*2);
  const pos = new Float32Array(count*3), normal = new Float32Array(count*3), uv = new Float32Array(count*2);
  for (let i=0;i<pos.length;i++) { pos[i]=min[i%3]+span[i%3]*qpos[i]/65535; normal[i]=qnorm[i]/32767; }
  for (let i=0;i<uv.length;i++) uv[i]=quv[i]/65535;
  return {pos,normal,uv,index:new Uint16Array(buffer,36+count*16,indices)};
}
