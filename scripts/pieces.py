"""The eighteen side exhibits. Coordinates are in the local space of the display object."""
import numpy as np
from geometry import TAU, surface, lathe, rot, ring, sphere

GOLD=(.01,.01,.97,.16)
ETCH=(.005,.215,.99,.118)
BLUE=(0,.355,1,.638)
PLAIN=(0,0,1,1)

def place(fn, center=(0,0,0), scale=(1,1,1), matrix=None):
    basis=np.eye(3) if matrix is None else matrix
    return lambda u,v: (fn(u,v)*scale)@basis.T+center

def pipe(path,radius,ref=(0,0,1)):
    """Sweep a circular tube around an arbitrary centerline."""
    def fn(u,v):
        p=path(v);t=path(np.minimum(1,v+.0001))-path(np.maximum(0,v-.0001))
        t/=np.maximum(1e-12,np.linalg.norm(t,axis=-1,keepdims=True))
        x=np.cross(t,ref);x/=np.maximum(1e-12,np.linalg.norm(x,axis=-1,keepdims=True))
        z=np.cross(t,x);angle=u[...,None]*TAU
        r=radius(v) if callable(radius) else np.full_like(v,radius)
        return p+r[...,None]*(np.cos(angle)*x+np.sin(angle)*z)
    return fn

def xyz(x,y,z):
    return np.stack(np.broadcast_arrays(x,y,z),axis=-1)

