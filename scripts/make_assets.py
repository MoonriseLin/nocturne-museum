"""Author the twenty-one original study objects, their texture atlases and shared stage layouts."""
from pathlib import Path
import argparse, json, shutil, subprocess
from geometry import surface, lathe, sphere, ring, pack, rot
from pieces import side_model, side_catalog
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'web/assets'; UNITY=ROOT/'unity/Assets/Resources'
TAU=2*np.pi
HALLS=[
 ('星轨厅','Celestial Mechanics','星衡天球仪','Celestial Orrery','黄铜、深蓝珐琅','数道黄铜环围绕一颗蓝色星核倾斜交错。从正面看成同心圆，绕到侧面，才能分清各自的轨道。','orrery','#d8ae6b',
  ['经纬圆环','珐琅星核','车削底座'],['从环的侧缘能看到内外圈之间的空隙。','细金线按经纬方向划分球面。','观察多层收分如何把上部的视觉重量送到底座。']),
 ('青花厅','Porcelain Studies','海棠缠枝瓶','Cobalt Bloom','瓷胎、钴蓝纹饰','从瓶肩的莲瓣到腹部的缠枝，钴蓝纹样随曲率展开。转动瓶身，看一枝花如何接回起点。','porcelain','#84aee1',
  ['回折瓶口','腹部缠枝','圈足与弦纹'],['反折的口沿可以从上方看到内壁。','花叶绕着瓶腹接续成带，近看可见钴料深浅。','收窄的圈足托住宽腹。']),
 ('潮汐厅','Tidal Structures','潮汐之门','Tidal Passage','浅色石材、参数曲面','石带围绕中央的空腔扭转，一侧平顺，一侧层层起伏。从孔洞看过去，雕塑会为展厅取景。','tidal','#8fc9b6',
  ['桥顶','负空间','层理'],['环顶的纹路沿曲面方向连续过渡。','从孔洞看出去，背景成为造型的一部分。','侧缘的凹槽在斜光下形成连续阴影。'])
]

def instrument(high):
    around=116 if high else 38; section=12 if high else 6;center=[0,1.18,0]
    gold=(.01,.005,.97,.185);scale=(.005,.215,.99,.118);globe=(0,.355,1,.638)
    profile=[(.01,.005),(.39,.005),(.405,.04),(.40,.075),(.33,.09),(.33,.13),(.26,.15),(.2,.19),(.13,.22),(.11,.26),(.14,.28),(.14,.30),(.07,.33),(.07,.55)]
    parts=[surface(lathe(profile),around,38 if high else 20,gold)]
    orbits=[(.87,.027,.055,0,0,-12),(.79,.029,.044,28,54,22),(.72,.026,.042,66,-16,12),(.64,.019,.027,12,67,-32),(.925,.012,.012,83,8,14)]
    for j,(rad,w,d,x,y,z) in enumerate(orbits):
        parts.append(surface(ring(rad,w,d,rot(x,y,z),center),around,section,scale if j in [0,1] else gold))
    radius=.37;parts.append(surface(sphere(radius,center),around,40 if high else 18,globe))
    # Meridians, axis and the three satellites are part of the mesh in both engines.
    for angle in range(0,180,30):
        parts.append(surface(ring(radius+.003,.0045,.005,rot(0,angle,0),center),60 if high else 24,5,gold))
    for y in [-.70,.70]:
        parts.append(surface(sphere(.082,[0,1.18+y,0]),28 if high else 12,14 if high else 7,gold))
    for a in [.25,2.92,4.8]:
        loc=rot(83,8,14)@np.array([.925*np.cos(a),.925*np.sin(a),0])+center
        parts.append(surface(sphere(.072,loc),30 if high else 12,16 if high else 7,gold))
    return parts

def porcelain(high):
    profile=[(.005,0),(.32,.005),(.35,.06),(.31,.11),(.40,.21),(.58,.44),(.69,.78),(.67,1.06),(.54,1.34),(.32,1.51),(.235,1.58),(.215,1.77),(.24,1.91),(.32,1.985),(.315,2.02),(.265,2.03),(.205,1.95),(.173,1.77),(.025,1.55)]
    return [surface(lathe(profile),180 if high else 42,124 if high else 30)]

def sculpture(high):
    def ribbon(u,v):
        a=u*TAU;b=v*TAU
        r=.64+.06*np.sin(3*a)+(.21+.085*np.sin(2*a))*(1+.09*np.cos(8*b+3*a))*np.cos(b+.85*np.sin(2*a))
        return np.stack((r*np.cos(a),1.02+1.04*r*np.sin(a),.23*np.sin(2*a)+(.22+.055*np.cos(3*a))*np.sin(b+.85*np.sin(2*a))),-1)
    parts=[surface(ribbon,210 if high else 46,68 if high else 17)]
    return parts

