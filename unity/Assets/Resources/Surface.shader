// One shader for everything: surface colour, light, moving light net, dirt, and then the murky water between the surface and the camera.
Shader "SubVla/Surface"
{
    SubShader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" "DisableBatching" = "True" }
        Pass
        {
            Cull Off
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
            };

            Out vert(appdata_base v)
            {
                Out o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.world = mul(unity_ObjectToWorld, v.vertex).xyz;
                o.normal = UnityObjectToWorldNormal(v.normal);
                o.inside = v.vertex.xyz * _Size.xyz;                // metres on the object, so that the dirt moves with it
                return o;
            }

            float4 frag(Out i, fixed side : VFACE) : SV_Target
            {
                // An inside is only seen when the camera is too close to a surface (under 3 cm). Gazebo shows plain water there.
                if (side < 0)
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
