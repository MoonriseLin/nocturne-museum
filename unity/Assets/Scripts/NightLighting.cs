using UnityEngine;
using UnityEngine.Rendering;

public static class NightLighting {
    static float Panel(float u,float v,float x,float y,float w,float h) {
        float dx=Mathf.Sin((u-x)*Mathf.PI)/w,dy=(v-y)/h;
        return Mathf.Exp(-Mathf.Pow(dx,6)-Mathf.Pow(dy,6));
    }
    static Vector3 Direction(int face,float a,float b) {
        switch(face){
            case 0:return new Vector3(1,-b,-a);case 1:return new Vector3(-1,-b,a);
            case 2:return new Vector3(a,1,b);case 3:return new Vector3(a,-1,-b);
            case 4:return new Vector3(a,-b,1);default:return new Vector3(-a,-b,-1);
        }
    }
    public static void Apply() {
        // An analytic studio reflection shared in design with the Three.js softbox panorama.
        const int size=64;var texture=new Cubemap(size,TextureFormat.RGBAHalf,true);
        var pixels=new Color[size*size];
        for(int face=0;face<6;face++){
            for(int y=0;y<size;y++)for(int x=0;x<size;x++){
                var n=Direction(face,2f*(x+.5f)/size-1,2f*(y+.5f)/size-1).normalized;
                float u=Mathf.Atan2(n.z,n.x)/(2*Mathf.PI)+.5f,v=Mathf.Asin(n.y)/Mathf.PI+.5f;
                float warm=Panel(u,v,.12f,.68f,.34f,.14f),cool=Panel(u,v,.69f,.57f,.24f,.19f),rim=Panel(u,v,.40f,.75f,.045f,.17f);
                pixels[y*size+x]=new Color(.10f+4.2f*warm+2.6f*cool+5*rim,.12f+3.3f*warm+3*cool+4.8f*rim,.16f+2.4f*warm+3.8f*cool+4.2f*rim);
            }
            texture.SetPixels(pixels,(CubemapFace)face);
        }
        texture.Apply(true,true);RenderSettings.defaultReflectionMode=DefaultReflectionMode.Custom;RenderSettings.customReflectionTexture=texture;
        RenderSettings.fog=true;RenderSettings.fogMode=FogMode.ExponentialSquared;RenderSettings.fogDensity=.027f;
        ColorUtility.TryParseHtmlString("#122027",out Color fog);RenderSettings.fogColor=fog;
        RenderSettings.ambientMode=AmbientMode.Trilight;RenderSettings.ambientSkyColor=new Color(.63f,.74f,.79f);
        RenderSettings.ambientEquatorColor=new Color(.30f,.32f,.33f);RenderSettings.ambientGroundColor=new Color(.20f,.17f,.14f);
    }
}
