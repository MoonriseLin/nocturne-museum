"""Figures use the per-trial summaries that also feed the report tables."""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

def workload(rows,out):
    local=next((p for p in font_manager.findSystemFonts() if 'NotoSansCJK-Regular' in p),None)
    if local:
        font_manager.fontManager.addfont(local);plt.rcParams['font.family']=font_manager.FontProperties(fname=local).get_name()
    plt.rcParams['axes.unicode_minus']=False
    fig,(left,right)=plt.subplots(1,2,figsize=(9.4,3.85),gridspec_kw={'width_ratios':[1.12,1]})
    background='#faf8f2';text='#25322e';gold='#b58d45';green='#387267';fig.patch.set_facecolor(background)
    def vals(c,k):return [r[k] for r in rows if r['condition']==c]
    for ax in [left,right]:
        ax.set_facecolor(background);ax.tick_params(labelsize=9,colors=text,length=0,pad=6)
        ax.spines[['right','top','left']].set_visible(False);ax.spines['bottom'].set_color('#bfc7be');ax.set_axisbelow(True)
    x=np.arange(4);width=.34
    for j,(key,title,color) in enumerate([('draws','绘制调用',gold),('triangles','三角形',green)]):
        y=[100*np.median(vals(c,key))/np.median(vals('base',key)) for c in ['base','instances','lod','full']]
        left.bar(x+(j-.5)*width,y,width,color=color,label=title);left.set_ylim(0,max(116,left.get_ylim()[1]))
    left.set_xticks(x,['基础版','关实例化','关 LOD','全开版']);left.set_ylabel('相对基础版（%）',fontsize=9)
    left.grid(axis='y',color='#dfe3db',lw=.65);left.legend(frameon=False,fontsize=9,loc='upper right')
    left.set_title('每帧提交的工作量',loc='left',fontsize=13,pad=14)
    for idx,(key,title) in enumerate([('cpu_ms','CPU 更新与提交'),('gpu_ms','GPU 查询')]):
        for j,(case,color) in enumerate([('base',gold),('full',green)]):
            seq=vals(case,key);cx=idx+(j-.5)*.32
            right.scatter(cx+np.linspace(-.036,.036,len(seq)),seq,color=color,s=28,zorder=3,label=['基础版','全开版'][j] if idx==0 else None)
            right.hlines(np.median(seq),cx-.09,cx+.09,color=color,lw=2.3)
    right.set_xlim(-.47,1.47);right.set_ylim(bottom=0);right.set_xticks([0,1],['CPU 更新与提交','GPU 查询']);right.set_ylabel('平均耗时（ms/帧）',fontsize=9)
    right.grid(axis='y',color='#dfe3db',lw=.65);right.legend(frameon=False,fontsize=9,loc='upper right')
    right.set_title('每次独立采样的平均帧耗时',loc='left',fontsize=13,pad=14)
    fig.subplots_adjust(left=.08,bottom=.17,right=.98,top=.84,wspace=.34);fig.savefig(Path(out)/'workload-trials.png',dpi=160,facecolor=background);plt.close(fig)

