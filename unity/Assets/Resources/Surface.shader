// One shader for everything: surface colour, light, moving light net, dirt, and then the murky water between the surface and the camera.
Shader "SubVla/Surface"
{
    SubShader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" "DisableBatching" = "True" }
        Pass
        {
            Cull Back                                               // like Gazebo: a surface is invisible from inside (the front camera sits in the hull)
            ZWrite On
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 4.5
            #include "UnityCG.cginc"
            #include "Water.cginc"

            float4 _Rgb, _Size;                                     // per object
            float4 _SvWater, _SvFactor, _SvSun, _SvLight, _SvNet;   // per job. _SvLight: ambient, diffuse, dirt amount, dirt scale. _SvNet: strength, scale, time
            float _SvVisibility;

            struct Out
            {
                float4 pos : SV_POSITION;
                float3 world : TEXCOORD0;
                float3 normal : TEXCOORD1;
                float3 inside : TEXCOORD2;
                float ahead : TEXCOORD3;
            };

            Out vert(appdata_base v)
            {
                Out o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.world = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.normal = UnityObjectToWorldNormal(v.normal);
                o.inside = v.vertex.xyz * _Size.xyz;                // metres on the object, so that the dirt moves with it
                o.ahead = -UnityObjectToViewPos(v.vertex.xyz).z;    // metres in front of the camera
                return o;
            }

            float4 frag(Out i) : SV_Target
            {
                // Gazebo shows plain water where a surface is closer than its cameras can see (near clip in sdf.py), not what lies behind it.
                if (i.ahead < 0.03)
                    return float4(_SvWater.xyz, 1.0);
                float3 n = normalize(i.normal);
                float net = sv_caustic(i.world.x * _SvNet.y, i.world.z * _SvNet.y, _SvNet.z);
                float dirt = sv_noise(i.inside * _SvLight.w);
                float light = sv_light(_SvLight.x, _SvLight.y, dot(n, _SvSun.xyz), n.y, net, _SvNet.x, dirt, _SvLight.z);
                float3 own = float3(sv_curve(_Rgb.r * light), sv_curve(_Rgb.g * light), sv_curve(_Rgb.b * light));
                float3 seen = sv_murk(own, distance(i.world, _WorldSpaceCameraPos), _SvVisibility, _SvFactor.xyz, _SvWater.xyz);
                return float4(seen, 1.0);
            }
            ENDCG
        }
    }
}
