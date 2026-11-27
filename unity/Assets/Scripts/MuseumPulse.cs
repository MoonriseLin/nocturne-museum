using UnityEngine;

public sealed class MuseumPulse {
    readonly Transform[] rings=new Transform[8];
    readonly double[] ends=new double[8];
    int next;
    public MuseumPulse() {
        const int segments=36;
        var vertices=new Vector3[(segments+1)*2];var triangles=new int[segments*6];
        for(int i=0;i<=segments;i++) {
            float a=i*2*Mathf.PI/segments;
            var direction=new Vector3(Mathf.Cos(a),0,Mathf.Sin(a));
            vertices[2*i]=.19f*direction;vertices[2*i+1]=.21f*direction;
            if(i==segments)continue;
            int j=i*2,k=i*6;triangles[k]=j;triangles[k+1]=j+2;triangles[k+2]=j+1;
            triangles[k+3]=j+1;triangles[k+4]=j+2;triangles[k+5]=j+3;
        }
        var mesh=new Mesh {vertices=vertices,triangles=triangles};mesh.RecalculateNormals();
        var material=new Material(Resources.Load<Material>("MuseumSurface")){color=new Color(.98f,.77f,.40f)};
        for(int i=0;i<rings.Length;i++){
            var go=new GameObject("Selection ring");go.AddComponent<MeshFilter>().sharedMesh=mesh;
            var r=go.AddComponent<MeshRenderer>();r.sharedMaterial=material;r.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.Off;
            rings[i]=go.transform;go.SetActive(false);
        }
    }
    public void Show(Vector3 position){
        var t=rings[next];t.position=position+Vector3.up*.02f;t.localScale=Vector3.one;t.gameObject.SetActive(true);
        ends[next]=Time.realtimeSinceStartupAsDouble+.42;next=(next+1)%rings.Length;
    }
    public void Update(){
        double now=Time.realtimeSinceStartupAsDouble;
        for(int i=0;i<rings.Length;i++){
            if(!rings[i].gameObject.activeSelf)continue;
            double left=ends[i]-now;if(left<=0)rings[i].gameObject.SetActive(false);
            else rings[i].localScale=Vector3.one*(1+(float)(.42-left)/.32f);
        }
    }
}
