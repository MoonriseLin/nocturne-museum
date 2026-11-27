using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEngine;

public static class MuseumBuild {
    const string Scene="Assets/Museum.unity";
    [MenuItem("Museum/Build Desktop Player")]
    public static void Build(){
        var target=EditorUserBuildSettings.activeBuildTarget;
        string name;
        switch(target){
            case BuildTarget.StandaloneWindows64: name="NocturneMuseum.exe";break;
            case BuildTarget.StandaloneLinux64: name="NocturneMuseum.x86_64";break;
            case BuildTarget.StandaloneOSX: name="NocturneMuseum.app";break;
            default: throw new InvalidOperationException("Select a desktop build target in File > Build Settings.");
        }
        PlayerSettings.companyName="Group25";PlayerSettings.productName="NocturneMuseum";
        PlayerSettings.defaultScreenWidth=960;PlayerSettings.defaultScreenHeight=540;
        PlayerSettings.fullScreenMode=FullScreenMode.Windowed;PlayerSettings.colorSpace=ColorSpace.Linear;
        PlayerSettings.enableFrameTimingStats=true;
        var dir=Path.GetFullPath("Build");Directory.CreateDirectory(dir);
        var report=BuildPipeline.BuildPlayer(new BuildPlayerOptions{scenes=new[]{Scene},target=target,locationPathName=Path.Combine(dir,name),options=BuildOptions.None});
        if(report.summary.result!=BuildResult.Succeeded)throw new Exception("Desktop build failed: "+report.summary.result);
        Debug.Log("Desktop build: "+report.summary.outputPath);
    }
}
