using System;
using System.IO;
using System.Collections.Generic;
using UnityEngine;

[Serializable] public class MuseumData { public Hall[] rooms; public Palette palette; }
[Serializable] public class Hall {
    public string name, en, title, english, medium, about, key, color;
    public string[] labels,notes;
    public BoxSpec[] boxes;
    public ExhibitSpec[] exhibits;
}
[Serializable] public class Palette { public string floor, joint, plaster, plinth, trim, brass, oak, accent, lamp, inlay; }
[Serializable] public class BoxSpec { public string mat,shape; public float x,y,z,w,h,d,rx,ry,rz; }
[Serializable] public class ExhibitSpec { public float x,y,z,s,rot; public int variant;
    public string id,model,title,english,about,medium,tint;
    public string[] labels,notes;
    public Vector3[] anchors;
}
public sealed class MuseumAssets {
    public readonly MuseumData data;
    readonly Mesh cube,cylinder,quad;
    readonly Dictionary<string,Material> materials = new Dictionary<string, Material>();
    readonly List<GameObject> halls = new List<GameObject>();
    public MuseumAssets() {
        data = JsonUtility.FromJson<MuseumData>(Resources.Load<TextAsset>("museum").text);
        var temp = GameObject.CreatePrimitive(PrimitiveType.Cube);
        cube = temp.GetComponent<MeshFilter>().sharedMesh;
        UnityEngine.Object.Destroy(temp);
        var column=GameObject.CreatePrimitive(PrimitiveType.Cylinder);cylinder=column.GetComponent<MeshFilter>().sharedMesh;
        UnityEngine.Object.Destroy(column);
        var plate=GameObject.CreatePrimitive(PrimitiveType.Quad);quad=plate.GetComponent<MeshFilter>().sharedMesh;
        UnityEngine.Object.Destroy(plate);
        foreach (var room in data.rooms) halls.Add(null);
    }
    static Mesh ReadMesh(string name) {
        using (var reader = new BinaryReader(new MemoryStream(Resources.Load<TextAsset>(name).bytes))) {
            if (new string(reader.ReadChars(4)) != "QMS1") throw new InvalidDataException(name);
            int n = reader.ReadInt32(), indexCount = reader.ReadInt32();
            var min = new Vector3(reader.ReadSingle(),reader.ReadSingle(),reader.ReadSingle());
            var span = new Vector3(reader.ReadSingle(),reader.ReadSingle(),reader.ReadSingle());
            var vertices = new Vector3[n]; var normals = new Vector3[n]; var uv = new Vector2[n];
            var indices = new int[indexCount];
            for (int i=0; i<n; i++) vertices[i] = new Vector3(
                min.x+reader.ReadUInt16()*span.x/65535f, min.y+reader.ReadUInt16()*span.y/65535f,
                -(min.z+reader.ReadUInt16()*span.z/65535f));
            for (int i=0; i<n; i++) normals[i] = new Vector3(reader.ReadInt16()/32767f,reader.ReadInt16()/32767f,-reader.ReadInt16()/32767f);
            for (int i=0; i<n; i++) uv[i] = new Vector2(reader.ReadUInt16()/65535f,1-reader.ReadUInt16()/65535f);
            for (int i=0; i<indexCount; i+=3) {
                indices[i]=reader.ReadUInt16(); indices[i+2]=reader.ReadUInt16(); indices[i+1]=reader.ReadUInt16();
            }
            var mesh = new Mesh {name=name, vertices=vertices, normals=normals, uv=uv, triangles=indices};
            mesh.RecalculateBounds(); return mesh;
        }
    }
    Material ArchitectureMaterial(string key,int hall) {
        if (!materials.TryGetValue(key,out Material m)) {
            string hex=(string) typeof(Palette).GetField(key).GetValue(data.palette);
            ColorUtility.TryParseHtmlString(hex,out Color c);
            m=new Material(Resources.Load<Material>("MuseumSurface")) {color=c};
            m.SetFloat("_Metallic",key=="brass"?.78f:key=="plinth"?.28f:.08f);
            m.SetFloat("_Glossiness",key=="brass"?.67f:key=="floor"?.52f:.27f);
            if(key=="floor"||key=="plinth"||key=="trim"){m.mainTexture=Resources.Load<Texture2D>("basalt");m.mainTextureScale=new Vector2(3,3);}
            if(key=="lamp"){m.EnableKeyword("_EMISSION");m.SetColor("_EmissionColor",new Color(1,.82f,.55f));}
            materials.Add(key,m);
        }
        return m;
    }

