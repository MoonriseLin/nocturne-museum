using UnityEngine;

public class MuseumDetail : MonoBehaviour {
    MeshFilter filter; Mesh high,low; bool far;
    float switchDist=8f;
    bool lodEnabled=true;
    public Mesh High {get{return high;}}
    public Mesh Low {get{return low;}}
    public void Configure(MeshFilter f,Mesh h,Mesh l,float distance=8f,bool enableLod=true){
        filter=f;high=h;low=l;switchDist=distance;lodEnabled=enableLod;far=false;
        if(!lodEnabled&&filter!=null)filter.sharedMesh=high;
    }
    public void Select(Vector3 eye) {
        if(!lodEnabled)return;
        float threshold=far?switchDist*.92f:switchDist;
        bool next=(transform.position-eye).sqrMagnitude>=threshold*threshold;
        if(next!=far){filter.sharedMesh=next?low:high;far=next;}
    }
}
