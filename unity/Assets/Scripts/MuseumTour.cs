using UnityEngine;
using UnityEngine.Rendering;
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;

public sealed class HmdBlitPresenter : MonoBehaviour {
    public RenderTexture source;
    void OnRenderImage(RenderTexture src,RenderTexture dst){
        if(source!=null)Graphics.Blit(source,dst);
        else Graphics.Blit(src,dst);
    }
}

public sealed class MuseumTour : MonoBehaviour {
    Camera eye,leftEye,rightEye,presentCam;
    RenderTexture hmdTarget;
    bool stereoMode,unthrottledMode;
    int hmdWidth,hmdHeight,targetHz=-1,optMode=1;
    double benchDuration=24.0;
    string benchOutPath;

    MuseumAssets assets; GameObject hallRoot; MuseumDetail[] detail;
    MuseumExhibit held,featured,selected;
    MuseumExhibit[] hallPieces;
    Transform originalParent;
    bool manualRotation,rightDrag;
    Vector3 heldLocalCenter,heldGripCenter;
    int hall=-1; float heading=.15f,pitch=-.023f;
    Vector2 lastMouse;float dragDistance;
    bool pointerDown,menu,showInfo,freeLook;
    Font font;string status="";
    MuseumRecording recording;
    MuseumPulse pulses;
    NightStudy study;bool guided;float guideTime;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Bootstrap(){if(FindObjectOfType<MuseumTour>()==null)new GameObject("Museum").AddComponent<MuseumTour>();}

    static bool HasArg(string[] args,string flag){
        return Array.IndexOf(args,flag)>=0;
    }
    static string GetArg(string[] args,string flag){
        int idx=Array.IndexOf(args,flag);
        return idx>=0&&idx+1<args.Length?args[idx+1]:null;
    }

    void Start(){
        var args=Environment.GetCommandLineArgs();
        stereoMode=HasArg(args,"-museumStereo");
        unthrottledMode=HasArg(args,"-museumUnthrottled");
        if(HasArg(args,"-museumUnopt"))optMode=0;
        else if(HasArg(args,"-museumOpt"))optMode=2;
        else optMode=1;
        benchOutPath=GetArg(args,"-museumOut");
        var durArg=GetArg(args,"-museumDuration");
        if(!string.IsNullOrEmpty(durArg)&&double.TryParse(durArg,out double parsedDur)&&parsedDur>0)benchDuration=parsedDur;
        var capArg=GetArg(args,"-museumCap");
        if(!string.IsNullOrEmpty(capArg)&&int.TryParse(capArg,out int parsedCap)&&parsedCap>0)targetHz=parsedCap;
        var resArg=GetArg(args,"-museumRes");
        if(!string.IsNullOrEmpty(resArg)){
            var parts=resArg.ToLowerInvariant().Split('x');
            if(parts.Length==2&&int.TryParse(parts[0],out int rw)&&int.TryParse(parts[1],out int rh)&&rw>=320&&rh>=240){
                hmdWidth=rw;hmdHeight=rh;
            }
        }

        if(Camera.main!=null)eye=Camera.main;else{var go=new GameObject("Museum Camera");eye=go.AddComponent<Camera>();go.tag="MainCamera";}
        eye.fieldOfView=42;eye.nearClipPlane=.04f;eye.farClipPlane=80;eye.clearFlags=CameraClearFlags.SolidColor;
        ColorUtility.TryParseHtmlString("#111b21",out Color background);eye.backgroundColor=background;
        NightLighting.Apply();
        MakeLight("Key",new Vector3(-3.9f,7.8f,-4.8f),1.48f,new Color(1,.88f,.68f),true);
        MakeLight("Rim",new Vector3(3.6f,4.5f,3.8f),1.02f,new Color(.61f,.87f,1),false);
        var spotlight=new GameObject("Object spotlight");spotlight.transform.position=new Vector3(-1.8f,5.7f,-1.5f);
        spotlight.transform.LookAt(new Vector3(0,1.1f,0));var spot=spotlight.AddComponent<Light>();
        spot.type=LightType.Spot;spot.spotAngle=49;spot.range=16;spot.intensity=4.1f;spot.color=new Color(1,.9f,.75f);

        if(optMode>=2){
            QualitySettings.antiAliasing=2;QualitySettings.shadows=ShadowQuality.All;
            QualitySettings.shadowCascades=0;QualitySettings.shadowResolution=ShadowResolution.Medium;
            QualitySettings.shadowDistance=24f;
        }else{
            QualitySettings.antiAliasing=4;QualitySettings.shadows=ShadowQuality.All;
        }
        if(unthrottledMode){
            QualitySettings.vSyncCount=0;
            Application.targetFrameRate=targetHz>0?targetHz:-1;
        }else if(targetHz>0){
            QualitySettings.vSyncCount=0;
            Application.targetFrameRate=targetHz;
        }else{
            QualitySettings.vSyncCount=1;
            Application.targetFrameRate=-1;
        }

        ConfigureHmdSimulation();

        font=Font.CreateDynamicFontFromOSFont(new[]{"Microsoft YaHei","Noto Sans CJK SC","PingFang SC","Arial"},16);
        pulses=new MuseumPulse();study=new NightStudy(eye,BrowsePiece);recording=new MuseumRecording();recording.MarkAppStart();assets=new MuseumAssets(optMode);Change(0);
        var snapDir=GetArg(args,"-museumSnapDir");
        if(!string.IsNullOrEmpty(snapDir))StartCoroutine(AutoSnap(snapDir,GetArg(args,"-museumSnapPrefix")??"native"));
        else if(HasArg(args,"-museumInputBench"))StartCoroutine(AutoInputBench());
        else if(HasArg(args,"-museumBench"))StartCoroutine(AutoBench());
    }

