using System;
using System.IO;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Profiling;

[Serializable] public class NativeFrame {
    public double t,dt,cpu=-1,gpu=-1,managedMB,input_submit_ms=-1;
}
[Serializable] public class NativeHallTime {
    public int hall;
    public double interactive_ms;
}
[Serializable] public class NativeResults {
    public string exhibition="nocturne-21",platform,unity,cpuName,gpuName,graphicsApi;
    public int width,height,windowWidth,windowHeight,targetHz;
    public bool stereo,unthrottled;
    public double duration_s=24;
    public double first_ms;
    public List<NativeFrame> frames=new List<NativeFrame>(4096);
    public List<NativeHallTime> switches=new List<NativeHallTime>();
}
public sealed class MuseumRecording {
    NativeResults result;
    public bool running {get;private set;}
    double start,previous,first=-1,request,input=-1;
    int pendingHall=-1;
    NativeFrame current;
    FrameTiming[] timing=new FrameTiming[1];
    ulong lastTimestamp;
    public double elapsed {get{return Time.realtimeSinceStartupAsDouble-start;}}
    public void Begin(int renderWidth,int renderHeight,bool stereo,bool unthrottled,int targetHz,double durationSec) {
        start=Time.realtimeSinceStartupAsDouble;previous=start;lastTimestamp=0;running=true;input=-1;
        pendingHall=-1;
        result=new NativeResults {
            platform=Application.platform.ToString(),unity=Application.unityVersion,
            cpuName=SystemInfo.processorType,gpuName=SystemInfo.graphicsDeviceName,
            graphicsApi=SystemInfo.graphicsDeviceType.ToString(),
            width=renderWidth>0?renderWidth:Screen.width,
            height=renderHeight>0?renderHeight:Screen.height,
            windowWidth=Screen.width,windowHeight=Screen.height,
            stereo=stereo,unthrottled=unthrottled,targetHz=targetHz,
            duration_s=durationSec,first_ms=first
        };
    }
    public void OnHall(int hall,double requested){pendingHall=hall;request=requested;}
    public void InputNow(){input=Time.realtimeSinceStartupAsDouble;}
    public void Tick(){
        if(!running)return;
        double now=Time.realtimeSinceStartupAsDouble;
        current=new NativeFrame {t=(now-start)*1000,dt=(now-previous)*1000,managedMB=Profiler.GetMonoUsedSizeLong()/1048576.0};
        previous=now;
        FrameTimingManager.CaptureFrameTimings();
        if(FrameTimingManager.GetLatestTimings(1,timing)>0&&timing[0].frameStartTimestamp!=lastTimestamp){
            lastTimestamp=timing[0].frameStartTimestamp;
            if(timing[0].cpuFrameTime>0)current.cpu=timing[0].cpuFrameTime;
            if(timing[0].gpuFrameTime>0)current.gpu=timing[0].gpuFrameTime;
        }
    }
    public void Present(){
        double end=Time.realtimeSinceStartupAsDouble;
        if(pendingHall>=0){
            if(first<0)first=end*1000;
            if(running)result.switches.Add(new NativeHallTime{hall=pendingHall,interactive_ms=1000*(end-request)});
            pendingHall=-1;
        }
        if(running&&current!=null){
            if(input>=0)current.input_submit_ms=1000*(end-input);
            result.frames.Add(current);current=null;
        }
        input=-1;
    }
    public string Finish(string customPath=null){
        running=false;
        string file;
        if(!string.IsNullOrEmpty(customPath)){
            file=Path.GetFullPath(customPath);
            var dir=Path.GetDirectoryName(file);
            if(!string.IsNullOrEmpty(dir))Directory.CreateDirectory(dir);
        }else{
            file=Path.Combine(Application.persistentDataPath,"native-"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fff")+".json");
        }
        File.WriteAllText(file,JsonUtility.ToJson(result));
        Debug.Log("Museum measurements: "+file);
        return file;
    }
}
