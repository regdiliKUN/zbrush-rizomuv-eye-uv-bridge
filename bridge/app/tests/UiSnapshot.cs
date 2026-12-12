// 截图工具：在屏幕外把每个界面画成 PNG，用来核对排版和文字，不在用户屏幕上弹任何窗口。
// 用法: UiSnapshot.exe <输出目录> <状态 JSON（GET /api/status 的返回）> <包体目录>
// 编译见 tests\build_snapshot.cmd（和主程序共用 BridgeApp.cs、BridgeUi.cs）。
using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace FigureDecalAutoUV
{
    static class UiSnapshot
    {
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);

        static string outDir;

        [STAThread]
        static void Main(string[] a)
        {
            outDir = a[0];
            string pkg = a[2];
            Directory.CreateDirectory(outDir);
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            MainForm.SnapshotMode = true;

            var js = new JavaScriptSerializer();
            var status = js.Deserialize<Dictionary<string, object>>(File.ReadAllText(a[1], Encoding.UTF8));
            var cfg = (Dictionary<string, object>)status["cfg"];

            Save(new AdvancedForm(cfg), "adv");
            Save(new HelpForm(pkg), "help");
            Save(new LogForm(Path.Combine(pkg, "bridge", "logs")), "log");

            var m = new MainForm();
            Place(m);
            m.Render(Copy(status, null));
            Grab(m, "main_newest");
            var jobs = (ArrayList)status["jobs"];
            for (int i = 0; i < jobs.Count; i++) { m.SelectJob(i); Grab(m, "main_job" + i); }

            var paused = Copy(status, null); paused["running"] = false;
            m.Render(paused); Grab(m, "main_paused");

            var busy = Copy(status, null);
            busy["current"] = new Dictionary<string, object> { { "name", "左右眼贴.obj" } };
            busy["session"] = null; busy["queue"] = 2;
            m.Render(busy); Grab(m, "main_busy_first");

            var empty = Copy(status, new ArrayList());
            m.Render(empty); Grab(m, "main_empty");

            var noDir = Copy(status, null); noDir["status"] = "输入目录不存在: X:\\gone";
            m.Render(noDir); Grab(m, "main_nodir");
            m.Close();
        }

        // 每个控件在窗体客户区里的位置、大小、是否可见：排版对不对可以直接从数据看出来
        static void Dump(Form f, Control c, StreamWriter w, int depth)
        {
            foreach (Control k in c.Controls)
            {
                var r = f.RectangleToClient(k.RectangleToScreen(k.ClientRectangle));
                string t = (k.Text ?? "").Replace('\r', ' ').Replace('\n', ' ');
                if (t.Length > 30) t = t.Substring(0, 30);
                w.WriteLine("{0}{1} [{2},{3} {4}x{5}] vis={6} {7}", new string(' ', depth * 2), k.GetType().Name, r.X, r.Y, r.Width, r.Height, k.Visible, t);
                Dump(f, k, w, depth + 1);
            }
        }

        static Dictionary<string, object> Copy(Dictionary<string, object> s, ArrayList jobs)
        {
            var d = new Dictionary<string, object>(s);
            if (jobs != null) d["jobs"] = jobs;
            return d;
        }

        static void Place(Form f)
        {
            f.StartPosition = FormStartPosition.Manual;
            f.Location = new Point(-20000, -20000);
            f.ShowInTaskbar = false;
            f.Show();
            Application.DoEvents();
        }

        static void Grab(Form f, string name)
        {
            for (int i = 0; i < 5; i++) { Application.DoEvents(); System.Threading.Thread.Sleep(60); }
            using (var bmp = new Bitmap(f.Width, f.Height))
            {
                f.DrawToBitmap(bmp, new Rectangle(0, 0, f.Width, f.Height));   // 屏幕外只能用它；它画不出 NumericUpDown
                bmp.Save(Path.Combine(outDir, name + ".png"), ImageFormat.Png);
            }
            using (var w = new StreamWriter(Path.Combine(outDir, name + "_layout.txt"), false, Encoding.UTF8)) Dump(f, f, w, 0);
            Console.WriteLine(name + " " + f.Width + "x" + f.Height);
        }

        static void Save(Form f, string name)
        {
            Place(f);
            Grab(f, name);
            f.Close();
        }
    }
}
