"""Record the mesh index ranges for the armillary model's removable assemblies."""
import json
from make_assets import instrument, OUT, UNITY
def main():
    # Indices retain their order in both QMS decoders.
    offset=0;parts=[]
    for i,(_,_,_,faces) in enumerate(instrument(True)):
        if i==0:group=0
        elif i<=5:group=i
        elif i<=12:group=6
        elif i in [13,14]:group=0
        else:group=5
        parts.append(dict(start=offset,count=faces.size,group=group));offset+=faces.size
    result=json.dumps({'parts':parts,'offsets':[
        {'x':0,'y':-.57,'z':0},{'x':-.48,'y':.72,'z':-.18},{'x':-.28,'y':.40,'z':.18},
        {'x':.3,'y':.13,'z':.57},{'x':.56,'y':-.09,'z':.19},{'x':.12,'y':-.28,'z':-.55},{'x':0,'y':0,'z':0}]})
    (OUT/'orrery-parts.json').write_text(result);(UNITY/'orrery_parts.json').write_text(result)
if __name__=='__main__':main()