def textures(idx):
    s=512;ry,rx=np.mgrid[:s,:s];x=rx/s;y=ry/s;rng=np.random.default_rng(981+idx)
    if idx==0:
        color=np.zeros((s,s,3))+[191,139,69];color[ry>=s*.35]=[29,76,105]
        color+=rng.normal(0,3,(s,s,1))+2.2*np.sin(ry[:,:,None]*2)
        im=Image.fromarray(np.uint8(np.clip(color,0,255)));d=ImageDraw.Draw(im)
        for j in range(120):
            xx=j*s/120;length=29 if j%10==0 else 20 if j%5==0 else 9
            d.line((xx,116,xx,116+length),fill=(78,50,28),width=2 if j%10==0 else 1)
        for yy in [112,113,149,150,164]:d.line((0,yy,s,yy),fill=(252,203,114))
        for j in range(12):d.line((j*s/12,183,j*s/12,s),fill=(109,149,145))
        for j in range(1,8):d.line((0,183+j*40,s,183+j*40),fill=(126,150,137))
        for j in range(300):
            xx=int(rng.uniform(0,s));yy=int(rng.uniform(184,s));a=rng.choice([1,1,1,2]);d.ellipse((xx,yy,xx+a,yy+a),fill=(197,191,143))
        return im
    if idx==1:
        texture=np.zeros((s,s,3))+[226,233,220];texture+=rng.normal(0,1.7,(s,s,1))
        im=Image.fromarray(np.uint8(np.clip(texture,0,255)));d=ImageDraw.Draw(im)
        ink=(30,66,107);blue=(54,99,148);light=(103,142,172)
        for y0 in [14,23,44,85,94,212,219,302,310,367,375,420,435,467,492]:
            d.line((0,y0,s,y0),fill=blue,width=3 if y0%2 else 2)
        for j in range(-1,9):
            cx=j*64+22;cy=155+(-1)**j*12
            path=[(cx-48+t,cy+17*np.sin(t/16)) for t in range(94)];d.line(path,fill=ink,width=3)
            for leaf in range(5):
                ang=leaf*TAU/5; tip=np.array([cx+14*np.cos(ang),cy+14*np.sin(ang)])
                center=np.array([cx,cy]);side=np.array([-np.sin(ang),np.cos(ang)])*7
                p=center+(tip-center)*.67;d.polygon([tuple(center),tuple(p+side),tuple(tip),tuple(p-side)],fill=blue)
            d.ellipse((cx-3,cy-3,cx+3,cy+3),fill=(195,171,100))
            for xx,yy,sg in [(cx+24,cy+18,1),(cx-26,cy-3,-1)]:
                d.polygon([(xx,yy),(xx+sg*13,yy-20),(xx+sg*13,yy-7),(xx+sg*6,yy)],fill=light)
        for yy,h,n in [(46,31,18),(225,67,14),(320,38,21),(380,32,16)]:
            for j in range(n+1):
                xx=s*j/n;w=s/n/2
                pts=[(xx+w*np.sin(a),yy+h*np.sin(a/2)**1.15) for a in np.linspace(0,TAU,46)]
                d.line(pts,fill=blue,width=2)
                d.line((xx,yy+3,xx,yy+h-4),fill=light,width=1)
        return im
    veins=np.sin(y*42+5*np.sin(x*10+y*5)+2*np.sin(x*31+y*11))
    shade=7*np.sin(y*18+3*np.sin(x*8))+rng.normal(0,2.3,(s,s))-22*np.exp(-abs(veins)*14)
    return Image.fromarray(np.uint8(np.clip(np.array([200,210,195])+shade[...,None],0,255)))

