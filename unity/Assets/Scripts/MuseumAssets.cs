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
    public readonly int optMode; // 0 = unoptimized baseline, 1 = original (bc232de), 2 = optimized (spatial split + shared vertex-color mat + adaptive LOD)
    readonly Mesh cube,cylinder,quad;
    readonly Dictionary<string,Material> materials = new Dictionary<string, Material>();
    readonly List<GameObject> halls = new List<GameObject>();
    public MuseumAssets(int optimizationMode = 1) {
        optMode = optimizationMode;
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
    static void TintMesh(Mesh mesh, Color tint) {
        int n = mesh.vertexCount;
        var colors = new Color32[n];
        Color32 c32 = tint;
        for (int i = 0; i < n; i++) colors[i] = c32;
        mesh.colors32 = colors;
    }
    Material ArchitectureMaterial(string key, int hall) {
        if (optMode > 0 && materials.TryGetValue(key, out Material cached)) return cached;
        string hex=(string) typeof(Palette).GetField(key).GetValue(data.palette);
        ColorUtility.TryParseHtmlString(hex,out Color c);
        var m=new Material(Resources.Load<Material>("MuseumSurface")) {color=c};
        m.SetFloat("_Metallic",key=="brass"?.78f:key=="plinth"?.28f:.08f);
        m.SetFloat("_Glossiness",key=="brass"?.67f:key=="floor"?.52f:.27f);
        if(key=="floor"||key=="plinth"||key=="trim"){m.mainTexture=Resources.Load<Texture2D>("basalt");m.mainTextureScale=new Vector2(3,3);}
        if(key=="lamp"){m.EnableKeyword("_EMISSION");m.SetColor("_EmissionColor",new Color(1,.82f,.55f));}
        if(optMode >= 2) m.enableInstancing = true;
        if(optMode > 0) materials[key] = m;
        return m;
    }

    static MeshRenderer AddMesh(GameObject go,Mesh mesh,Material material) {
        go.AddComponent<MeshFilter>().sharedMesh=mesh;
        var renderer=go.AddComponent<MeshRenderer>();renderer.sharedMaterial=material;return renderer;
    }
    static bool NoShadow(string key){return key=="floor"||key=="oak"||key=="joint"||key=="plaster";}

    public GameObject GetHall(int index) {
        if (halls[index] != null) return halls[index];
        Hall spec=data.rooms[index];
        var root=new GameObject(spec.name);root.SetActive(false);

        if (optMode == 0) {
            // Unoptimized baseline: every architecture box is its own MeshRenderer & unshared material (mirrors Web preset=base)
            foreach (var box in spec.boxes) {
                bool round=box.shape=="cyl";
                var child=new GameObject(box.mat);child.transform.SetParent(root.transform,false);
                var rotation=Quaternion.AngleAxis(-box.rx,Vector3.right)*Quaternion.AngleAxis(-box.ry,Vector3.up)*Quaternion.AngleAxis(box.rz,Vector3.forward);
                child.transform.localPosition=new Vector3(box.x,box.y,-box.z);
                child.transform.localRotation=rotation;
                child.transform.localScale=new Vector3(box.w,round?box.h*.5f:box.h,box.d);
                var mr=AddMesh(child,round?cylinder:cube,ArchitectureMaterial(box.mat,index));
                if(box.mat=="floor"||box.mat=="joint")child.AddComponent<BoxCollider>();
                if(NoShadow(box.mat))mr.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.Off;
            }
        } else {
            var groups=new Dictionary<string,List<BoxSpec>>();
            foreach (var box in spec.boxes) {
                if (!groups.ContainsKey(box.mat)) groups.Add(box.mat,new List<BoxSpec>());
                groups[box.mat].Add(box);
            }
            foreach (var group in groups) {
                var sections = new List<List<BoxSpec>>();
                if (optMode >= 2 && group.Value.Count >= 48) {
                    var front = new List<BoxSpec>(); var back = new List<BoxSpec>();
                    foreach (var b in group.Value) { if (b.z < 0) back.Add(b); else front.Add(b); }
                    if (front.Count >= 8 && back.Count >= 8) { sections.Add(front); sections.Add(back); }
                    else sections.Add(group.Value);
                } else {
                    sections.Add(group.Value);
                }
                foreach (var sec in sections) {
                    var combines = new CombineInstance[sec.Count];
                    for (int k = 0; k < sec.Count; k++) {
                        var box = sec[k]; bool round = box.shape == "cyl";
                        var rotation=Quaternion.AngleAxis(-box.rx,Vector3.right)*Quaternion.AngleAxis(-box.ry,Vector3.up)*Quaternion.AngleAxis(box.rz,Vector3.forward);
                        combines[k] = new CombineInstance {
                            mesh = round ? cylinder : cube,
                            transform = Matrix4x4.TRS(new Vector3(box.x,box.y,-box.z),rotation,new Vector3(box.w,round?box.h*.5f:box.h,box.d))
                        };
                    }
                    var child=new GameObject(group.Key);child.transform.SetParent(root.transform,false);
                    var mesh=new Mesh();mesh.CombineMeshes(combines,true,true);
                    if (optMode >= 2) { mesh.Optimize(); child.isStatic = true; }
                    var mr=AddMesh(child,mesh,ArchitectureMaterial(group.Key,index));
                    if (group.Key=="floor"||group.Key=="joint"||optMode==1) child.AddComponent<MeshCollider>().sharedMesh=mesh;
                    if (NoShadow(group.Key)) mr.shadowCastingMode=UnityEngine.Rendering.ShadowCastingMode.Off;
                }
            }
        }

        var backdrop=new GameObject("Engraved plate");backdrop.transform.SetParent(root.transform,false);
        backdrop.transform.localPosition=new Vector3(0,3.72f,8.84f);backdrop.transform.localScale=new Vector3(15.4f,7.7f,1);
        var painting=new Material(Resources.Load<Material>("MuseumSurface"));painting.mainTexture=Resources.Load<Texture2D>(spec.key+"_plate");
        painting.SetFloat("_Glossiness",0);AddMesh(backdrop,quad,painting);

        var texture=Resources.Load<Texture2D>(spec.key);
        var surface=Resources.Load<Shader>("NightSection");
        Material sharedExhibitMat = null;
        if (optMode >= 2) {
            sharedExhibitMat = new Material(surface) { color = Color.white, mainTexture = texture };
            sharedExhibitMat.SetFloat("_Glossiness", index == 2 ? .54f : .72f);
            sharedExhibitMat.SetFloat("_Metallic", index == 0 ? .76f : index == 1 ? .02f : .05f);
            sharedExhibitMat.enableInstancing = true;
        }

        foreach (var e in spec.exhibits) {
            var high=ReadMesh(e.model+"_hi");
            var low=ReadMesh(e.model+"_lo");
            ColorUtility.TryParseHtmlString(e.tint,out Color tint);
            Material mat;
            if (sharedExhibitMat != null) {
                TintMesh(high, tint);
                TintMesh(low, tint);
                high.Optimize(); low.Optimize();
                mat = sharedExhibitMat;
            } else {
                mat=new Material(surface) {color=tint,mainTexture=texture};
                mat.SetFloat("_Glossiness",index==2?.54f:.72f);
                mat.SetFloat("_Metallic",index==0?.76f:index==1?.02f:.05f);
            }
            var go=new GameObject(e.title);go.transform.SetParent(root.transform,false);
            var exhibit=go.AddComponent<MuseumExhibit>();
            exhibit.spec=e;
            exhibit.home=new Vector3(e.x,e.y,-e.z);exhibit.rotationAtHome=Quaternion.Euler(0,-Mathf.Rad2Deg*e.rot,0);
            exhibit.baseScale=e.s;go.transform.localPosition=exhibit.home;go.transform.localRotation=exhibit.rotationAtHome;
            go.transform.localScale=Vector3.one*e.s;
            var mr=AddMesh(go,high,mat);var col=go.AddComponent<MeshCollider>();col.sharedMesh=low;
            var detail=go.AddComponent<MuseumDetail>();
            float lodDist = optMode >= 2 ? Mathf.Clamp(high.bounds.extents.magnitude * e.s * 8f, 4.8f, 12f) : 8f;
            detail.Configure(mr.GetComponent<MeshFilter>(), high, low, lodDist, optMode > 0);
        }
        halls[index]=root;return root;
    }
}
