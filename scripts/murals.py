"""Draw the three large exhibition plates. All cartography and engravings are original illustrations."""
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from math import cos,sin,pi
import shutil
BASE=Path(__file__).resolve().parents[1]
def plate(idx,key):
    W,H=1536,768; rng=np.random.default_rng(1193+idx);y,x=np.mgrid[:H,:W]
    color=[[18,38,47],[37,57,59],[24,49,47]][idx]
    glow=10*np.exp(-((x-810)/770)**2-((y-260)/560)**2)
    a=np.uint8(np.clip(np.array(color)+glow[...,None]+rng.normal(0,1.4,(H,W,1)),0,255));im=Image.fromarray(a);d=ImageDraw.Draw(im)
    warm=(159,134,89);line=(78,100,97);dark=(55,78,80)
    d.rectangle((24,24,W-25,H-25),outline=warm,width=2);d.rectangle((32,32,W-33,H-33),outline=dark,width=1)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',23)
    small=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',13)
    center=(780,366)
    if idx==0:
        for j in range(850):
            px,py=rng.uniform(40,W-40),rng.uniform(40,H-40);r=rng.choice([.5,.65,1,1,1.3,2.1])
            d.ellipse((px-r,py-r,px+r,py+r),fill=(int(72+25*r),int(92+25*r),int(96+22*r)))
            if r>2:d.line((px-4,py,px+4,py),fill=(145,151,128));d.line((px,py-4,px,py+4),fill=(145,151,128))
        for cx,cy,R in [(470,368,238),(1066,368,238)]:
            for r in [R-8,R,R+8,R+18]:d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=warm)
            for c in np.linspace(-.74,.74,5):
                w=R*(1-c*c)**.5;d.arc((cx-w,cy+c*R-24,cx+w,cy+c*R+24),0,180,fill=line)
            for frac in [.15,.43,.75]:d.ellipse((cx-frac*R,cy-R,cx+frac*R,cy+R),outline=dark)
            for j in range(180):
                angle=j*2*pi/180;l=12 if j%5==0 else 5
                d.line((cx+(R+18)*cos(angle),cy+(R+18)*sin(angle),cx+(R+18-l)*cos(angle),cy+(R+18-l)*sin(angle)),fill=warm)
            for k in range(10):
                p=np.array([cx,cy])+rng.uniform(-100,100,2)
                for j in range(4):
                    q=p+rng.uniform(-50,50,2)
                    if np.linalg.norm(q-[cx,cy])>R*.9:break
                    d.line([tuple(p),tuple(q)],fill=(103,139,140));d.ellipse((p[0]-2,p[1]-2,p[0]+2,p[1]+2),fill=(209,194,146));p=q
        title='PLANISPHAERIUM';caption='STUDIES OF CELESTIAL MOTION'
    elif idx==1:
        # Botanical stems with alternating veined leaves, as on a botanical folding screen.
        for stem in range(12):
            xx=100+stem*121;xx2=xx+rng.uniform(-72,72);yy=rng.uniform(95,290)
            t=np.linspace(0,1,70);X=xx*(1-t)+xx2*t+31*np.sin(t*6+stem);Y=670*(1-t)+yy*t
            d.line(list(zip(X,Y)),fill=(139,159,140),width=2)
            for j in range(8,60,8):
                sg=(-1)**(j//8);cx,cy=X[j],Y[j];end=(cx+sg*(45+rng.uniform(1,25)),cy-29)
                d.polygon([(cx,cy),(cx+sg*29,cy-33),end,(cx+sg*30,cy-9)],fill=(79,113,110))
                d.line((cx,cy,*end),fill=(162,165,131))
            for angle in np.linspace(0,2*pi,9)[:-1]:
                px=X[-1]+14*cos(angle);py=Y[-1]+12*sin(angle);d.ellipse((px-9,py-7,px+9,py+7),outline=(184,176,146),width=2)
        title='FLORE CERAMIQUE';caption='A FIELD STUDY IN COBALT'
    else:
        for j in range(124):
            X=np.linspace(36,W-37,400);Y=H*.5+3.2*(j-60)+62*np.sin(X/170+j*.026)+68*np.sin(X/295-j*.022)+19*np.sin(X/76+j*.08)
            d.line(list(zip(X,Y)),fill=warm if j%8==0 else (63,101,95),width=2 if j%8==0 else 1)
        title='MARE UNDARUM';caption='AN ATLAS OF MOVING WATER'
    d.text((W//2,49),title,font=font,fill=(196,181,149),anchor='mt',stroke_width=0)
    d.text((W//2,H-65),caption,font=small,fill=(174,167,139),anchor='mt')
    path=BASE/'web/assets'/f'{key}-plate.jpg';im.save(path,quality=89);shutil.copyfile(path,BASE/'unity/Assets/Resources'/f'{key}_plate.jpg')
def stone_tile():
    rng=np.random.default_rng(702);s=1024;y,x=np.mgrid[:s,:s]/s;P=2*pi
    warp=.14*np.sin(P*(3*x+y))+.1*np.cos(P*(x-4*y))
    fold=np.sin(P*(2*x-y+warp+.018*np.sin(P*(14*x+7*y))))
    tone=6*np.sin(P*(x+2*y))+4*np.sin(P*(7*x-3*y)) + rng.normal(0,4.5,(s,s))
    veins=19*np.exp(-abs(fold)*44)+7*np.exp(-abs(fold+.075)*65)
    img=Image.fromarray(np.uint8(np.clip(np.array([158,157,149])+tone[...,None]+veins[...,None],0,255)))
    path=BASE/'web/assets/basalt.jpg';img.save(path,quality=86);shutil.copyfile(path,BASE/'unity/Assets/Resources/basalt.jpg')
if __name__=='__main__':
    stone_tile()
    for i,key in enumerate(['orrery','porcelain','tidal']):plate(i,key)