class Builder:
    def __init__(self,high,material=PLAIN):
        self.parts=[];self.n=96 if high else 28;self.m=42 if high else 14;self.material=material
    def add(self,fn,atlas=None,n=None,m=None):
        self.parts.append(surface(fn,n or self.n,m or self.m,atlas or self.material))
    def turned(self,profile,atlas=None,**placement):
        self.add(place(lathe(profile),**placement),atlas)
    def ball(self,r,center,atlas=None,scale=(1,1,1)):
        self.add(place(sphere(r,[0,0,0]),center,scale),atlas,self.n//2,self.m//2)
    def tube(self,path,r,atlas=None,ref=(0,0,1)):
        self.add(pipe(path,r,ref),atlas,self.m//2,self.n)
    def rod(self,a,b,r,atlas=None):
        a,b=np.array(a),np.array(b);direction=b-a
        ref=np.eye(3)[np.argmin(abs(direction))]
        self.add(pipe(lambda v:a+v[...,None]*direction,r,ref),atlas,self.m//2,3)
    def hoop(self,r,w,d,center,angles=(0,0,0),atlas=None):
        self.add(ring(r,w,d,rot(*angles),center),atlas,self.n,self.m//2)
    def disk(self,center,r,h,atlas=None,angles=(0,0,0)):
        self.turned([(.001,0),(r*.94,0),(r,.016),(r,max(.021,h-.014)),(r*.93,h),(.001,h)],atlas,
                    center=center,matrix=rot(*angles))

def sundial(b):
    b.disk((0,0,0),.63,.12);b.turned([(.25,.1),(.17,.22),(.17,.63),(.36,.70)])
    R=rot(53,0,0);c=np.array([0,.79,0])
    b.disk(c,.78,.095,ETCH,(53,0,0))
    def pt(x,y,z):return np.array([x,y,z])@R.T+c
    for a in np.linspace(0,TAU,24,endpoint=False):
        b.rod(pt(.59*np.cos(a),.102,.59*np.sin(a)),pt(.73*np.cos(a),.102,.73*np.sin(a)),.011,BLUE)
    b.rod(pt(0,.08,0),pt(0,.80,-.26),.034)
    b.rod(pt(0,.80,-.26),pt(0,.08,.32),.024)
    b.rod(pt(0,.08,.32),pt(0,.08,-.02),.024)

def telescope(b):
    top=(0,.99,0)
    for a in np.linspace(0,TAU,3,endpoint=False):
        b.rod((.68*np.cos(a),.025,.68*np.sin(a)),top,.043)
    b.ball(.13,top);v=np.array([.80,.53,.12]);v/=np.linalg.norm(v)
    a=np.array([0,1.18,0])-v*.76
    for lo,hi,r,t in [(0,.35,.09,GOLD),(.32,1.1,.13,BLUE),(1.06,1.49,.17,GOLD),(1.46,1.58,.21,ETCH)]:
        b.rod(a+v*lo,a+v*hi,r,t)
    b.ball(.20,a+v*1.57,BLUE,scale=(.56,.88,1))
    b.ball(.082,a,BLUE)

def hourglass(b):
    for y in [0,1.66]:b.disk((0,y,0),.50,.10,ETCH)
    for a in np.linspace(0,TAU,3,endpoint=False):
        x=.42*np.cos(a);z=.42*np.sin(a);b.rod((x,.07,z),(x,1.70,z),.034)
        for y in [.14,1.60]:b.ball(.056,(x,y,z))
    b.turned([(.01,.10),(.28,.12),(.34,.22),(.34,.37),(.25,.54),(.055,.82),
              (.055,.92),(.24,1.18),(.34,1.43),(.32,1.58),(.23,1.65),(.01,1.65)],BLUE)
    b.hoop(.068,.022,.024,(0,.87,0),(90,0,0))

def astrolabe(b):
    b.disk((0,0,0),.43,.12);b.rod((0,.1,0),(0,.39,0),.09)
    b.disk((0,.96,-.052),.68,.065,BLUE,(90,0,0))
    for rad in [.68,.56,.40]:b.hoop(rad,.024,.025,(0,.96,.04),atlas=ETCH)
    for off,rr in [(-.23,.29),(.23,.29),(0,.36)]:b.hoop(rr,.021,.024,(off,1.0,.082))
    for a in np.linspace(0,TAU,16,endpoint=False):
        b.rod((.59*np.cos(a),.96+.59*np.sin(a),.065),(.656*np.cos(a),.96+.656*np.sin(a),.065),.012)
    b.rod((-.49,.65,.12),(.49,1.27,.12),.029);b.ball(.074,(0,.96,.135))
    b.hoop(.13,.028,.026,(0,1.76,0))

def planets(b):
    b.disk((0,0,0),.45,.11,ETCH);b.rod((0,.08,0),(0,1.73,0),.054)
    for j,(y,x,z,rr) in enumerate([(.51,-.63,.12,.18),(.82,.70,-.13,.22),(1.13,-.48,-.22,.135),(1.45,.49,.23,.14)]):
        b.rod((0,y,0),(x,y+.07,z),.025);b.ball(rr,(x,y+.07,z),BLUE if j%2==0 else GOLD)
        b.ball(.077,(0,y,0)); 
    b.ball(.19,(0,1.82,0),BLUE);b.hoop(.31,.019,.024,(.70,.89,-.13),(74,0,12))

def quadrant(b):
    b.disk((0,0,0),.40,.11);b.rod((0,.08,0),(0,.54,0),.08)
    x0,y0=-.56,.52;radius=1.30
    for r in [radius,radius-.11,.53]:
        b.tube(lambda v,r=r:xyz(x0+r*np.cos(v*np.pi/2),y0+r*np.sin(v*np.pi/2),0*v),.033,ETCH)
    for j,a in enumerate(np.linspace(0,np.pi/2,13)):
        inner=0 if j%3==0 else radius-.14
        b.rod((x0+inner*np.cos(a),y0+inner*np.sin(a),0),(x0+radius*np.cos(a),y0+radius*np.sin(a),0),.019)
    b.rod((x0,y0,.06),(.40,1.22,.06),.037);b.ball(.087,(x0,y0,.07),BLUE)

def jar(b):
    b.turned([(.003,.01),(.33,.01),(.42,.12),(.60,.29),(.65,.63),(.58,.99),(.40,1.18),(.33,1.20),(.32,1.24),(.01,1.24)])
    b.turned([(.01,1.24),(.42,1.24),(.45,1.29),(.34,1.38),(.15,1.45),(.08,1.48),(.01,1.49)])
    b.ball(.094,(0,1.53,0))

def petal_bowl(b):
    base=lathe([(.01,.008),(.27,.008),(.28,.09),(.20,.13),(.46,.20),(.67,.39),(.81,.64),(.87,.75),(.83,.77),(.75,.61),(.60,.41),(.30,.23),(.01,.21)])
    def fn(u,v):
        p=base(u,v);mask=np.clip((p[...,1]-.12)/.64,0,1)
        lobes=np.cos(TAU*10*u)*mask
        p[...,0]*=1+.055*lobes;p[...,2]*=1+.055*lobes;p[...,1]+=.047*lobes*mask**2
        return p
    b.add(fn,n=b.n*2)

def teapot(b):
    b.turned([(.01,.01),(.31,.01),(.35,.10),(.50,.23),(.57,.48),(.52,.72),(.33,.89),(.31,.94),(.02,.94)])
    b.turned([(.01,.93),(.34,.93),(.34,.98),(.16,1.08),(.02,1.09)])
    b.ball(.068,(0,1.12,0))
    b.tube(lambda t:xyz(-.4-.45*np.sin(t*np.pi),.50+.35*np.cos(t*np.pi),0*t),.072)
    path=lambda t:xyz(.42+.62*t,.36+.56*t**1.35+.08*np.sin(t*TAU),0*t)
    b.tube(path,lambda t:.17-.10*t);b.tube(path,lambda t:.14-.097*t)

def moonflask(b):
    b.disk((0,0,0),.32,.1);b.ball(.65,(0,.74,0),scale=(1,1,.44))
    b.turned([(.20,1.24),(.16,1.42),(.13,1.57),(.19,1.63),(.18,1.69),(.13,1.69),(.10,1.52)])
    for s in [-1,1]:
        b.tube(lambda t,s=s:xyz(s*(.16+.22*np.sin(np.pi*t)),1.50-.31*t,0*t),.044)

def gourd(b):
    b.turned([(.01,.01),(.28,.01),(.33,.08),(.47,.20),(.57,.46),(.55,.68),(.40,.89),(.19,.99),
              (.18,1.07),(.32,1.18),(.38,1.36),(.33,1.54),(.16,1.67),(.12,1.78),
              (.14,1.85),(.10,1.87),(.08,1.76),(.01,1.65)])

def square_pot(b):
    base=lathe([(.01,.01),(.43,.01),(.43,.075),(.39,.13),(.44,1.13),(.47,1.19),(.47,1.25),(.40,1.25),(.37,.18),(.01,.16)])
    def fn(u,v):
        p=base(u,v);a=TAU*u+.22
        d=(abs(np.sin(a))**10+abs(np.cos(a))**10)**.1
        radius=np.hypot(p[...,0],p[...,2]);p[...,0]=radius*np.sin(a)/d
        p[...,2]=radius*np.cos(a)/d
        return p
    b.add(fn,n=b.n*2)

def nautilus(b):
    def fn(u,v):
        a=.45+TAU*1.48*v;r=.083*np.exp(2.06*v);thick=.025+.20*v**2
        fold=1+.068*np.cos(v*TAU*30)
        return xyz((r+thick*fold*np.cos(TAU*u))*np.cos(a),.82+(r+thick*fold*np.cos(TAU*u))*np.sin(a),thick*1.28*fold*np.sin(TAU*u))
    b.add(fn,n=b.m,m=b.n*2)
    b.turned([(.02,0),(.40,0),(.42,.07),(.31,.13),(.12,.23),(.09,.49)])

def basalt(b):
    for x,z,h,r in [(-.42,.12,.86,.26),(0,0,1.67,.30),(.42,-.12,1.20,.25),(-.27,-.32,1.36,.24),(.19,.32,.72,.24)]:
        # Each face of the basalt prism has its own hard normal.
        for j in range(6):
            a=(j+.5)*TAU/6;c=(j+1.5)*TAU/6
            left=np.array([r*np.cos(a),r*np.sin(a)]);right=np.array([r*np.cos(c),r*np.sin(c)])
            def face(u,v,left=left,right=right):
                q=right+(left-right)*u[...,None];return xyz(x+q[...,0],v*h,z+q[...,1])
            b.add(face,n=2,m=b.m//2)
            def cap(u,v,left=left,right=right):
                q=(left+(right-left)*u[...,None])*v[...,None]
                return xyz(x+q[...,0],h+.035*(1-v),z+q[...,1])
            b.add(cap,n=2,m=3)

def breaker(b):
    # A shell with two skins joined around the lip and the sides.
    def skin(u,v,offset):
        a=-1.27+3.55*v;r=.61+.13*np.cos(TAU*(u-.5))
        return xyz((u-.5)*(1.48-.36*v),.72+(r+offset)*np.sin(a)+.16*u,(r+offset)*np.cos(a)+.12*np.sin(u*TAU))
    for offset in [0,-.098]:b.add(lambda u,v,o=offset:skin(u,v,o),n=b.n,m=b.m)
    for edge in [0,1]:
        b.add(lambda u,v,e=edge:skin(u,e+0*u,-.098*v),n=b.n,m=3)
        b.add(lambda u,v,e=edge:skin(e+0*v,u,-.098*v),n=b.m,m=3)

def cairn(b):
    for x,y,z,rx,ry,rz,tilt in [(0,.24,0,.71,.25,.37,-3),(-.14,.57,0,.51,.16,.30,9),(.06,.85,.01,.58,.17,.33,-7),(.18,1.12,0,.32,.14,.24,14),(.09,1.34,0,.17,.105,.14,-10)]:
        b.add(place(sphere(1,(0,0,0)),(x,y,z),(rx,ry,rz),rot(0,0,tilt)),n=b.n//2,m=b.m//2)

def scallop(b):
    def skin(u,v,side):
        a=(u-.5)*2.20;l=.10+1.36*v
        rip=.056*np.cos(14*np.pi*u)*v
        return xyz(.90*l*np.sin(a),.14+l*np.cos(a)+rip,.24*np.sin(v*np.pi)+rip+side*(.04+.05*v))
    for side in [-1,1]:b.add(lambda u,v,s=side:skin(u,v,s),n=b.n*2,m=b.m)
    for e in [0,1]:
        b.add(lambda u,v,e=e:skin(u,e+0*u,2*v-1),n=b.n*2,m=3)
        b.add(lambda u,v,e=e:skin(e+0*v,u,2*v-1),n=b.m,m=3)
    b.disk((0,0,0),.29,.17)

def helix(b):
    for phase in [0,np.pi]:
        def path(t,p=phase):return xyz(.32*np.cos(t*TAU*1.24+p),.16+1.55*t,.32*np.sin(t*TAU*1.24+p))
        b.tube(path,lambda t:.105+.055*np.sin(t*np.pi))
        b.ball(.107,path(np.array(1.)))
    b.disk((0,0,0),.52,.16)

FAMILIES=((sundial,telescope,hourglass,astrolabe,planets,quadrant),
          (jar,petal_bowl,teapot,moonflask,gourd,square_pot),
          (nautilus,basalt,breaker,cairn,scallop,helix))

def side_model(hall,number,high):
    builder=Builder(high,GOLD if hall==0 else PLAIN)
    FAMILIES[hall][number-1](builder)
    return builder.parts

def item(title,english,about,color,details):
    return dict(title=title,english=english,about=about,tint=color,
                labels=[d[0] for d in details],notes=[d[1] for d in details],
                anchors=[dict(zip(('x','y','z'),d[2])) for d in details])

side_catalog=[
 [item('斜盘日晷','Inclined Sundial','晷盘向后倾斜，三角晷针立在放射状刻线上方。绕到侧面，可以看清针尖离开盘面的高度。','#f3d4a4',[
     ('晷针','两根斜杆在针尖相接，投影落入下方的刻线区。',(0,1.45,.48)),('时刻线','深色短线沿盘缘排成一周。',(.63,.88,.05)),('支柱','短柱承起倾斜的晷面。',(0,.40,0))]),
  item('三脚望远镜','Tripod Telescope','长镜筒架在三脚支座上。沿镜筒看去，目镜、蓝色筒身和加宽的物镜环依次展开。','#e3c8a2',[
     ('物镜环','最宽的金属套圈保护前端镜面。',(.65,1.60,.10)),('伸缩镜筒','深色长筒嵌在两道黄铜套口之间。',(.01,1.18,0)),('三脚架','三条细腿从接头散向地面。',(.46,.32,0))]),
  item('三柱星漏','Enamel Hourglass','三根黄铜柱夹住上下两块圆盘。蓝色双锥在腰部相接，以沙漏的轮廓表现时间的流动。','#c5d9ea',[
     ('束腰','两段珐琅曲面在金环内收至最窄。',(0,.87,.06)),('护柱','细直柱与转折的内胆互相衬托。',(.42,.96,0)),('顶盖','平圆盘扣住三根护柱。',(0,1.73,.30))]),
  item('悬环星盘','Suspended Astrolabe','正面是一层层细环和横跨盘心的指针，转过九十度，便能看到星盘薄如圆片。','#e8c497',[
     ('悬环','顶部小环与大圆盘相切。',(0,1.88,0)),('指针','斜杆穿过圆心的铆钉。',(.31,1.16,.12)),('刻度盘','金色外圈围住深蓝底盘。',(.58,.74,.05))]),
  item('行星悬臂架','Planetary Mobile','不同高度的横臂把球体挑到细轴两侧。找出唯一带环的行星，再转动观察它与顶球的遮挡关系。','#efc883',[
     ('环形行星','小环斜套在右侧最大的一颗球上。',(.70,.89,-.13)),('悬臂','细杆从立轴伸向左侧蓝球。',(-.33,.55,.06)),('顶球','最高的蓝球直接落在立轴上。',(0,1.82,0))]),
  item('子午测角弧','Meridian Quadrant','两条直边和四分之一圆弧围成扇面。长辐条分割扇区，短线只刻在外缘。','#d2c6a4',[
     ('测角弧','两道并行圆弧沿扇形外缘延伸。',(.36,1.44,0)),('枢轴','斜指杆从扇形顶点出发。',(-.56,.52,.07)),('长辐条','长杆连接圆心与弧形标尺。',(.03,1.10,0))])],
 [item('云肩盖罐','Cloud-Collar Jar','宽肩短颈的罐身托着一顶浅盖。盖沿略向外挑，球形盖钮把视线收回中线。','#fff0d4',[
     ('珠钮','圆珠形盖钮高出盖顶。',(0,1.53,0)),('盖沿','盖沿与罐颈之间留出清晰的接缝。',(.40,1.28,0)),('鼓腹','腹部在中段最宽。',(.26,.64,.56))]),
  item('十瓣莲口碗','Lotus Bowl','碗口沿十个花瓣起伏，花瓣从口沿逐渐收向小圈足。从上方俯看，可以数清瓣数。','#e1f0eb',[
     ('莲瓣口','波状口沿围成十瓣。',(.80,.73,0)),('碗心','内壁向中心浅浅下凹。',(0,.21,0)),('圈足','细小圈足与开张口沿形成宽窄对照。',(.22,.07,.08))]),
  item('侧把流云壶','Cloud-Spout Teapot','一边是上扬的细流，另一边是弓形把手。转到侧面，能看见壶嘴与把手如何平衡圆腹。','#f2eee1',[
     ('壶流','流口高出壶腹并向外收细。',(1.03,.91,0)),('弓把','弯把围出手指可穿过的空隙。',(-.83,.50,0)),('壶盖','小珠钮压在弧形盖面上。',(0,1.10,0))]),
  item('双耳抱月扁壶','Moon Flask','正面近似一轮满月，侧面却很薄。两道小耳从颈侧弯回肩部。','#d9e8fc',[
     ('扁腹','宽圆腹的前后深度远小于直径。',(0,.75,.28)),('双耳','细耳围出贴近肩颈的小孔。',(.37,1.34,0)),('短颈','细颈从宽肩上方伸出。',(0,1.60,.14))]),
  item('束腰葫芦瓶','Double-Gourd Vase','上下两个鼓腹由紧束的腰相连。下腹宽而沉，上腹小而高，轮廓在瓶口又收细一次。','#e6edd6',[
     ('上腹','上半部接近圆形。',(.24,1.37,.24)),('束腰','两道曲线在此处相切收窄。',(.18,1.02,0)),('下腹','下腹承担整件器物最大的体量。',(.35,.50,.43))]),
  item('四棱青花笔筒','Square Brush Pot','笔筒以四面直壁围出深腔，四角略圆。绕过转角，连续的青花带会从一面折到另一面。','#d5e6ee',[
     ('方口','宽口留下四个柔和的转角。',(.42,1.23,.38)),('直壁','相邻两面在竖向棱线上相接。',(.40,.69,.40)),('底台','底边比筒身略宽。',(.37,.07,.32))])],
 [item('鹦鹉螺旋碑','Nautilus Spiral','一条逐渐变粗的螺管由内向外舒展，管表短肋随旋径拉开。底部以矮座承托。','#e8c5a1',[
     ('外螺口','外圈最粗，横截面在末端可见。',(-.83,.59,.02)),('内旋','螺管向内收成紧密的小圈。',(.07,.87,.06)),('石座','低矮的圆座向上收成托柱。',(.19,.11,.09))]),
  item('六棱玄武簇','Basalt Cluster','五根高低不一的六棱柱聚在一起。光线扫过平面时，柱与柱的分界比在顶面更鲜明。','#73878a',[
     ('高柱','最高的石柱在簇群中央。',(0,1.68,0)),('六棱柱面','直棱使相邻面的明暗突然变化。',(.53,.60,-.04)),('矮柱','前方的矮柱露出完整顶面。',(.19,.72,.32))]),
  item('卷浪石屏','Breaking Wave','一片石屏从底部掀起，薄唇向内卷回。沿侧缘看，可以辨认整张弯曲石片的厚度。','#a7d2cc',[
     ('浪唇','顶端越过波峰，向后卷回。',(0,1.33,-.44)),('外壁','面层在中段向外鼓出。',(0,.85,.71)),('侧缘','沿边能看到并行的内外两层。',(.63,1.04,.48))]),
  item('潮岸叠石','Balanced Cairn','五枚扁石依次错开。最上一枚只有掌心大小，向下看，各层接触点落在不同位置。','#d2bcaa',[
     ('顶石','小卵石微偏在上层右侧。',(.09,1.34,.07)),('挑石','第三层横向挑出一段边缘。',(.55,.86,.08)),('基石','最宽的基石伏在地面上。',(-.30,.24,.30))]),
  item('扇贝化石浮雕','Scallop Relief','放射状的褶脊从狭窄铰部扩向扇缘。石片前凸后凹，改变角度可以分辨脊与沟。','#ecd6c4',[
     ('扇缘','边沿随辐射状起伏而波动。',(0,1.58,.09)),('放射肋','细脊沿着壳的生长方向展开。',(.39,1.08,.26)),('铰部','扇面在底部收成一束。',(0,.25,.07))]),
  item('双流礁柱','Twin Currents','两条石索在圆台上并行上升，互相旋绕。透过两索中间的缝隙，可以看到背后的展厅。','#aac6b6',[
     ('双梢','两股石索各自以圆钝的末端收束。',(.02,1.72,.32)),('旋隙','两条石索交替遮挡，中间留有空隙。',(-.24,.93,-.24)),('礁座','圆形基座承接两股石索。',(.32,.09,.31))])]
]

