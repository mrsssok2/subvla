// Makes the front and hand pictures of recorded demonstrations. Started without a window by scripts/unity_render.py:
//   Unity.exe -batchmode -projectPath P -executeMethod SubVla.Render.Run -svJobs DIR -svOut DIR -svMinutes N
// Every number (places, sizes, colours, light) comes from Python (subvla_core/unity_scene.py), already in Unity's axes. Nothing is worked out here.
// Per job: OUT/NAME/front_0000.jpg ... and at the end OUT/NAME/DONE. Jobs with DONE are skipped, so the same command continues.
// Exit codes: 0 all done, 1 some jobs failed, 2 bad arguments, 3 the shader does not compile, 4 time is up or a STOP file was found.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using Debug = UnityEngine.Debug;

namespace SubVla
{
    [Serializable]
    public class Eye
    {
        public string name;
        public int width, height;
        public float vfov;
    }

    [Serializable]
    public class Thing
    {
        public string shape;        // box, cyl, ball
        public float[] scale;       // Unity's scale of the basic shape
        public float[] size;        // metres, for the dirt
        public float[] rgb;
        public float[] pose;        // position, forward, up; empty for things that move
    }

    [Serializable]
    public class Frame
    {
        public float t;
        public float[] eyes;        // 9 numbers per camera
        public float[] poses;       // 9 numbers per moving thing
    }

    [Serializable]
    public class Job
    {
        public int version;
        public string name;
        public float visibility;
        public float[] water, factor, sun, light, net;
        public Eye[] cameras;
        public Thing[] still, moving;
        public Frame[] frames;
    }

    public static class Render
    {
        const int Version = 1;
        const int Quality = 92;
        static readonly Dictionary<string, PrimitiveType> Shapes = new Dictionary<string, PrimitiveType>
        {
            { "box", PrimitiveType.Cube }, { "cyl", PrimitiveType.Cylinder }, { "ball", PrimitiveType.Sphere }
        };

        public static void Run()
        {
            int code = 1;
            try
            {
                code = Work();
            }
            catch (Exception e)
            {
                Debug.LogError("SUBVLA " + e);
            }
            EditorApplication.Exit(code);
        }

        static string Argument(string name)
        {
            string[] a = Environment.GetCommandLineArgs();
            int i = Array.IndexOf(a, name);
            return i >= 0 && i + 1 < a.Length ? a[i + 1] : null;
        }

        static int Work()
        {
            string jobs = Argument("-svJobs"), dest = Argument("-svOut");
            if (jobs == null || dest == null || !Directory.Exists(jobs) || !float.TryParse(Argument("-svMinutes"), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out float minutes))
            {
                Debug.LogError("SUBVLA bad arguments");
                return 2;
            }
            Shader shader = Resources.Load<Shader>("Surface");
            if (shader == null || ShaderUtil.ShaderHasError(shader) || !shader.isSupported)
            {
                Debug.LogError("SUBVLA the shader does not work");
                return 3;
            }
            Directory.CreateDirectory(dest);
            var material = new Material(shader);
            Stopwatch clock = Stopwatch.StartNew();
            int failed = 0, done = 0;
            foreach (string file in Directory.GetFiles(jobs, "*.json").OrderBy(f => f, StringComparer.Ordinal))
            {
                string name = Path.GetFileNameWithoutExtension(file), folder = Path.Combine(dest, name);
                if (File.Exists(Path.Combine(folder, "DONE")))
                    continue;
                if (clock.Elapsed.TotalMinutes > minutes || File.Exists(Path.Combine(dest, "STOP")))
                    return 4;
                try
                {
                    Job job = JsonUtility.FromJson<Job>(File.ReadAllText(file));
                    if (job == null || job.version != Version || job.name != name)
                        throw new InvalidDataException("not a job of this version");
                    Directory.CreateDirectory(folder);
                    Draw(job, folder, material);
                    File.WriteAllText(Path.Combine(folder, "DONE"), job.frames.Length.ToString(System.Globalization.CultureInfo.InvariantCulture));
                    done++;
                }
                catch (Exception e)
                {
                    failed++;
                    Debug.LogError("SUBVLA job " + name + ": " + e);
                }
                Debug.Log("SUBVLA jobs done " + done + ", failed " + failed + ", minutes " + clock.Elapsed.TotalMinutes.ToString("F1"));
            }
            return failed == 0 ? 0 : 1;
        }

        static Vector4 V4(float[] v)
        {
            return new Vector4(v[0], v[1], v[2], v.Length > 3 ? v[3] : 0f);
        }

