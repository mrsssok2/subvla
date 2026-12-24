// Formulas of the pictures. The same as in subvla_core/water.py and subvla_core/unity_scene.py: scripts/check_unity.py compiles THIS file with a
// normal compiler and compares the numbers. So it may only use plain functions, float, float3, uint and int. No numbers of the water stand here:
// they come from Python with every job.
#ifndef SUBVLA_WATER
#define SUBVLA_WATER

// Light fades with distance, each colour at its own speed, and the colour of the water is added (water.py, murk).
float3 sv_murk(float3 rgb, float dist, float visibility, float3 factor, float3 water)
{
    float k = 3.912 / visibility * min(dist, 1000.0);
    float3 t = float3(exp(-k * factor.x), exp(-k * factor.y), exp(-k * factor.z));
    return rgb * t + water * (float3(1.0, 1.0, 1.0) - t);
}

// Moving net of light on upward faces, 0 to 1: the bright lines are where three waves cancel out.
float sv_caustic(float x, float y, float t)
{
    float a = sin(x + 1.3 * sin(0.7 * y + t)) + sin(1.1 * y + 1.7 * sin(0.6 * x - 0.8 * t)) + sin(0.8 * (x + y) + 1.2 * t);
    float b = 1.0 - abs(a) / 3.0;
    return b * b * b * b;
}

float sv_hash(int x, int y, int z)
{
    uint h = (uint)x * 73856093u ^ (uint)y * 19349663u ^ (uint)z * 83492791u;
    h = (h ^ (h >> 13)) * 1274126177u;
    h = h ^ (h >> 16);
    return (float)(h & 65535u) / 65535.0;
}

// Smooth random pattern, 0 to 1: dirt and growth on the surfaces.
float sv_noise(float3 p)
{
    float fx = floor(p.x), fy = floor(p.y), fz = floor(p.z);
    int x = (int)fx, y = (int)fy, z = (int)fz;
    float u = p.x - fx, v = p.y - fy, w = p.z - fz;
    u = u * u * (3.0 - 2.0 * u);
    v = v * v * (3.0 - 2.0 * v);
    w = w * w * (3.0 - 2.0 * w);
    float a = lerp(lerp(sv_hash(x, y, z), sv_hash(x + 1, y, z), u), lerp(sv_hash(x, y + 1, z), sv_hash(x + 1, y + 1, z), u), v);
    float b = lerp(lerp(sv_hash(x, y, z + 1), sv_hash(x + 1, y, z + 1), u), lerp(sv_hash(x, y + 1, z + 1), sv_hash(x + 1, y + 1, z + 1), u), v);
    return lerp(a, b, w);
}

// Brightness of a surface. facing: how much it looks at the light (0 to 1); up: how much it looks up.
float sv_light(float ambient, float diffuse, float facing, float up, float net, float netStrength, float dirt, float dirtAmount)
{
    float sun = diffuse * max(0.0, facing) * (1.0 + netStrength * max(0.0, up) * (net - 0.35) * 2.0);
    return max(0.0, ambient + sun) * (1.0 - dirtAmount * dirt);
}

// Linear light to picture values, as Gazebo's camera does it (sRGB curve).
float sv_curve(float v)
{
    v = min(max(v, 0.0), 1.0);
    return v <= 0.0031308 ? 12.92 * v : 1.055 * pow(abs(v), 1.0 / 2.4) - 0.055;
}
#endif
