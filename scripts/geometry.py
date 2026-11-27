"""Parametric mesh sampling and the shared QMS1 format."""
import struct
import numpy as np
TAU=2*np.pi

def surface(fn,nu,nv,atlas=(0,0,1,1),flip=False):
    u,v=np.meshgrid(np.linspace(0,1,nu+1),np.linspace(0,1,nv+1))
    pos=fn(u,v)
    du=fn(u+.0001,v)-fn(u-.0001,v)
    dv=fn(u,np.minimum(1,v+.0001))-fn(u,np.maximum(0,v-.0001))
    norm=np.cross(du,dv);norm/=np.maximum(1e-12,np.linalg.norm(norm,axis=-1,keepdims=True))
    a=np.arange(u.size).reshape(v.shape)[:-1,:-1];b=a+1;c=a+nu+1;d=c+1
    idx=np.stack((a,b,c,b,d,c),-1).reshape(-1,3)
    if flip: idx=idx[:,::-1];norm*=-1
    x,y,w,h=atlas
    return pos.reshape(-1,3),norm.reshape(-1,3),np.stack((x+u*w,y+v*h),-1).reshape(-1,2),idx

def pack(parts):
    pos=[];norm=[];uv=[];idx=[];offset=0
    for p,n,t,f in parts:
        pos.append(p);norm.append(n);uv.append(t);idx.append(f+offset);offset+=len(p)
    p=np.concatenate(pos);n=np.concatenate(norm);t=np.concatenate(uv);i=np.concatenate(idx)
    assert len(p)<65536 and np.isfinite(n).all()
    lo=p.min(0);span=np.maximum(1e-6,p.max(0)-lo)
    return (struct.pack('<4sII6f',b'QMS1',len(p),i.size,*lo,*span)+np.rint((p-lo)/span*65535).astype('<u2').tobytes()
        +np.rint(n*32767).astype('<i2').tobytes()+np.rint(np.clip(t,0,1)*65535).astype('<u2').tobytes()+i.astype('<u2').tobytes())

def lathe(profile):
    p=np.array(profile);t=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))];t/=t[-1]
    def fn(u,v):
        r=np.interp(v,t,p[:,0]);return np.stack((r*np.sin(u*TAU),np.interp(v,t,p[:,1]),r*np.cos(u*TAU)),-1)
    return fn

def rot(x,y,z):
    a,b,c=np.deg2rad([x,y,z]);ca,cb,cc=np.cos([a,b,c]);sa,sb,sc=np.sin([a,b,c])
    return np.array([[1,0,0],[0,ca,-sa],[0,sa,ca]])@np.array([[cb,0,sb],[0,1,0],[-sb,0,cb]])@np.array([[cc,-sc,0],[sc,cc,0],[0,0,1]])

def ring(radius,tube,depth,rotation,center):
    def fn(u,v):
        a=u*TAU;b=v*TAU;r=radius+tube*np.cos(b)
        return np.stack([r*np.cos(a),r*np.sin(a),depth*np.sin(b)],-1)@rotation.T+center
    return fn

def sphere(radius,center):
    def fn(u,v):
        a=u*TAU;b=(v-.5)*np.pi
        return radius*np.stack((np.cos(b)*np.sin(a),np.sin(b),np.cos(b)*np.cos(a)),-1)+center
    return fn