def architecture(i):
    boxes=[];exhibits=[]
    def b(mat,x,y,z,w,h,d,shape='box',rz=0,ry=0,rx=0):
        boxes.append(dict(mat=mat,x=float(x),y=float(y),z=float(z),w=float(w),h=float(h),d=float(d),shape=shape,rz=float(rz),ry=float(ry),rx=float(rx)))
    b('floor',0,-.14,0,16,.28,18)
    for x in np.arange(-8,8,2):b('joint',x,.004,0,.012,.008,18)
    for z in np.arange(-9,10,2):b('joint',0,.004,z,16,.008,.012)
    b('plaster',-8,3.2,0,.25,6.4,18);b('plaster',8,3.2,0,.25,6.4,18)
    for x in [-5.3,5.3]:b('plaster',x,3.15,-9,5.5,6.3,.22)
    # Each hall has its own architectural section: brass ribs, porcelain window bays, stepped stone fins.
    if i==0:
        for z in [-7.7,-4.65,-1.6,1.45,4.5,7.55]:
            for x in [-6.8,6.8]:
                b('oak',x,1.6,z,.32,3.2,.31);b('lamp',x*.975,1.5,z,.037,2.65,.065)
            for a in np.linspace(0,np.pi,29):
                b('brass',6.8*np.cos(a),3.2+3.0*np.sin(a),z,.77,.11,.16,rz=np.rad2deg(np.arctan2(3*np.cos(a),-6.8*np.sin(a))))
        for z in [-7.3,-5,-2.7,-.4,1.9,4.2,6.5]:
            b('oak',7.76,2.7,z,.14,5.4,.40)
    elif i==1:
        for z in np.arange(-8,9,2):
            for side in [-1,1]:
                x=side*7.65;b('brass',x,2.8,z,.14,5.6,.1)
                b('inlay',x-side*.02,2.35,z+.78,.13,3.2,1.30)
                for j in range(5):b('oak',x-side*.12,1.10+j*.63,z+.78,.11,.035,1.31)
                b('oak',x-side*.12,2.35,z+.78,.11,3.2,.035)
            b('oak',0,5.9,z,15.6,.20,.13)
    else:
        for z in np.arange(-8,9,.65):
            for side in [-1,1]:
                h=3.5+1.3*np.sin(.65*z+side)
                b('accent',side*(7.45-.25*np.sin(z)),h*.5,z,.48,h,.22)
        for x in np.arange(-7.5,8,1.55):b('oak',x,6,0,.11,.18,18)
    for x,z in [(-4.7,-5.6),(4.7,-5.6),(-5.5,-1.2),(5.5,-1.2),(-5.5,3.8),(5.5,3.8)]:
        b('plinth',x,.42,z,.98,.84,.98,'cyl');b('brass',x,.85,z,1.0,.025,1.0,'cyl')
        j=len(exhibits);exhibits.append(dict(x=x,y=.87,z=z,s=.59,rot=j*.55,variant=1+j))
    for mat,y,diam,h in [('plinth',.10,3.1,.20),('brass',.205,3.02,.025),('plinth',.45,2.87,.47),('trim',.705,2.89,.045),('brass',.741,2.80,.022)]:
        b(mat,0,y,0,diam,h,diam,'cyl')
    exhibits.insert(0,dict(x=0,y=.755,z=0,s=1.32,rot=.08 if i==0 else .28,variant=0))
    return boxes,exhibits

def main():
    p=argparse.ArgumentParser();p.add_argument('--basisu',required=True);args=p.parse_args()
    OUT.mkdir(exist_ok=True);UNITY.mkdir(exist_ok=True);rooms=[]
    for i,(name,en,title,english,medium,about,key,color,labels,notes) in enumerate(HALLS):
        for var in range(7):
            for level in ['lo','hi']:
                stem=key+('' if var==0 else str(var))+'_'+level
                pieces=side_model(i,var,level=='hi') if var else [instrument,porcelain,sculpture][i](level=='hi')
                blob=pack(pieces);(OUT/(stem+'.bin')).write_bytes(blob);(UNITY/(stem+'.bytes')).write_bytes(blob)
        tex=OUT/(key+'.png');textures(i).save(tex);shutil.copyfile(tex,UNITY/tex.name)
        subprocess.run([args.basisu,'-ktx2','-mipmap','-q','210','-file',str(tex),'-output_file',str(OUT/(key+'.ktx2'))],check=True,stdout=subprocess.DEVNULL)
        boxes,exhibits=architecture(i)
        anchors=[[(-.77,1.43,.12),(.10,1.17,.33),(.19,.14,.13)],[(.22,1.97,.13),(.32,.80,.55),(-.17,.10,.19)],[(-.29,1.74,.09),(.30,1.13,.18),(-.60,.63,.1)]]
        hero=dict(title=title,english=english,medium=medium,about=about,tint='#ffffff',labels=labels,notes=notes,
                  anchors=[dict(zip(('x','y','z'),a)) for a in anchors[i]])
        for n,(e,entry) in enumerate(zip(exhibits,[hero,*side_catalog[i]],strict=True)):
            e.update(entry)
            e.update(id=f'{["A","P","T"][i]}-{n+1:02d}',model=key+(str(n) if n else ''),medium=entry.get('medium',medium))
        rooms.append(dict(name=name,en=en,title=title,english=english,medium=medium,about=about,key=key,color=color,labels=labels,notes=notes,boxes=boxes,exhibits=exhibits))
    palette=dict(floor='#262a2b',joint='#635645',plaster='#23272b',plinth='#2c3232',trim='#3c4442',brass='#956e41',oak='#353331',accent='#46534d',lamp='#e0c287',inlay='#9caea7')
    output=json.dumps(dict(rooms=rooms,palette=palette),ensure_ascii=False,separators=(',',':'));(OUT/'museum.json').write_text(output);(UNITY/'museum.json').write_text(output)

if __name__=='__main__':main()
