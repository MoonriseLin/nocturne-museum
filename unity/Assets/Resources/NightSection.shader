Shader "Nocturne/Study surface" {
Properties {
  _Color ("Tint", Color) = (1,1,1,1)
  _MainTex ("Albedo", 2D) = "white" {}
  _Metallic ("Metalness", Range(0,1)) = 0
  _Glossiness ("Smoothness", Range(0,1)) = .65
  _Slice ("Local section plane", Float) = .1
  _Cut ("Section enabled", Float) = 0
}
SubShader {
  Tags { "RenderType"="Opaque" }
  Cull Off
  CGPROGRAM
  #pragma target 3.0
  #pragma surface surf Standard vertex:vert addshadow
  sampler2D _MainTex; fixed4 _Color; half _Metallic, _Glossiness; float _Slice, _Cut;
  struct Input { float2 uv_MainTex; float objectX; float4 color : COLOR; };
  void vert(inout appdata_full v, out Input o) { UNITY_INITIALIZE_OUTPUT(Input, o); o.objectX = v.vertex.x; }
  void surf(Input IN, inout SurfaceOutputStandard o) {
    if (_Cut > .5) clip(IN.objectX + _Slice);
    o.Albedo = tex2D(_MainTex, IN.uv_MainTex).rgb * _Color.rgb * IN.color.rgb;
    o.Metallic = _Metallic; o.Smoothness = _Glossiness; o.Alpha = 1;
  }
  ENDCG
}
Fallback "Standard"
}