        static void Place(Transform t, float[] v, int i)
        {
            t.SetPositionAndRotation(new Vector3(v[i], v[i + 1], v[i + 2]),
                Quaternion.LookRotation(new Vector3(v[i + 3], v[i + 4], v[i + 5]), new Vector3(v[i + 6], v[i + 7], v[i + 8])));
        }

        static Transform Make(Thing thing, Transform root, Material material)
        {
            GameObject g = GameObject.CreatePrimitive(Shapes[thing.shape]);
            UnityEngine.Object.DestroyImmediate(g.GetComponent<Collider>());
            g.transform.SetParent(root, false);
            g.transform.localScale = new Vector3(thing.scale[0], thing.scale[1], thing.scale[2]);
            MeshRenderer r = g.GetComponent<MeshRenderer>();
            r.sharedMaterial = material;
            r.shadowCastingMode = ShadowCastingMode.Off;
            r.receiveShadows = false;
            var own = new MaterialPropertyBlock();
            own.SetVector("_Rgb", V4(thing.rgb));                   // vectors, not colours: Unity must not convert them
            own.SetVector("_Size", V4(thing.size));
            r.SetPropertyBlock(own);
            return g.transform;
        }

        static void Draw(Job job, string folder, Material material)
        {
            var root = new GameObject("job");
            var targets = new List<RenderTexture>();
            var images = new List<Texture2D>();
            try
            {
                foreach (Thing s in job.still)
                    Place(Make(s, root.transform, material), s.pose, 0);
                Transform[] moving = job.moving.Select(m => Make(m, root.transform, material)).ToArray();
                var water = new Color(job.water[0], job.water[1], job.water[2], 1f);
                Shader.SetGlobalVector("_SvWater", V4(job.water));
                Shader.SetGlobalVector("_SvFactor", V4(job.factor));
                Shader.SetGlobalVector("_SvSun", V4(job.sun));
                Shader.SetGlobalVector("_SvLight", V4(job.light));
                Shader.SetGlobalFloat("_SvVisibility", job.visibility);
                var cameras = new List<Camera>();
                foreach (Eye e in job.cameras)
                {
                    // Linear: the numbers of the shader go into the file unchanged, whatever colour space the project has.
                    var target = new RenderTexture(e.width, e.height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.Linear) { antiAliasing = 1 };
                    targets.Add(target);
                    images.Add(new Texture2D(e.width, e.height, TextureFormat.RGB24, false, true));
                    var g = new GameObject("eye_" + e.name);
                    g.transform.SetParent(root.transform, false);
                    Camera c = g.AddComponent<Camera>();
                    c.enabled = false;
                    c.targetTexture = target;
                    c.aspect = (float)e.width / e.height;
                    c.fieldOfView = e.vfov;
                    c.nearClipPlane = 0.005f;          // the shader handles everything under 3 cm
                    c.farClipPlane = 60f;
                    c.allowHDR = false;
                    c.allowMSAA = false;
                    c.renderingPath = RenderingPath.Forward;
                    c.clearFlags = CameraClearFlags.SolidColor;
                    c.backgroundColor = QualitySettings.activeColorSpace == ColorSpace.Linear ? water.gamma : water;
                    cameras.Add(c);
                }
                for (int i = 0; i < job.frames.Length; i++)
                {
                    Frame f = job.frames[i];
                    for (int k = 0; k < moving.Length; k++)
                        Place(moving[k], f.poses, 9 * k);
                    Shader.SetGlobalVector("_SvNet", new Vector4(job.net[0], job.net[1], job.net[2] * f.t, 0f));
                    for (int k = 0; k < cameras.Count; k++)
                    {
                        Place(cameras[k].transform, f.eyes, 9 * k);
                        cameras[k].Render();
                        RenderTexture before = RenderTexture.active;
                        RenderTexture.active = targets[k];
                        images[k].ReadPixels(new Rect(0, 0, targets[k].width, targets[k].height), 0, 0, false);
                        RenderTexture.active = before;
                        File.WriteAllBytes(Path.Combine(folder, job.cameras[k].name + "_" + i.ToString("D4") + ".jpg"), images[k].EncodeToJPG(Quality));
                    }
                }
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(root);
                foreach (RenderTexture t in targets)
                {
                    t.Release();
                    UnityEngine.Object.DestroyImmediate(t);
                }
                foreach (Texture2D t in images)
                    UnityEngine.Object.DestroyImmediate(t);
            }
        }
    }
}