    void ConfigureHmdSimulation(){
        if(hmdTarget!=null){hmdTarget.Release();Destroy(hmdTarget);hmdTarget=null;}
        if(leftEye!=null){Destroy(leftEye.gameObject);leftEye=null;}
        if(rightEye!=null){Destroy(rightEye.gameObject);rightEye=null;}
        if(presentCam!=null){Destroy(presentCam.gameObject);presentCam=null;}
        eye.targetTexture=null;
        eye.enabled=true;

        bool useOffscreen=hmdWidth>0&&hmdHeight>0;
        if(useOffscreen){
            hmdTarget=new RenderTexture(hmdWidth,hmdHeight,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.Default);
            hmdTarget.antiAliasing=Mathf.Max(1,QualitySettings.antiAliasing);
            hmdTarget.Create();
            var pGo=new GameObject("HMD Blit Presenter");
            presentCam=pGo.AddComponent<Camera>();
            presentCam.clearFlags=CameraClearFlags.Nothing;
            presentCam.cullingMask=0;
            presentCam.depth=100;
            var presenter=pGo.AddComponent<HmdBlitPresenter>();
            presenter.source=hmdTarget;
        }

        if(stereoMode){
            leftEye=CreateEyeCamera("LeftEye",-0.032f,new Rect(0f,0f,0.5f,1f),0);
            rightEye=CreateEyeCamera("RightEye",0.032f,new Rect(0.5f,0f,0.5f,1f),1);
            if(useOffscreen){
                leftEye.targetTexture=hmdTarget;
                rightEye.targetTexture=hmdTarget;
            }
            eye.enabled=false;
        }else if(useOffscreen){
            eye.targetTexture=hmdTarget;
        }
    }

    Camera CreateEyeCamera(string name,float offsetX,Rect viewportRect,float depth){
        var go=new GameObject(name);
        go.transform.SetParent(eye.transform,false);
        go.transform.localPosition=new Vector3(offsetX,0f,0f);
        go.transform.localRotation=Quaternion.identity;
        var cam=go.AddComponent<Camera>();
        cam.fieldOfView=eye.fieldOfView;
        cam.nearClipPlane=eye.nearClipPlane;
        cam.farClipPlane=eye.farClipPlane;
        cam.clearFlags=eye.clearFlags;
        cam.backgroundColor=eye.backgroundColor;
        cam.rect=viewportRect;
        cam.depth=depth;
        if(optMode>=2){cam.allowHDR=false;cam.allowDynamicResolution=false;}
        return cam;
    }

