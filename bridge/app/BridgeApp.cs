// 手办水贴自动展UV（Figure Decal Auto UV）— 桌面窗口
//
// 本文件是底层：程序入口、找 RizomUV 2024.1、后台 bridge.py 的本机接口（127.0.0.1:8777）、进程兜底。
// 界面在 BridgeUi.cs。展开、度量、验收仍全部在 bridge.py 里。
// 用 Windows 自带的 .NET Framework 4.x 编译，见 build.cmd。
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("手办水贴自动展UV")]
[assembly: AssemblyProduct("手办水贴自动展UV")]
[assembly: AssemblyDescription("ZBrush 手办水贴导出 OBJ 后自动用 RizomUV 2024.1 展开 UV 并放进 0-1 方框")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

namespace FigureDecalAutoUV
{
    static class Program
    {
        public const string Title = "手办水贴自动展UV";

        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindow(string cls, string title);

        // 意外错误写进 bridge\logs\app_error.txt，并提示，而不是悄悄退出
        static void Report(Exception e)
        {
            try
            {
                var dir = Path.Combine(Path.GetDirectoryName(Application.ExecutablePath), "bridge", "logs");
                Directory.CreateDirectory(dir);
                File.AppendAllText(Path.Combine(dir, "app_error.txt"), DateTime.Now.ToString("s") + "  " + e + "\r\n\r\n", Encoding.UTF8);
                MessageBox.Show("程序出错了，详情已写入 bridge\\logs\\app_error.txt。\n\n" + (e == null ? "" : e.Message), Title,
                                MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            catch { }
        }

        [STAThread]
        static void Main()
        {
            bool first;
            using (var mutex = new Mutex(true, "FigureDecalAutoUV.SingleInstance", out first))
            {
                if (!first)
                {
                    // 已经开着：把那个窗口叫到前面，自己退出
                    IntPtr h = FindWindow(null, Title);
                    if (h != IntPtr.Zero)
                    {
                        if (IsIconic(h)) ShowWindow(h, 9);
                        SetForegroundWindow(h);
                    }
                    return;
                }
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                Application.ThreadException += (s, e) => Report(e.Exception);
                AppDomain.CurrentDomain.UnhandledException += (s, e) => Report(e.ExceptionObject as Exception);
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new MainForm());
            }
        }
    }

    // ---------------------------------------------------------------- 找 RizomUV 2024.1
    static class RizomLocator
    {
        public static bool IsComplete(string dir)
        {
            if (string.IsNullOrWhiteSpace(dir)) return false;
            try
            {
                return File.Exists(Path.Combine(dir, "rizomuv.exe"))
                    && File.Exists(Path.Combine(dir, "python.exe"))
                    && File.Exists(Path.Combine(dir, "python310.dll"))
                    && File.Exists(Path.Combine(dir, "RizomUVLink", "win", "rizomuvlink_python310.pyd"));
            }
            catch { return false; }
        }

        // 与「① 双击这里启动（浏览器版）.cmd」相同的顺序和记忆文件
        public static string Find(string savedFile)
        {
            var cands = new List<string>();
            try
            {
                if (File.Exists(savedFile))
                    cands.Add(File.ReadAllText(savedFile, Encoding.Default).Trim().Trim('"').Trim());
            }
            catch { }
            cands.Add(@"C:\RizomUV\2024.1");
            try
            {
                using (var hk = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64))
                using (var lab = hk.OpenSubKey(@"SOFTWARE\Rizom Lab"))
                {
                    if (lab != null)
                        foreach (var name in lab.GetSubKeyNames().Where(n => n.EndsWith(" 2024.1")))
                            using (var k = lab.OpenSubKey(name + @"\rizomuv.exe"))
                            {
                                var v = k == null ? null : k.GetValue("") as string;
                                if (!string.IsNullOrEmpty(v)) cands.Add(Path.GetDirectoryName(v));
                            }
                }
            }
            catch { }
            cands.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Rizom Lab", "RizomUV 2024.1"));
            foreach (var c in cands) if (IsComplete(c)) return c;
            return null;
        }

        public static void Remember(string savedFile, string dir)
        {
            try { File.WriteAllText(savedFile, "\"" + dir + "\"\r\n", Encoding.Default); } catch { }
        }
    }

    // ---------------------------------------------------------------- 后台 bridge.py 的接口
    class BridgeApi
    {
        readonly string baseUrl;
        readonly int port;
        readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 16 * 1024 * 1024 };
        public BridgeApi(int port) { this.port = port; baseUrl = "http://127.0.0.1:" + port + "/"; }

        string Call(string path, string method, string body, int timeoutMs)
        {
            var req = (HttpWebRequest)WebRequest.Create(baseUrl + path);
            req.Proxy = null;
            req.Method = method;
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            if (body != null)
            {
                var b = Encoding.UTF8.GetBytes(body);
                req.ContentType = "application/json; charset=utf-8";
                req.ContentLength = b.Length;
                using (var s = req.GetRequestStream()) s.Write(b, 0, b.Length);
            }
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var r = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                return r.ReadToEnd();
        }

        public Dictionary<string, object> Status(int timeoutMs = 3000)
        {
            return json.Deserialize<Dictionary<string, object>>(Call("api/status", "GET", null, timeoutMs));
        }
        public void Post(string path, object body = null)
        {
            Call(path, "POST", body == null ? "{}" : json.Serialize(body), 5000);
        }

        // "free" / "bridge" / "other"
        // 先单独试连端口：Windows 对本机没人监听的端口要约 2 秒才回「拒绝连接」，
        // 直接发 HTTP 会被当成超时，误判为「被占用」。
        public string PortOwner()
        {
            try
            {
                using (var c = new System.Net.Sockets.TcpClient())
                {
                    var t = c.ConnectAsync("127.0.0.1", port);
                    if (!t.Wait(4000) || !c.Connected) return "free";
                }
            }
            catch { return "free"; }
            try
            {
                var d = Status(5000);
                return d.ContainsKey("cfg") && d.ContainsKey("queue") ? "bridge" : "other";
            }
            catch { return "other"; }
        }
    }

    // ---------------------------------------------------------------- 作业对象：窗口退出时后台和它开的 RizomUV 一起结束
    static class KillOnClose
    {
        [StructLayout(LayoutKind.Sequential)]
        struct BASIC { public long a, b; public uint LimitFlags; public UIntPtr c, d; public uint e; public UIntPtr f; public uint g, h; }
        [StructLayout(LayoutKind.Sequential)]
        struct IO { public ulong a, b, c, d, e, f; }
        [StructLayout(LayoutKind.Sequential)]
        struct EXT { public BASIC Basic; public IO Io; public UIntPtr p, q, r, s; }
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr a, string name);
        [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr job, int cls, ref EXT info, uint len);
        [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr proc);
        static IntPtr job = IntPtr.Zero;

        // 进程退出（包括崩溃、被结束）时系统关闭作业句柄，作业里的进程全部结束；
        // 后台以后再开的 RizomUV 自动进入同一个作业。
        public static void Add(Process p)
        {
            try
            {
                if (job == IntPtr.Zero)
                {
                    job = CreateJobObject(IntPtr.Zero, null);
                    var info = new EXT();
                    info.Basic.LimitFlags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                    SetInformationJobObject(job, 9, ref info, (uint)Marshal.SizeOf(typeof(EXT)));
                }
                AssignProcessToJobObject(job, p.Handle);
            }
            catch { }
        }
    }

}