    static MeshRenderer AddMesh(GameObject go,Mesh mesh,Material material) {
        go.AddComponent<MeshFilter>().sharedMesh=mesh;
        var renderer=go.AddComponent<MeshRenderer>();renderer.sharedMaterial=material;return renderer;
    }
    public GameObject GetHall(int index) {
        if (halls[index] != null) return halls[index];
        Hall spec=data.rooms[index];
        var root=new GameObject(spec.name);root.SetActive(false);
        var groups=new Dictionary<string,List<CombineInstance>>();
        foreach (var box in spec.boxes) {
            if (!groups.ContainsKey(box.mat)) groups.Add(box.mat,new List<CombineInstance>());
            bool round=box.shape=="cyl";
            var rotation=Quaternion.AngleAxis(-box.rx,Vector3.right)*Quaternion.AngleAxis(-box.ry,Vector3.up)*Quaternion.AngleAxis(box.rz,Vector3.forward);
            groups[box.mat].Add(new CombineInstance {mesh=round?cylinder:cube, transform=Matrix4x4.TRS(
                new Vector3(box.x,box.y,-box.z),rotation,new Vector3(box.w,round?box.h*.5f:box.h,box.d))});
        }
        foreach (var group in groups) {
            var child=new GameObject(group.Key);child.transform.SetParent(root.transform,false);
            var mesh=new Mesh();mesh.CombineMeshes(group.Value.ToArray(),true,true);
            var mr=AddMesh(child,mesh,ArchitectureMaterial(group.Key,index));child.AddComponent<MeshCollider>().sharedMesh=mesh;
            if (group.Key=="floor"||group.Key=="oak"||group.Key=="joint"||group.Key=="plaster")
                mr.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.Off;
        }
        var backdrop=new GameObject("Engraved plate");backdrop.transform.SetParent(root.transform,false);
        backdrop.transform.localPosition=new Vector3(0,3.72f,8.84f);backdrop.transform.localScale=new Vector3(15.4f,7.7f,1);
        var painting=new Material(Resources.Load<Material>("MuseumSurface"));painting.mainTexture=Resources.Load<Texture2D>(spec.key+"_plate");
        painting.SetFloat("_Glossiness",0);AddMesh(backdrop,quad,painting);
        var texture=Resources.Load<Texture2D>(spec.key);
        var surface=Resources.Load<Shader>("NightSection");
        foreach (var e in spec.exhibits) {
            var high=ReadMesh(e.model+"_hi");
            var low=ReadMesh(e.model+"_lo");
            ColorUtility.TryParseHtmlString(e.tint,out Color tint);
            var mat=new Material(surface) {color=tint,mainTexture=texture};
            mat.SetFloat("_Glossiness",index==2?.54f:.72f);
            mat.SetFloat("_Metallic",index==0?.76f:index==1?.02f:.05f);
            var go=new GameObject(e.title);go.transform.SetParent(root.transform,false);
            var exhibit=go.AddComponent<MuseumExhibit>();
            exhibit.spec=e;
            exhibit.home=new Vector3(e.x,e.y,-e.z);exhibit.rotationAtHome=Quaternion.Euler(0,-Mathf.Rad2Deg*e.rot,0);
            exhibit.baseScale=e.s;go.transform.localPosition=exhibit.home;go.transform.localRotation=exhibit.rotationAtHome;
            go.transform.localScale=Vector3.one*e.s;
            var mr=AddMesh(go,high,mat);var col=go.AddComponent<MeshCollider>();col.sharedMesh=low;
            var detail=go.AddComponent<MuseumDetail>();detail.Configure(mr.GetComponent<MeshFilter>(),high,low);
        }
        halls[index]=root;return root;
    }
}