    bool inputBenchMode;
    IEnumerator AutoBench(){yield return new WaitForSecondsRealtime(1);BeginRecording();}
    IEnumerator AutoInputBench(){
        inputBenchMode=true;
        yield return new WaitForSecondsRealtime(1);
        SetFreeLook(false);guided=false;menu=false;showInfo=false;Change(0);
        if(optMode>=2)useGUILayout=false;
        // Stand at Hall 0 entrance facing Celestial Orrery (exact same vantage as Web)
        eye.transform.position=new Vector3(1.75f,2.15f,-4.72f);heading=.354f;pitch=-.055f;PointCamera();
        int rw=hmdWidth>0?hmdWidth:Screen.width, rh=hmdHeight>0?hmdHeight:Screen.height;
        int trials=20;
        double intervalSec=0.35;
        recording.Begin(rw,rh,stereoMode,unthrottledMode,targetHz,trials*intervalSec+1.0);
        double t0=Time.realtimeSinceStartupAsDouble+0.25;
        for(int k=0;k<trials;k++){
            double scheduled=t0+k*intervalSec;
            while(Time.realtimeSinceStartupAsDouble<scheduled)yield return null;
            double handlerStart=Time.realtimeSinceStartupAsDouble;
            // Real Physics.Raycast aiming at Celestial Orrery center from camera eye
            Vector3 targetWorld=featured.transform.position+new Vector3(0f,0.65f,0f);
            Ray r=new Ray(eye.transform.position,(targetWorld-eye.transform.position).normalized);
            bool hitOk=false;
            if(held!=null){
                hitOk=true;
                Release();
            }else if(Physics.Raycast(r,out RaycastHit h,70f)){
                var piece=h.collider.GetComponent<MuseumExhibit>();
                if(piece!=null){hitOk=true;Pick(piece);}
            }
            double rayMs=1000.0*(Time.realtimeSinceStartupAsDouble-handlerStart);
            recording.RecordInputSample(k,hitOk,held!=null,rayMs,handlerStart,scheduled);
        }
        yield return new WaitForEndOfFrame();
        yield return null;
        Release();status=recording.Finish(benchOutPath);useGUILayout=true;
        Application.Quit();
    }
    IEnumerator AutoSnap(string dir,string prefix){
        Directory.CreateDirectory(dir);
        for(int h=0;h<3;h++){
            Change(h);
            yield return null;
            yield return new WaitForEndOfFrame();
            SnapTo(Path.Combine(dir,prefix+"-hall"+(h+1)+".png"));
        }
        Application.Quit();
    }
    static void MakeLight(string name,Vector3 from,float power,Color color,bool shadows){
        var go=new GameObject(name);go.transform.position=from;go.transform.rotation=Quaternion.LookRotation(-from);
        var light=go.AddComponent<Light>();light.type=LightType.Directional;light.color=color;light.intensity=power;
        light.shadows=shadows?LightShadows.Soft:LightShadows.None;light.shadowNormalBias=.018f;light.shadowBias=.005f;
    }
    void Change(int index){
        if(index<0||index>=3)return;
        double request=Time.realtimeSinceStartupAsDouble;Release();
        if(hallRoot!=null)hallRoot.SetActive(false);
        hall=index;hallRoot=assets.GetHall(index);hallRoot.SetActive(true);
        detail=hallRoot.GetComponentsInChildren<MuseumDetail>();
        hallPieces=hallRoot.GetComponentsInChildren<MuseumExhibit>();
        Array.Sort(hallPieces,(a,b)=>a.spec.variant.CompareTo(b.spec.variant));
        featured=hallPieces[0];selected=featured;
        eye.transform.position=new Vector3(1.75f,2.15f,-4.72f);heading=.354f;pitch=-.055f;PointCamera();
        recording.OnHall(index,request);
    }
    void PointCamera(){eye.transform.rotation=Quaternion.Euler(-Mathf.Rad2Deg*pitch,-Mathf.Rad2Deg*heading,0);}
    void VisitPiece(MuseumExhibit piece){
        Release();selected=piece;
        if(piece==featured){eye.transform.position=new Vector3(1.75f,2.15f,-4.72f);heading=.354f;pitch=-.055f;}
        else{
            float offsetX=piece.home.x<0?1.42f:-1.42f;
            eye.transform.position=piece.home+new Vector3(offsetX,.72f,-1.93f);
            heading=Mathf.Atan2(offsetX,1.93f);pitch=-.10f;
        }
        PointCamera();
    }
    void ObserveSelected(){
        Release();
        study.Open(selected.spec,selected.GetComponent<MuseumDetail>(),selected.GetComponent<MeshRenderer>().sharedMaterial);
    }
    void BrowsePiece(int step){
        int index=(Array.IndexOf(hallPieces,selected)+step+hallPieces.Length)%hallPieces.Length;
        study.Close();VisitPiece(hallPieces[index]);ObserveSelected();
    }
    void Pick(MuseumExhibit piece){
        if(held!=null){pulses.Show(held.transform.position);Release();return;}
        pulses.Show(piece.transform.position);
        selected=piece;held=piece;manualRotation=false;originalParent=piece.transform.parent;piece.transform.SetParent(eye.transform,false);
        piece.transform.localPosition=new Vector3(0,-.48f,1.45f);piece.transform.localScale=Vector3.one*.52f;
        piece.transform.localRotation=piece.rotationAtHome;
    }
    void Release(){rightDrag=false;if(held==null)return;held.transform.SetParent(originalParent,false);held.transform.localPosition=held.home;
        held.transform.localScale=Vector3.one*held.baseScale;held.transform.localRotation=held.rotationAtHome;held=null;}
    void Move(Vector3 p){
        p.x=Mathf.Clamp(p.x,-7.25f,7.25f);p.z=Mathf.Clamp(p.z,-8.6f,8.6f);p.y=2.15f;
        var displays=assets.data.rooms[hall].exhibits;
        for(int i=0;i<displays.Length;i++){var e=displays[i];var delta=new Vector2(p.x-e.x,p.z+e.z);float radius=i==0?1.72f:.66f;
            if(delta.magnitude<radius){var direction=delta.sqrMagnitude>0?delta.normalized:Vector2.right;p.x=e.x+direction.x*radius;p.z=-e.z+direction.y*radius;}}
        eye.transform.position=p;
        if(p.z>3.5f&&hall<2)assets.GetHall(hall+1);
        if(Mathf.Abs(p.x)<2){if(p.z>8.2f&&hall<2)Change(hall+1);else if(p.z< -8.2f&&hall>0)Change(hall-1);}
    }
    Vector2 ScreenMouse(){return new Vector2(Input.mousePosition.x,Screen.height-Input.mousePosition.y);}
    bool OverUi(Vector2 p){return p.y<(showInfo?191:48)||(menu&&p.x<380&&p.y<(showInfo?350:202));}
    void SetFreeLook(bool enabled){
        if(freeLook==enabled)return;
        freeLook=enabled;pointerDown=false;
        Cursor.lockState=enabled?CursorLockMode.Locked:CursorLockMode.None;
        Cursor.visible=!enabled;
        if(!enabled)Release();
    }
    void OnApplicationFocus(bool focused){if(!focused)SetFreeLook(false);}
    void OnDisable(){SetFreeLook(false);}
    void OnDestroy(){if(hmdTarget!=null){hmdTarget.Release();Destroy(hmdTarget);}}
    void Interact(Ray ray){
        recording.InputNow();
        if(held!=null){Release();return;}
        if(!Physics.Raycast(ray,out RaycastHit hit,70))return;
        var piece=hit.collider.GetComponent<MuseumExhibit>();
        if(piece!=null){Pick(piece);return;}
        if(hit.collider.name=="floor"||hit.collider.name=="joint"){
            var p=hit.point;
            if(Mathf.Abs(p.x)<7.6f&&Mathf.Abs(p.z)<8.8f){pulses.Show(p);Move(p);}
        }
    }
    void TakeRotationControl(){
        if(manualRotation)return;
        var t=held.transform;
        heldLocalCenter=Vector3.Scale(held.GetComponent<MuseumDetail>().High.bounds.center,t.localScale);
        heldGripCenter=t.localPosition+t.localRotation*heldLocalCenter;
        manualRotation=true;
    }
    void RotateHeld(float dx,float down,bool roll){
        TakeRotationControl();
        Vector3 axis=roll?new Vector3(0,0,-dx):new Vector3(-down,-dx,0);
        float distance=axis.magnitude;
        if(distance==0)return;
        var t=held.transform;
        t.localRotation=Quaternion.AngleAxis(distance*.69f,axis/distance)*t.localRotation;
        t.localPosition=heldGripCenter-t.localRotation*heldLocalCenter;
    }
    void PointerActions(){
        if(held!=null&&Input.GetMouseButtonDown(1)&&(freeLook||!OverUi(ScreenMouse()))){
            rightDrag=true;pointerDown=false;TakeRotationControl();
        }
        if(!Input.GetMouseButton(1))rightDrag=false;
        bool keyRotate=held!=null&&Input.GetKey(KeyCode.E)&&(freeLook||!OverUi(ScreenMouse()));
        if(held!=null&&(rightDrag||keyRotate)&&!pointerDown&&!Input.GetMouseButtonDown(0)){
            bool roll=Input.GetKey(KeyCode.LeftShift)||Input.GetKey(KeyCode.RightShift);
            RotateHeld(Input.GetAxisRaw("Mouse X")*10,-Input.GetAxisRaw("Mouse Y")*10,roll);
            return;
        }
        if(freeLook){
            heading-=Input.GetAxisRaw("Mouse X")*.032f;
            pitch=Mathf.Clamp(pitch+Input.GetAxisRaw("Mouse Y")*.032f,-1.25f,1.25f);PointCamera();
            if(Input.GetMouseButtonDown(0))Interact(eye.ViewportPointToRay(new Vector3(.5f,.5f,0)));
            return;
        }
        Vector2 m=ScreenMouse();
        if(Input.GetMouseButtonDown(0)&&!OverUi(m)){pointerDown=true;lastMouse=m;dragDistance=0;}
        if(pointerDown&&Input.GetMouseButton(0)){
            var d=m-lastMouse;lastMouse=m;dragDistance+=Mathf.Abs(d.x)+Mathf.Abs(d.y);
            if(held!=null)RotateHeld(d.x,d.y,false);
            else{heading-=d.x*.004f;pitch=Mathf.Clamp(pitch-d.y*.004f,-1.25f,1.25f);PointCamera();}
        }
        if(pointerDown&&Input.GetMouseButtonUp(0)){
            pointerDown=false;
            if(dragDistance<5)Interact(eye.ScreenPointToRay(Input.mousePosition));
        }
    }
    void Update(){
        if(eye==null)return;
        if(study.active){study.Tick();return;}
        recording.Tick();
        if(!recording.running&&Input.GetKeyDown(KeyCode.R)){
            guided=false;pointerDown=false;Change((hall+1)%assets.data.rooms.Length);return;
        }
        if(guided){guideTime+=Time.unscaledDeltaTime;
            if(guideTime>=24||Input.GetKeyDown(KeyCode.Escape)){guided=false;Change(hall);}
            else{int next=(int)(guideTime/8);float u=guideTime%8;if(next!=hall)Change(next);
                float a=-.52f+u*.145f,r=4.65f+.56f*Mathf.Cos(u*.62f);
                eye.transform.position=new Vector3(r*Mathf.Sin(a),2.15f,-r*Mathf.Cos(a));heading=a;pitch=-.065f+.023f*Mathf.Sin(u*.6f);PointCamera();}
            return;
        }
        if(recording.running&&!inputBenchMode){RunRoute();return;}
        if(Input.GetKeyDown(KeyCode.F9)){BeginRecording();return;}
        if(Input.GetKeyDown(KeyCode.F8))Snap();
        if(freeLook&&Cursor.lockState!=CursorLockMode.Locked)SetFreeLook(false);
        if(Input.GetKeyDown(KeyCode.Escape)){SetFreeLook(false);Release();menu=false;return;}
        if(Input.GetKeyDown(KeyCode.F)){SetFreeLook(!freeLook);return;}
        if(Input.GetKeyDown(KeyCode.Alpha1))Change(0);if(Input.GetKeyDown(KeyCode.Alpha2))Change(1);if(Input.GetKeyDown(KeyCode.Alpha3))Change(2);
        PointerActions();
        float dx=(Input.GetKey(KeyCode.D)||Input.GetKey(KeyCode.RightArrow)?1:0)-(Input.GetKey(KeyCode.A)||Input.GetKey(KeyCode.LeftArrow)?1:0);
        float dz=(Input.GetKey(KeyCode.W)||Input.GetKey(KeyCode.UpArrow)?1:0)-(Input.GetKey(KeyCode.S)||Input.GetKey(KeyCode.DownArrow)?1:0);
        if(dx!=0||dz!=0)Move(eye.transform.position+Quaternion.Euler(0,-heading*Mathf.Rad2Deg,0)*new Vector3(dx,0,dz).normalized*(2.5f*Mathf.Min(Time.unscaledDeltaTime,.08f)));
    }
    int lastPulse;
    void BeginRecording(){
        SetFreeLook(false);guided=false;menu=false;showInfo=false;Change(0);lastPulse=-1;
        if(optMode>=2)useGUILayout=false;
        int rw=hmdWidth>0?hmdWidth:Screen.width, rh=hmdHeight>0?hmdHeight:Screen.height;
        recording.Begin(rw,rh,stereoMode,unthrottledMode,targetHz,benchDuration);
    }
    void RunRoute(){
        float logical=Mathf.Min(23.999f,(float)(24.0*recording.elapsed/benchDuration));
        int h=(int)(logical/8)%3;float a=logical%8;
        if(h!=hall)Change(h);
        if(a>5&&h<2)assets.GetHall(h+1);
        eye.transform.position=new Vector3(1.25f*Mathf.Sin(a*.65f),2.15f,-(6.1f-.40f*a));
        heading=.15f*Mathf.Sin(a*.85f);pitch=-.055f;PointCamera();
        int pulse=(int)(logical*2);if(pulse!=lastPulse){lastPulse=pulse;recording.InputNow();Pick(featured);}
        if(recording.elapsed>=benchDuration){
            Release();status=recording.Finish(benchOutPath);useGUILayout=true;
            if(HasArg(Environment.GetCommandLineArgs(),"-museumBench"))Application.Quit();
        }
    }
    void LateUpdate(){if(detail==null)return;pulses.Update();var pos=eye.transform.position;
        foreach(var d in detail)d.Select(pos);
        if(held!=null&&!manualRotation)held.transform.Rotate(Vector3.up,-Mathf.Min(Time.unscaledDeltaTime,.05f)*6.875f);}
    IEnumerator EndOfFrame(){
        var end=new WaitForEndOfFrame();
        while(true){yield return end;if(recording!=null)recording.Present();}
    }
    void OnEnable(){StartCoroutine(EndOfFrame());}
    void Snap(){SnapTo(Path.Combine(Application.persistentDataPath,"native-hall"+(hall+1)+".png"));}
    void SnapTo(string file){
        int aa=Mathf.Max(1,QualitySettings.antiAliasing);
        var rt=RenderTexture.GetTemporary(960,540,24,RenderTextureFormat.ARGB32,RenderTextureReadWrite.Default,aa);
        var oldTarget=eye.targetTexture;var oldActive=RenderTexture.active;float oldAspect=eye.aspect;bool oldEnabled=eye.enabled;
        eye.enabled=true;eye.targetTexture=rt;eye.aspect=960f/540;eye.Render();RenderTexture.active=rt;
        var tex=new Texture2D(960,540,TextureFormat.RGB24,false);tex.ReadPixels(new Rect(0,0,960,540),0,0);tex.Apply();
        File.WriteAllBytes(file,tex.EncodeToPNG());
        eye.targetTexture=oldTarget;eye.aspect=oldAspect;eye.enabled=oldEnabled;RenderTexture.active=oldActive;RenderTexture.ReleaseTemporary(rt);Destroy(tex);status=file;
    }
    void OnGUI(){if(assets==null||recording.running)return;
        if(font!=null)GUI.skin.font=font;
        if(freeLook){
            Color tint=GUI.color;GUI.color=new Color(.09f,.1f,.1f);GUI.DrawTexture(new Rect(Screen.width*.5f-3,Screen.height*.5f-3,6,6),Texture2D.whiteTexture);
            GUI.color=Color.white;GUI.DrawTexture(new Rect(Screen.width*.5f-2,Screen.height*.5f-2,4,4),Texture2D.whiteTexture);GUI.color=tint;
            GUI.Box(new Rect((Screen.width-490)*.5f,Screen.height-36,490,28),"WASD 行走 · R 切厅 · 左键交互 · 举起后按住 E 移动鼠标翻转 · Esc 返回");return;
        }
        if(study.active){study.Panel();return;}
        if(guided){if(GUI.Button(new Rect(12,12,130,32),"结束自动漫游")){guided=false;Change(hall);}return;}
        GUILayout.BeginArea(new Rect(8,6,Screen.width-16,showInfo?180:42),GUI.skin.box);
        GUILayout.BeginHorizontal();GUILayout.Label("器物馆 · 夜航藏室");for(int i=0;i<3;i++)if(GUILayout.Button(assets.data.rooms[i].name))Change(i);
        if(GUILayout.Button(held==null?"拿起展品":"放回展品")){recording.InputNow();Pick(selected);}
        if(GUILayout.Button("第一人称 (F)"))SetFreeLook(true);
        if(GUILayout.Button("观察台"))ObserveSelected();
        if(GUILayout.Button("漫游")){Release();guided=true;guideTime=hall*8;}
        if(GUILayout.Button("展签"))showInfo=!showInfo;if(GUILayout.Button("实验"))menu=!menu;GUILayout.EndHorizontal();
        if(showInfo){
            var e=selected.spec;GUILayout.Label(e.id+"   "+e.title+"  /  "+e.medium);GUILayout.Label(e.about);
            for(int first=0;first<hallPieces.Length;first+=4){
                GUILayout.BeginHorizontal();
                for(int j=first;j<Mathf.Min(first+4,hallPieces.Length);j++){
                    var piece=hallPieces[j];
                    if(GUILayout.Button(piece.spec.id+"  "+piece.spec.title))VisitPiece(piece);
                }
                GUILayout.EndHorizontal();
            }
        }
        GUILayout.EndArea();
        if(menu){GUILayout.BeginArea(new Rect(8,showInfo?194:50,390,190),GUI.skin.box);
            GUILayout.Label("F 第一人称 · R 切厅 · 举起后按住 E 或右键翻转 · Esc 返回");
            if(GUILayout.Button("运行 24 秒固定路线 (F9)"))BeginRecording();
            if(GUILayout.Button("保存同视角画面 (F8)"))Snap();
            if(GUILayout.Button(stereoMode?"关闭双目立体模拟 (Stereo)":"开启双目立体模拟 (Stereo)")){stereoMode=!stereoMode;ConfigureHmdSimulation();}
            if(GUILayout.Button(unthrottledMode?"恢复 VSync 锁帧":"解除 VSync 测极限帧率")){unthrottledMode=!unthrottledMode;QualitySettings.vSyncCount=unthrottledMode?0:1;}
            GUILayout.EndArea();}
        if(status.Length>0)GUI.Label(new Rect(10,Screen.height-30,Screen.width-20,28),status);
    }
}
