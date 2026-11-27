using System;
using UnityEngine;

public sealed class NightStudy {
    [Serializable] class Segment {public int start,count,group;}
    [Serializable] class Assembly {public Segment[] parts;public Vector3[] offsets;}
    static readonly string[] Modes={"材质","线框","剖切","拆解"};
    readonly Camera eye;
    readonly Action<int> browse;
    readonly GameObject rig;
    readonly MeshFilter filter;
    readonly MeshRenderer meshRenderer;
    readonly Material finish;
    Assembly assembly;GameObject explode;
    Mesh[] segments;Mesh lines,high,low;
    ExhibitSpec exhibit;int mode,feature=-1;
    bool rotate;float angle,lat,distance,spread,cut;
    Vector3 target,oldPos;Quaternion oldRot;Color oldBackground;
    public bool active {get;private set;}
    public NightStudy(Camera camera,Action<int> browsePiece){
        browse=browsePiece;
        eye=camera;rig=new GameObject("Observation studio");rig.transform.position=new Vector3(100,0,0);
        filter=rig.AddComponent<MeshFilter>();meshRenderer=rig.AddComponent<MeshRenderer>();
        finish=new Material(Resources.Load<Shader>("NightSection"));meshRenderer.sharedMaterial=finish;rig.SetActive(false);
    }
    public void Open(ExhibitSpec spec,MuseumDetail detail,Material source){
        if(active)return;exhibit=spec;cut=.10f;active=true;feature=-1;mode=0;
        oldPos=eye.transform.position;oldRot=eye.transform.rotation;oldBackground=eye.backgroundColor;
        eye.backgroundColor=new Color(.07f,.12f,.14f);high=detail.High;low=detail.Low;
        finish.color=source.color;finish.mainTexture=source.mainTexture;finish.SetFloat("_Metallic",source.GetFloat("_Metallic"));finish.SetFloat("_Glossiness",source.GetFloat("_Glossiness"));
        var idx=low.triangles;var edges=new int[idx.Length*2];
        for(int i=0;i<idx.Length;i+=3){int j=2*i;edges[j]=idx[i];edges[j+1]=idx[i+1];edges[j+2]=idx[i+1];edges[j+3]=idx[i+2];edges[j+4]=idx[i+2];edges[j+5]=idx[i];}
        lines=new Mesh {vertices=low.vertices,normals=low.normals,uv=low.uv};lines.SetIndices(edges,MeshTopology.Lines,0);
        if(spec.model=="orrery"){
            assembly=JsonUtility.FromJson<Assembly>(Resources.Load<TextAsset>("orrery_parts").text);
            explode=new GameObject("Disassembled rings");explode.transform.SetParent(rig.transform,false);
            segments=new Mesh[assembly.parts.Length];int[] all=high.triangles;
            for(int j=0;j<segments.Length;j++){
                var segment=assembly.parts[j];var part=new GameObject("Component");part.transform.SetParent(explode.transform,false);
                var localIndices=new int[segment.count];Array.Copy(all,segment.start,localIndices,0,segment.count);
                var slice=new Mesh {vertices=high.vertices,normals=high.normals,uv=high.uv,triangles=localIndices};
                segments[j]=slice;part.AddComponent<MeshFilter>().sharedMesh=slice;part.AddComponent<MeshRenderer>().sharedMaterial=finish;
            }
        }
        rig.SetActive(true);ResetView();SetMode(0);
    }
    public void Close(){
        if(!active)return;active=false;rig.SetActive(false);eye.transform.SetPositionAndRotation(oldPos,oldRot);eye.backgroundColor=oldBackground;
        if(explode!=null){UnityEngine.Object.Destroy(explode);explode=null;foreach(var s in segments)UnityEngine.Object.Destroy(s);}
        UnityEngine.Object.Destroy(lines);
    }
    float HomeDistance {get{return high.bounds.extents.magnitude*3.45f;}}
    void ResetView(){target=high.bounds.center;distance=HomeDistance;angle=.22f;lat=.12f;rotate=true;feature=-1;}
    void SetMode(int i){
        mode=i;filter.sharedMesh=i==1?lines:high;meshRenderer.enabled=i!=3;finish.SetFloat("_Cut",i==2?1:0);
        if(explode!=null)explode.SetActive(i==3);if(i==3){distance=5.45f;target=Vector3.up;spread=.65f;rotate=false;}
    }
    public void Tick(){
        if(Input.GetKeyDown(KeyCode.Escape)){Close();return;}
        if(Input.mousePosition.x<Screen.width-245&&Input.GetMouseButton(0)){
            angle+=Input.GetAxisRaw("Mouse X")*.04f;lat=Mathf.Clamp(lat-Input.GetAxisRaw("Mouse Y")*.035f,-1.05f,1.35f);rotate=false;
        }
        if(rotate)angle+=.18f*Time.unscaledDeltaTime;
        distance=Mathf.Clamp(distance-Input.mouseScrollDelta.y*.19f,1.15f,6.9f);
        var center=rig.transform.position+target;
        eye.transform.position=center+distance*new Vector3(Mathf.Sin(angle)*Mathf.Cos(lat),Mathf.Sin(lat),-Mathf.Cos(angle)*Mathf.Cos(lat));
        eye.transform.LookAt(center);finish.SetFloat("_Slice",cut);
        if(mode==3)for(int j=0;j<assembly.parts.Length;j++){
            var d=assembly.offsets[assembly.parts[j].group];d.z=-d.z;explode.transform.GetChild(j).localPosition=d*spread;
        }
    }
    public void Panel(){
        GUILayout.BeginArea(new Rect(Screen.width-240,8,232,Screen.height-16),GUI.skin.box);
        GUILayout.BeginHorizontal();if(GUILayout.Button("‹ 上一件"))browse(-1);if(GUILayout.Button("下一件 ›"))browse(1);GUILayout.EndHorizontal();
        GUILayout.Label("藏品观察台  /  "+exhibit.id+"   "+exhibit.title);GUILayout.Label(exhibit.medium);
        for(int i=0;i<(explode!=null?4:3);i++)if(GUILayout.Button(Modes[i]))SetMode(i);
        if(mode==2){GUILayout.Label("剖切深度");cut=GUILayout.HorizontalSlider(cut,-1,1);}
        if(mode==3){GUILayout.Label("分解间距");spread=GUILayout.HorizontalSlider(spread,0,1);}
        GUILayout.Label("局部细读");for(int j=0;j<exhibit.labels.Length;j++)if(GUILayout.Button(exhibit.labels[j])){SetMode(0);feature=j;target=exhibit.anchors[j];target.z=-target.z;distance=HomeDistance*.53f;rotate=false;}
        if(feature>=0)GUILayout.Label(exhibit.notes[feature]);if(GUILayout.Button(rotate?"暂停转台":"启动转台"))rotate=!rotate;
        if(GUILayout.Button("全貌")){SetMode(0);ResetView();}if(GUILayout.Button("返回展厅"))Close();GUILayout.EndArea();
    }
}
