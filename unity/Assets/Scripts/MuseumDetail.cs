using UnityEngine;

public class MuseumDetail : MonoBehaviour {
    MeshFilter filter; Mesh high,low; bool far;
    public Mesh High {get{return high;}}
    public Mesh Low {get{return low;}}
    public void Configure(MeshFilter f,Mesh h,Mesh l){filter=f;high=h;low=l;}
    public void Select(Vector3 eye) {
        float threshold=far?7.36f:8f;
        bool next=(transform.position-eye).sqrMagnitude>=threshold*threshold;
        if(next!=far){filter.sharedMesh=next?low:high;far=next;}
    }
}
