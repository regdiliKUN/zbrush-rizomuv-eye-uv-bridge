// 手办水贴自动展UV（Figure Decal Auto UV）— 界面
//
// 设计原则（2026-12-05 按「第一次用、没看说明的人」重做）：
//   主界面只放新手需要的东西：这是干什么的、三步用法、两个文件夹、一句话状态、处理结果。
//   技术参数全部收进「高级设置」，每一项都配一句大白话；技术日志收进「详细日志」。
//   所有结果和错误都翻译成人话，并告诉用户下一步怎么做。
// 只用 C# 5 语法：Windows 自带的 csc（.NET Framework 4.x）不支持更新的写法。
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
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace FigureDecalAutoUV
{
    // ---------------------------------------------------------------- 颜色、字体、按钮、卡片
    static class Theme
    {
        public static readonly Color Ink = Color.FromArgb(29, 33, 41);
        public static readonly Color Dim = Color.FromArgb(96, 104, 118);
        public static readonly Color Line = Color.FromArgb(222, 226, 232);
        public static readonly Color Paper = Color.FromArgb(243, 245, 248);
        public static readonly Color Soft = Color.FromArgb(248, 249, 251);
        public static readonly Color Teal = Color.FromArgb(14, 116, 128);
        public static readonly Color Ok = Color.FromArgb(18, 140, 80);
        public static readonly Color Bad = Color.FromArgb(200, 45, 35);
        public static readonly Color Busy = Color.FromArgb(205, 120, 0);
        public static readonly Color Grey = Color.FromArgb(135, 143, 156);

        public static Font F(float size) { return new Font("Microsoft YaHei UI", size); }
        public static Font B(float size) { return new Font("Microsoft YaHei UI", size, FontStyle.Bold); }

        // kind: 0 普通，1 主要（实心青色），2 深色顶栏上的描边按钮
        // 按钮用固定尺寸，按 96 DPI 量文字宽度，交给窗体缩放一次。
        // 不能用 AutoSize：200% 缩放下它按已放大的文字量宽度，窗体缩放时又放大一次，按钮会变成两倍宽。
        static float dpiK;
        public static int Px96(string text, Font font)
        {
            if (dpiK == 0) using (var g = Graphics.FromHwnd(IntPtr.Zero)) dpiK = g.DpiX / 96f;
            return (int)Math.Ceiling(TextRenderer.MeasureText(text, font).Width / dpiK);
        }

        public static Button Btn(string text, int kind)
        {
            var b = new Button { Text = text, AutoSize = false, FlatStyle = FlatStyle.Flat, Font = F(9.5f),
                                 Margin = new Padding(4), Cursor = Cursors.Hand, UseVisualStyleBackColor = false };
            b.Size = new Size(Px96(text, b.Font) + 32, 34);
            b.FlatAppearance.BorderSize = kind == 1 ? 0 : 1;
            if (kind == 1) { b.BackColor = Teal; b.ForeColor = Color.White; }
            else if (kind == 2)
            {
                b.BackColor = Color.FromArgb(40, 70, 100); b.ForeColor = Color.White;
                b.FlatAppearance.BorderColor = Color.FromArgb(150, 200, 215);
            }
            else { b.BackColor = Color.White; b.ForeColor = Ink; b.FlatAppearance.BorderColor = Color.FromArgb(196, 202, 212); }
            return b;
        }

        public static void SetPrimary(Button b, bool primary)
        {
            b.FlatAppearance.BorderSize = primary ? 0 : 1;
            b.BackColor = primary ? Teal : Color.White;
            b.ForeColor = primary ? Color.White : Ink;
        }

        // 一行按钮。不能用 FlowLayoutPanel：200% 缩放下它会把自动大小的按钮再放大一遍。
        public static TableLayoutPanel Row(bool alignRight, params Control[] items)
        {
            var t = new TableLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, RowCount = 1,
                                           ColumnCount = items.Length + (alignRight ? 1 : 0), Margin = new Padding(0), BackColor = Color.Transparent };
            int c = 0;
            if (alignRight) { t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100)); c = 1; }
            foreach (var it in items) { t.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize)); t.Controls.Add(it, c++, 0); }
            return t;
        }

        public static Panel Card(string title)
        {
            var card = new Panel { Dock = DockStyle.Fill, BackColor = Color.White, Padding = new Padding(18, 12, 16, 14), Margin = new Padding(0) };
            card.Paint += (s, e) => { using (var p = new Pen(Line)) e.Graphics.DrawRectangle(p, 0, 0, card.Width - 1, card.Height - 1); };
            var head = new Label { Text = title, Dock = DockStyle.Top, Height = 34, Font = B(11.5f), ForeColor = Ink };
            var body = new Panel { Dock = DockStyle.Fill, Name = "body" };
            card.Controls.Add(body);
            card.Controls.Add(head);
            return card;
        }

        public static Control Body(Panel card) { return card.Controls["body"]; }

        public static Label Text(string s, float size, Color color)
        {
            return new Label { Text = s, AutoSize = true, Font = F(size), ForeColor = color, Margin = new Padding(0, 2, 0, 2) };
        }
    }

    // ---------------------------------------------------------------- 竖排容器：每个控件一行，铺满宽度，长文字自动换行
    // 两个实测的坑：
    //   · FlowLayoutPanel 在 200% 缩放下会把子控件的边距和自动大小反复放大，内容被挤到几千像素以外；
    //   · 铺满（Dock=Fill）的表格会把多出来的高度全给最后一行，最后一个控件被挤到底下看不见。
    // 所以：里面一张「内容多高就多高」的单列表格，外面一个面板负责滚动。
    class Stack : Panel
    {
        readonly TableLayoutPanel inner;

        public Stack()
        {
            AutoScroll = true;
            Dock = DockStyle.Fill;
            inner = new TableLayoutPanel { Dock = DockStyle.Top, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                                           ColumnCount = 1, GrowStyle = TableLayoutPanelGrowStyle.AddRows, Margin = new Padding(0) };
            inner.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            Controls.Add(inner);
        }

        public void Add(Control c)
        {
            c.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;   // 铺满宽度；自动大小的标签据此换行
            inner.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            inner.Controls.Add(c, 0, inner.RowCount);
            inner.RowCount++;
        }
    }

    // ---------------------------------------------------------------- 一行：左边一个铺满的控件，右边几个固定宽度的控件，全部垂直居中
    // 不用单行表格：实测 200% 缩放下它算行高不可靠，按钮会超出行高被截掉，数字框整行被挤到行外看不见。
    class LineRow : Panel
    {
        readonly Control fill;
        readonly List<Control> right = new List<Control>();

        public LineRow(Control fill, params Control[] rightItems)
        {
            this.fill = fill;
            Controls.Add(fill);
            foreach (var c in rightItems) { right.Add(c); Controls.Add(c); }
            Height = 40;
            Margin = new Padding(0, 3, 0, 3);
        }

        protected override void OnLayout(LayoutEventArgs e)
        {
            base.OnLayout(e);
            int gap = LogicalToDeviceUnits(6);
            int x = ClientSize.Width;
            for (int i = right.Count - 1; i >= 0; i--)
            {
                var c = right[i];
                x -= c.Width;
                c.Location = new Point(x, (ClientSize.Height - c.Height) / 2);
                x -= gap;
            }
            if (!(fill is Label && ((Label)fill).AutoSize)) fill.Width = Math.Max(20, x);
            fill.Location = new Point(0, (ClientSize.Height - fill.Height) / 2);
        }
    }

    // ---------------------------------------------------------------- 把后台的结果和错误翻译成人话
    static class Plain
    {
        public static double Num(object o)
        {
            try { return o == null ? 0 : Convert.ToDouble(o, CultureInfo.InvariantCulture); } catch { return 0; }
        }

        public static string Str(object o) { return o == null ? "" : Convert.ToString(o, CultureInfo.InvariantCulture); }

        public static object Get(Dictionary<string, object> d, string k)
        {
            object v;
            return d != null && d.TryGetValue(k, out v) ? v : null;
        }

        // 拉伸比 1.20 → 变形 20%
        public static double Pct(object ratio) { double r = Num(ratio); return r <= 0 ? 0 : Math.Max(0, (r - 1) * 100); }

        public static string PctText(double p) { return p.ToString(p < 10 ? "0.0" : "0", CultureInfo.InvariantCulture) + "%"; }

        public static string Grade(double p)
        {
            if (p < 5) return "很小";
            if (p < 10) return "较小";
            if (p <= 20) return "在合格范围内";
            return "偏大";
        }

        // 0 合格，1 不合格（有结果文件但没达标），2 没成功（没有结果文件）
        public static int Kind(Dictionary<string, object> job)
        {
            if (Get(job, "ok") is bool && (bool)Get(job, "ok")) return 0;
            return string.IsNullOrEmpty(Get(job, "out") as string) ? 2 : 1;
        }

        public static string KindText(int k) { return k == 0 ? "✓ 合格" : k == 1 ? "✗ 不合格" : "✗ 没成功"; }

        public static string Time(object t)
        {
            DateTime d;
            if (DateTime.TryParseExact(Str(t), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out d))
                return d.Date == DateTime.Today ? d.ToString("HH:mm") : d.ToString("MM-dd HH:mm");
            return Str(t);
        }

        // 后台的原始说明 → 原因 + 下一步
        public static void Explain(string msg, out string reason, out string todo)
        {
            string m = msg ?? "";
            if (m.Contains("拉伸"))
            {
                reason = "展开后变形偏大，超过了合格标准。";
                todo = "水贴很弯时，请确认「高级设置」里「变形太大时自动剪开再展开」是勾选的；也可以在 ZBrush 里给水贴多留一道缝再导出，或者在「高级设置」里放宽合格标准。";
            }
            else if (m.Contains("翻面"))
            {
                reason = "有一小块 UV 正反面颠倒了。";
                todo = "通常是模型本身有折叠的面。在 ZBrush 里检查提取出的水贴（Tool › Geometry › Mesh Integrity），修好后重新导出。";
            }
            else if (m.Contains("重叠"))
            {
                reason = "有 UV 块叠在了一起。";
                todo = "在「高级设置」里把「UV 块之间的空隙」调大一点（例如 0.008），然后在 ZBrush 里重新导出一次。";
            }
            else if (m.Contains("拓扑不一致"))
            {
                reason = "结果模型的点数或面数和导出的不一样，结果不可靠。";
                todo = "在 ZBrush 里重新导出再试；还出现的话，点「查看详细日志」，把内容发给技术人员。";
            }
            else if (m.Contains("没有面数据"))
            {
                reason = "这个文件里没有模型面，可能导出了空的或者不对的子工具。";
                todo = "在 ZBrush 的子工具列表里选中提取出的水贴，再点 Tool › Export 导出。";
            }
            else if (m.Contains("解析失败"))
            {
                reason = "这个文件读不出来，可能还没导出完，或者文件损坏了。";
                todo = "在 ZBrush 里重新导出一次。";
            }
            else if (m.Contains("输入文件不存在"))
            {
                reason = "文件在处理之前被移走或删掉了。";
                todo = "在 ZBrush 里重新导出一次。";
            }
            else if (m.Contains("可执行文件不存在"))
            {
                reason = "找不到 RizomUV 程序。";
                todo = "点右上角「高级设置」，重新选择 RizomUV 2024.1 的 rizomuv.exe。";
            }
            else if (m.Contains("启动即退出") || m.Contains("未监听") || m.Contains("握手失败") || m.Contains("可用 TCP 端口"))
            {
                reason = "RizomUV 没能正常启动。";
                todo = "先单独双击打开 RizomUV 2024.1，看它能不能正常打开（许可有效）。如果它自己打开也闪退，多半是显卡驱动太旧，或者是在远程桌面、虚拟机里用（RizomUV 需要显卡的 OpenGL 支持），要先解决这个。RizomUV 能正常打开后，在 ZBrush 里重新导出一次。";
            }
            else if (m.Contains("退出"))
            {
                reason = "RizomUV 在处理中途关掉了（可能是被手动关了，或者它自己出错退出了）。";
                todo = "在 ZBrush 里重新导出一次就行，本软件会自动重新打开 RizomUV。处理的时候请不要关 RizomUV 窗口。";
            }
            else if (m.Contains("步骤") && m.Contains("失败"))
            {
                reason = "RizomUV 处理超时，没有完成。";
                todo = "模型可能太大或太复杂。重新导出再试；必要时在 ZBrush 里降低水贴的面数。";
            }
            else if (m.Contains("bbox"))
            {
                reason = "展开后的形状不正常（几乎是一条线或一个点）。";
                todo = "检查导出的水贴是不是完整的一片面，再重新导出。";
            }
            else if (m.Contains("未落入"))
            {
                reason = "没能把 UV 放进 0–1 方框。";
                todo = "在「高级设置」里把「UV 块之间的空隙」和「离方框边缘的距离」调小一点，再重新导出。";
            }
            else if (m.Contains("未生成") || m.Contains("没有 UV"))
            {
                reason = "RizomUV 没能完成展开。";
                todo = "在 ZBrush 里重新导出一次再试；反复出现的话，点「查看详细日志」，或者关掉本软件重新打开。";
            }
            else
            {
                reason = "处理时出了问题。";
                todo = "在 ZBrush 里重新导出一次再试；反复出现的话，点「查看详细日志」，把内容发给技术人员。";
            }
        }

        public static string ShortReason(Dictionary<string, object> job)
        {
            int k = Kind(job);
            if (k == 0) return "合格";
            string r, t;
            Explain(Str(Get(job, "message")), out r, out t);
            return r;
        }

        // 选中一条结果时的整段说明
        public static string Detail(Dictionary<string, object> job, Dictionary<string, object> cfg)
        {
            var sb = new StringBuilder();
            int k = Kind(job);
            var m = Get(job, "metrics") as Dictionary<string, object>;
            string outPath = Get(job, "out") as string;
            double limit = Pct(Get(cfg, "gate_p95"));
            if (limit <= 0) limit = 20;
            sb.Append(KindText(k)).Append("　·　").Append(Str(Get(job, "name")))
              .Append("　·　用时 ").Append(Num(Get(job, "seconds")).ToString("0.0", CultureInfo.InvariantCulture)).Append(" 秒")
              .Append("　·　").Append(Plain.Time(Get(job, "time"))).Append("\r\n\r\n");

            if (k == 0)
            {
                sb.Append("UV 已经展开，并整齐放进了 0–1 方框（UDIM 1001）。\r\n");
                if (m != null)
                {
                    double p95 = Pct(Get(m, "p95")), p99 = Pct(Get(m, "p99"));
                    sb.Append("· 变形").Append(Grade(p95)).Append("：大部分区域不超过 ").Append(PctText(p95))
                      .Append("，几乎所有区域不超过 ").Append(PctText(p99)).Append("（合格标准是 ").Append(PctText(limit)).Append("）。\r\n");
                    int isl = (int)Num(Get(m, "islands_uv"));
                    int parts = (int)Num(Get(job, "parts"));
                    if (!string.IsNullOrEmpty(Get(job, "cut") as string))
                        sb.Append("· 水贴比较弯，已经自动剪开再展开，现在共 ").Append(isl).Append(" 块")
                          .Append(parts > 0 ? "（原来是 " + parts + " 片）" : "").Append("。这是正常的，变形因此更小。\r\n");
                    else
                        sb.Append("· UV 共 ").Append(isl).Append(" 块").Append(parts == isl ? "，和模型的片数一一对应" : "").Append("。\r\n");
                    sb.Append("· 没有重叠，没有翻转。\r\n");
                }
                sb.Append("\r\n结果文件：").Append(Path.GetFileName(outPath ?? "")).Append("\r\n");
                sb.Append("双击这一行，或点下面「打开结果所在文件夹」就能找到它。最新的结果也会显示在 RizomUV 窗口里。");
                return sb.ToString();
            }

            string reason, todo;
            Explain(Str(Get(job, "message")), out reason, out todo);
            if (m != null && Str(Get(job, "message")).Contains("拉伸"))
                reason = "展开后变形偏大：大部分区域约 " + PctText(Pct(Get(m, "p95"))) + "，超过了合格标准 " + PctText(limit) + "。";
            sb.Append("原因：").Append(reason).Append("\r\n\r\n");
            sb.Append("怎么办：").Append(todo).Append("\r\n");
            if (todo.Contains("重新导出"))
                sb.Append("（重新导出时覆盖原来的文件就行，会自动再处理一次；文件没变的话不会重复处理。）\r\n");
            else
                sb.Append("改好后在 ZBrush 里重新导出（覆盖原来的文件），就会自动再处理一次；文件没变的话不会重复处理。\r\n");
            if (k == 1 && !string.IsNullOrEmpty(outPath))
                sb.Append("\r\n结果文件仍然保留着：").Append(Path.GetFileName(outPath)).Append("，可以打开看看。\r\n");
            sb.Append("\r\n技术信息：").Append(Str(Get(job, "message")));
            return sb.ToString();
        }
    }

    // ---------------------------------------------------------------- 顶栏：与图标同色系的渐变
    class HeaderPanel : Panel
    {
        public Image Logo;
        public HeaderPanel() { DoubleBuffered = true; }
        protected override void OnPaint(PaintEventArgs e)
        {
            var r = ClientRectangle;
            if (r.Width <= 0 || r.Height <= 0) return;
            using (var b = new LinearGradientBrush(r, Color.FromArgb(30, 36, 84), Color.FromArgb(8, 92, 108), 0f))
                e.Graphics.FillRectangle(b, r);
            using (var p = new Pen(Color.FromArgb(130, 236, 222), 2))
                e.Graphics.DrawLine(p, 0, r.Bottom - 1, r.Right, r.Bottom - 1);
            if (Logo != null)
            {
                e.Graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                int s = r.Height - 20;
                e.Graphics.DrawImage(Logo, new Rectangle(r.Height / 5, 10, s, s));
            }
        }
    }

    // ---------------------------------------------------------------- 主窗口
    class MainForm : Form
    {
        // 只给截图工具（tests/ui_snapshot）用：不启动后台、不挪窗口位置。正常运行时始终是 false。
#pragma warning disable 0649   // 只由截图工具赋值，主程序里本来就一直是 false
        internal static bool SnapshotMode;
#pragma warning restore 0649

        readonly string pkgDir, bridgeDir, savedFile;
        readonly int port = 8777;
        BridgeApi api;
        Process backend;          // 本窗口启动的 bridge.py；连到已开着的后台时为 null
        string rizomDir;          // 启动后台用的 RizomUV 2024.1 文件夹
        int restarts;             // 后台意外退出后自动重启的次数
        System.Threading.Timer poller;
        int polling;
        bool closing, connected, running;
        string jobsKey = "";
        Dictionary<string, object> cfg;
        LogForm logForm;
        HelpForm helpForm;

        HeaderPanel head;
        Panel banner;
        Label lblDot, lblHead, lblDetail, lblRizom;
        Panel emptyPanel;
        Label emptyText;
        const string EmptyHint = "还没有处理记录。\n\n按左边三步在 ZBrush 里导出一个 OBJ；\n或者先用自带的示例眼贴（真实从 ZBrush 提取的）试一下，\n大约半分钟就能看到效果：";
        Button btnToggle, btnSample, btnSample2, btnOpenResult, btnAdvanced;
        TextBox tIn, tOut, tDetail;
        ListView lv;
        ToolTip tip;

        public MainForm()
        {
            pkgDir = Path.GetDirectoryName(Application.ExecutablePath);
            bridgeDir = Path.Combine(pkgDir, "bridge");
            savedFile = Path.Combine(bridgeDir, "rizomuv_dir.txt");

            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);   // 按 96 DPI 设计，由窗体按系统缩放统一放大
            AutoScaleMode = AutoScaleMode.Dpi;
            Text = Program.Title;
            Font = Theme.F(9.5f);
            BackColor = Theme.Paper;
            StartPosition = FormStartPosition.CenterScreen;
            MinimumSize = new Size(1040, 760);
            Size = new Size(1220, 880);
            try { Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico")); } catch { }
            tip = new ToolTip { AutoPopDelay = 20000, InitialDelay = 400, ReshowDelay = 200, ShowAlways = true };
            BuildUi();
            if (SnapshotMode) lblRizom.Text = "RizomUV 2024.1：已找到 ✓";   // 截图里不显示「正在查找」
            ResumeLayout(false);
            PerformLayout();
            Load += (s, e) => { if (!SnapshotMode) FitToScreen(); FitColumns(); };
            Shown += (s, e) => { if (!SnapshotMode) BeginInvoke(new Action(StartBackend)); };
            FormClosing += OnClosingWindow;
        }

        // 窗体按 DPI 放大后才知道真实大小：放不下就缩到工作区内，再居中（否则 200% 缩放时下半截会跑出屏幕）
        void FitToScreen()
        {
            var wa = Screen.FromPoint(Cursor.Position).WorkingArea;
            int w = Math.Min(Width, wa.Width - 40), h = Math.Min(Height, wa.Height - 40);
            Bounds = new Rectangle(wa.Left + (wa.Width - w) / 2, wa.Top + (wa.Height - h) / 2, w, h);
        }

        // ------------------------------------------------------------ 界面
        void BuildUi()
        {
            var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3, BackColor = Theme.Paper, Margin = new Padding(0) };
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 86));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 84));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            Controls.Add(root);

            // 顶栏：这是什么 + 帮助、高级设置
            head = new HeaderPanel { Dock = DockStyle.Fill, Margin = new Padding(0) };
            try { head.Logo = Image.FromStream(Assembly.GetExecutingAssembly().GetManifestResourceStream("logo.png")); } catch { }
            head.Controls.Add(new Label { Text = Program.Title, ForeColor = Color.White, BackColor = Color.Transparent, AutoSize = true,
                                          Font = Theme.B(16f), Location = new Point(94, 10) });
            head.Controls.Add(new Label { Text = "把 ZBrush 里提取的手办水贴（比如眼贴）自动展开 UV，整齐放进 0–1 方框，并检查有没有拉伸变形。",
                                          ForeColor = Color.FromArgb(200, 222, 236), BackColor = Color.Transparent, AutoSize = true,
                                          Font = Theme.F(10f), Location = new Point(97, 50) });
            var bHelp = Theme.Btn("使用帮助", 2);
            bHelp.Click += (s, e) => ShowHelp();
            btnAdvanced = Theme.Btn("高级设置", 2);
            btnAdvanced.Click += (s, e) => ShowAdvanced();
            var headBtns = Theme.Row(false, btnAdvanced, bHelp);
            headBtns.Dock = DockStyle.Right;
            headBtns.Padding = new Padding(0, 22, 14, 0);
            head.Controls.Add(headBtns);
            tip.SetToolTip(bHelp, "常见问题：怎么用、怎么看结果、出问题怎么办。");
            tip.SetToolTip(btnAdvanced, "合格标准、自动剪开、UV 间距、RizomUV 位置等。一般不用改。");
            root.Controls.Add(head, 0, 0);

            // 状态条：一句话说清现在在干什么
            banner = new Panel { Dock = DockStyle.Fill, Margin = new Padding(14, 12, 14, 0), Padding = new Padding(16, 8, 12, 8), BackColor = Color.FromArgb(236, 239, 243) };
            var bt = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 3, RowCount = 2, BackColor = Color.Transparent, Margin = new Padding(0) };
            bt.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 30));
            bt.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            bt.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            bt.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            bt.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            lblDot = new Label { Text = "●", Font = new Font("Segoe UI", 15f), ForeColor = Theme.Grey, AutoSize = true, Margin = new Padding(0, 0, 0, 0) };
            lblHead = new Label { Text = "正在启动…", Font = Theme.B(12.5f), ForeColor = Theme.Ink, AutoSize = true, Margin = new Padding(0, 1, 0, 0) };
            lblDetail = new Label { Text = "正在准备，几秒钟就好。", Font = Theme.F(9.5f), ForeColor = Theme.Dim, Dock = DockStyle.Fill, Margin = new Padding(1, 2, 0, 0) };
            btnToggle = Theme.Btn("暂停自动处理", 0);
            btnToggle.Anchor = AnchorStyles.Right;
            btnToggle.MinimumSize = new Size(150, 38);
            btnToggle.Enabled = false;
            btnToggle.Click += (s, e) => Toggle();
            tip.SetToolTip(btnToggle, "暂停后，新导出的文件先不处理；点「继续自动处理」后再处理。");
            bt.Controls.Add(lblDot, 0, 0);
            bt.SetRowSpan(lblDot, 2);
            bt.Controls.Add(lblHead, 1, 0);
            bt.Controls.Add(lblDetail, 1, 1);
            bt.Controls.Add(btnToggle, 2, 0);
            bt.SetRowSpan(btnToggle, 2);
            banner.Controls.Add(bt);
            root.Controls.Add(banner, 0, 1);

            // 主体：左边三步用法，右边处理结果
            var body = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 1, Padding = new Padding(14, 12, 14, 14), BackColor = Theme.Paper };
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 470));
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            root.Controls.Add(body, 0, 2);
            body.Controls.Add(BuildSteps(), 0, 0);
            body.Controls.Add(BuildResults(), 1, 0);
        }

        Control BuildSteps()
        {
            var card = Theme.Card("怎么用（三步）");
            card.Margin = new Padding(0, 0, 12, 0);
            var st = new Stack();
            Theme.Body(card).Controls.Add(st);

            st.Add(StepTitle("① 在 ZBrush 里提取水贴"));
            st.Add(Theme.Text("用遮罩选出水贴的范围，点 Tool › SubTool › Extract，把厚度 Thick 设成 0，再点 Accept。", 9.5f, Theme.Ink));

            st.Add(StepTitle("② 导出成 OBJ，存到这个文件夹"));
            st.Add(Theme.Text("在子工具列表里选中提取出来的水贴，点 Tool › Export，保存到：", 9.5f, Theme.Ink));
            st.Add(FolderRow(out tIn, true));
            st.Add(Theme.Text("导出面板里如果有 Txr 按钮，先把它关掉（这样不会带上旧的 UV）。", 9f, Theme.Dim));

            st.Add(StepTitle("③ 等十几秒，到这里拿结果"));
            st.Add(Theme.Text("结果文件会放到这个文件夹，文件名末尾带 _RizomUV：", 9.5f, Theme.Ink));
            st.Add(FolderRow(out tOut, false));
            st.Add(Theme.Text("处理时 RizomUV 窗口会自动弹出来显示结果，不需要在里面操作。", 9f, Theme.Dim));

            // 固定在左栏底部，不放进滚动区
            lblRizom = new Label { Text = "RizomUV 2024.1：正在查找…", Dock = DockStyle.Bottom, Height = 26, ForeColor = Theme.Dim,
                                   Font = Theme.F(9f), TextAlign = ContentAlignment.BottomLeft };
            Theme.Body(card).Controls.Add(lblRizom);
            st.BringToFront();
            return card;
        }

        static Label StepTitle(string s)
        {
            var l = Theme.Text(s, 11f, Theme.Teal);
            l.Font = Theme.B(11f);
            l.Margin = new Padding(0, 12, 0, 4);
            return l;
        }

        Control FolderRow(out TextBox box, bool isInput)
        {
            var tb = new TextBox { ReadOnly = true, BackColor = Color.White };
            var bOpen = Theme.Btn("打开", 0);
            var bChange = Theme.Btn("换一个…", 0);
            bOpen.Margin = bChange.Margin = new Padding(0);
            bOpen.Click += (s, e) => OpenFolder(tb.Text, true);
            bChange.Click += (s, e) => ChangeFolder(isInput);
            var row = new LineRow(tb, bOpen, bChange);
            tip.SetToolTip(tb, isInput ? "ZBrush 导出的 OBJ 要存到这个文件夹，本软件会自动发现并处理。"
                                       : "处理好的文件放在这里。原来的 OBJ 不会被改动。");
            tip.SetToolTip(bOpen, "在资源管理器里打开这个文件夹。");
            tip.SetToolTip(bChange, "选另一个文件夹，选好后立即生效。");
            box = tb;
            return row;
        }

        Control BuildResults()
        {
            var card = Theme.Card("处理结果");
            var t = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3, Margin = new Padding(0) };
            t.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            t.RowStyles.Add(new RowStyle(SizeType.Absolute, 200));
            t.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            Theme.Body(card).Controls.Add(t);

            var listBox = new Panel { Dock = DockStyle.Fill, Margin = new Padding(0, 0, 0, 8) };
            lv = new ListView { Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, MultiSelect = false, HideSelection = false,
                                HeaderStyle = ColumnHeaderStyle.Nonclickable, BorderStyle = BorderStyle.FixedSingle, ShowItemToolTips = true,
                                Font = Theme.F(9.5f) };
            lv.Columns.Add("时间", 70);
            lv.Columns.Add("文件", 230);
            lv.Columns.Add("结果", 90);
            lv.Columns.Add("变形", 70);
            lv.Columns.Add("用时", 70);
            lv.SelectedIndexChanged += (s, e) => ShowDetail();
            lv.DoubleClick += (s, e) => OpenSelectedResult();
            lv.Resize += (s, e) => FitColumns();
            // 空的时候：告诉新手怎么开始，并直接给一个能马上看到效果的按钮
            var ep = new TableLayoutPanel { Dock = DockStyle.Fill, BackColor = Color.White, ColumnCount = 1, RowCount = 4 };
            ep.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            ep.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
            ep.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            ep.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            ep.RowStyles.Add(new RowStyle(SizeType.Percent, 50));
            emptyText = new Label { AutoSize = true, Anchor = AnchorStyles.None, TextAlign = ContentAlignment.MiddleCenter, ForeColor = Theme.Dim,
                                    Font = Theme.F(10.5f), Text = EmptyHint };
            btnSample = Theme.Btn("用示例眼贴试一下", 1);
            btnSample.Anchor = AnchorStyles.None;
            btnSample.MinimumSize = new Size(230, 44);
            btnSample.Margin = new Padding(0, 16, 0, 0);
            btnSample.Font = Theme.B(10.5f);
            btnSample.Enabled = false;
            btnSample.Click += (s, e) => TrySample();
            tip.SetToolTip(btnSample, "把一个示例眼贴放进第 ② 步的文件夹，等同于你在 ZBrush 里导出了一个文件。");
            ep.Controls.Add(emptyText, 0, 1);
            ep.Controls.Add(btnSample, 0, 2);
            emptyPanel = ep;
            listBox.Controls.Add(ep);
            listBox.Controls.Add(lv);
            ep.BringToFront();
            t.Controls.Add(listBox, 0, 0);

            tDetail = new TextBox { Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, BorderStyle = BorderStyle.None,
                                    BackColor = Theme.Soft, ForeColor = Theme.Ink, Font = Theme.F(9.5f), Margin = new Padding(0),
                                    Text = "选中上面的一条记录，这里会用大白话说明结果，以及下一步该怎么做。" };
            var detailBox = new Panel { Dock = DockStyle.Fill, BackColor = Theme.Soft, Padding = new Padding(12, 10, 8, 8), Margin = new Padding(0) };
            detailBox.Controls.Add(tDetail);
            t.Controls.Add(detailBox, 0, 1);

            btnOpenResult = Theme.Btn("打开结果所在文件夹", 0);
            btnOpenResult.Enabled = false;
            btnOpenResult.Click += (s, e) => OpenSelectedResult();
            var bLog = Theme.Btn("查看详细日志", 0);
            bLog.Click += (s, e) => ShowLog();
            tip.SetToolTip(btnOpenResult, "在资源管理器里打开结果文件所在的文件夹，并选中它。");
            tip.SetToolTip(bLog, "给排查问题看的技术记录，平时不用看。");
            btnSample2 = Theme.Btn("再用示例试一次", 0);
            btnSample2.Enabled = false;
            btnSample2.Click += (s, e) => TrySample();
            tip.SetToolTip(btnSample2, "再放一个示例眼贴进去，看看完整的处理过程。");
            var btns = Theme.Row(false, btnOpenResult, bLog, btnSample2);
            btns.Margin = new Padding(0, 8, 0, 0);
            t.Controls.Add(btns, 0, 2);
            return card;
        }

        void FitColumns()
        {
            if (lv == null || lv.Columns.Count < 5) return;
            float k;
            using (var g = CreateGraphics()) k = g.DpiX / 96f;
            lv.Columns[0].Width = (int)(84 * k);
            lv.Columns[2].Width = (int)(96 * k);
            lv.Columns[3].Width = (int)(76 * k);
            lv.Columns[4].Width = (int)(76 * k);
            int rest = lv.ClientSize.Width - lv.Columns[0].Width - lv.Columns[2].Width - lv.Columns[3].Width - lv.Columns[4].Width - 4;
            lv.Columns[1].Width = Math.Max((int)(120 * k), rest);
        }

        // ------------------------------------------------------------ 状态条
        void SetBanner(string head, string detail, int tone)   // tone: 0 等待/正常 1 处理中 2 暂停/启动中 3 出错
        {
            Color bg, dot;
            switch (tone)
            {
                case 0: bg = Color.FromArgb(230, 246, 237); dot = Theme.Ok; break;
                case 1: bg = Color.FromArgb(255, 243, 222); dot = Theme.Busy; break;
                case 3: bg = Color.FromArgb(252, 234, 232); dot = Theme.Bad; break;
                default: bg = Color.FromArgb(236, 239, 243); dot = Theme.Grey; break;
            }
            if (banner.BackColor != bg) banner.BackColor = bg;
            lblDot.ForeColor = dot;
            if (lblHead.Text != head) lblHead.Text = head;
            if (lblDetail.Text != detail) lblDetail.Text = detail;
        }

        // ------------------------------------------------------------ 后台
        void StartBackend()
        {
            api = new BridgeApi(port);
            if (!File.Exists(Path.Combine(bridgeDir, "bridge.py")))
            {
                Fail("缺少 bridge 文件夹", "请先把整个压缩包解压，保持所有文件在同一个文件夹里，再打开本软件。");
                return;
            }
            var owner = api.PortOwner();
            if (owner == "bridge")
            {
                lblRizom.Text = "RizomUV：由已经在运行的后台管理";
                StartPolling();
                return;
            }
            if (owner == "other")
            {
                Fail("端口 " + port + " 被别的程序占用了", "请关掉占用它的程序后重新打开本软件；或者把 bridge\\config.json 里的 ui_port 改成别的数字。");
                return;
            }

            string rz = RizomLocator.Find(savedFile);
            while (rz == null)
            {
                SetBanner("没有找到 RizomUV 2024.1", "本软件要用 RizomUV 2024.1 来展 UV。", 3);
                var r = MessageBox.Show(this,
                    "没有找到 RizomUV 2024.1。\n\n本软件要用 RizomUV 2024.1 来展 UV（2022、2023 等旧版本不行）。\n\n" +
                    "如果已经装了，点「确定」，然后选它的安装文件夹（里面有 rizomuv.exe 的那个）。只要选一次，以后会记住。\n" +
                    "如果还没装，点「取消」，装好后再打开本软件。",
                    Program.Title, MessageBoxButtons.OKCancel, MessageBoxIcon.Information);
                if (r != DialogResult.OK) { Close(); return; }
                using (var d = new FolderBrowserDialog { Description = "选择 RizomUV 2024.1 的安装文件夹（里面有 rizomuv.exe）" })
                {
                    if (d.ShowDialog(this) != DialogResult.OK) continue;
                    if (RizomLocator.IsComplete(d.SelectedPath)) { rz = d.SelectedPath; RizomLocator.Remember(savedFile, rz); }
                    else MessageBox.Show(this, "这个文件夹不是完整的 RizomUV 2024.1。\n（需要同时有 rizomuv.exe、python.exe、python310.dll 和 RizomUVLink 文件夹）",
                                         Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            rizomDir = rz;
            lblRizom.Text = "RizomUV 2024.1：已找到 ✓";
            tip.SetToolTip(lblRizom, rz);
            if (LaunchBackend()) StartPolling();
        }

        // 启动 bridge.py 并等它的接口就绪；失败时已经提示过
        bool LaunchBackend()
        {
            SetBanner("正在启动…", "正在准备，几秒钟就好。", 2);
            try
            {
                var psi = new ProcessStartInfo(Path.Combine(rizomDir, "python.exe"), "\"" + Path.Combine(bridgeDir, "bridge.py") + "\" --no-browser")
                {
                    WorkingDirectory = bridgeDir, UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
                };
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                backend = Process.Start(psi);
                KillOnClose.Add(backend);
                var err = new StringBuilder();
                backend.OutputDataReceived += (s, e) => { };
                backend.ErrorDataReceived += (s, e) => { if (e.Data != null) lock (err) err.AppendLine(e.Data); };
                backend.BeginOutputReadLine();
                backend.BeginErrorReadLine();
                var t0 = DateTime.Now;
                while ((DateTime.Now - t0).TotalSeconds < 25)
                {
                    if (backend.HasExited)
                    {
                        string tail; lock (err) tail = err.ToString();
                        Fail("后台程序没能启动", LastLines(tail, 6));
                        return false;
                    }
                    if (api.PortOwner() == "bridge") return true;
                    Application.DoEvents();
                    Thread.Sleep(200);
                }
                Fail("后台程序启动太慢", "请关闭本软件后重新打开。");
                return false;
            }
            catch (Exception e)
            {
                Fail("后台程序没能启动", e.Message);
                return false;
            }
        }

        // 后台意外退出（例如 RizomUV 接口崩溃）：清掉它开的 RizomUV，自动重启，最多 3 次
        void RestartBackend()
        {
            if (closing || backend == null || !backend.HasExited) return;
            restarts++;
            int old = backend.Id;
            try
            {
                using (var q = new ManagementObjectSearcher("SELECT ProcessId FROM Win32_Process WHERE Name='rizomuv.exe' AND ParentProcessId=" + old))
                    foreach (ManagementObject o in q.Get())
                        try { Process.GetProcessById(Convert.ToInt32(o["ProcessId"])).Kill(); } catch { }
            }
            catch { }
            try
            {
                Directory.CreateDirectory(Path.Combine(bridgeDir, "logs"));
                File.AppendAllText(Path.Combine(bridgeDir, "logs", "app_error.txt"),
                    DateTime.Now.ToString("s") + "  后台意外退出（退出码 " + backend.ExitCode + "），自动重启第 " + restarts + " 次\r\n", Encoding.UTF8);
            }
            catch { }
            LaunchBackend();
        }

        static string LastLines(string s, int n)
        {
            var l = s.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
            return string.Join("\n", l.Skip(Math.Max(0, l.Length - n)));
        }

        void Fail(string head, string detail)
        {
            SetBanner(head, detail, 3);
            btnToggle.Enabled = btnSample.Enabled = btnSample2.Enabled = false;
            MessageBox.Show(this, head + "。\n\n" + detail, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

        void StartPolling()
        {
            if (poller == null) poller = new System.Threading.Timer(_ => Poll(), null, 0, 1000);
        }

        void Poll()
        {
            if (closing || Interlocked.Exchange(ref polling, 1) == 1) return;
            try
            {
                Dictionary<string, object> d = null;
                try { d = api.Status(); } catch { }
                UI(() =>
                {
                    if (d != null) { Render(d); return; }
                    connected = false;
                    btnToggle.Enabled = btnSample.Enabled = btnSample2.Enabled = false;
                    bool dead = backend != null && backend.HasExited;
                    if (dead && restarts < 3) { SetBanner("后台程序意外退出了", "正在自动重新启动，请稍等…", 3); RestartBackend(); return; }
                    if (dead) SetBanner("后台程序反复退出", "请关闭本软件后重新打开。如果还这样，点「查看详细日志」把内容发给技术人员。", 3);
                    else SetBanner("连接不上后台程序", "正在重试，请稍等…", 3);
                });
            }
            finally { Interlocked.Exchange(ref polling, 0); }
        }

        // 定时器在后台线程：窗口正在关闭或已关闭时直接丢弃
        void UI(Action a)
        {
            if (closing || IsDisposed || !IsHandleCreated) return;
            try { BeginInvoke(a); } catch (InvalidOperationException) { }  // 含 ObjectDisposedException
        }

        // ------------------------------------------------------------ 刷新
        internal void Render(Dictionary<string, object> d)
        {
            connected = true;
            running = Plain.Get(d, "running") is bool && (bool)Plain.Get(d, "running");
            var cur = Plain.Get(d, "current") as Dictionary<string, object>;
            string session = Plain.Get(d, "session") as string;
            string status = Plain.Str(Plain.Get(d, "status"));
            int queue = (int)Plain.Num(Plain.Get(d, "queue"));
            var jobs = Plain.Get(d, "jobs") as ArrayList ?? new ArrayList();
            cfg = Plain.Get(d, "cfg") as Dictionary<string, object> ?? cfg;

            if (cfg != null)
            {
                string i = Plain.Str(Plain.Get(cfg, "input_dir")), o = Plain.Str(Plain.Get(cfg, "output_dir"));
                if (tIn.Text != i) tIn.Text = i;
                if (tOut.Text != o) tOut.Text = o;
            }

            if (cur != null)
                SetBanner("正在处理：" + Plain.Get(cur, "name"),
                          (session == null ? "第一次要先打开 RizomUV，大约需要半分钟，请稍等。" : "一般 10 到 40 秒。RizomUV 窗口会显示处理过程，不需要操作它。")
                          + (queue > 0 ? "　后面还有 " + queue + " 个文件在排队。" : ""), 1);
            else if (status.StartsWith("输入目录不存在"))
                SetBanner("找不到导出文件夹", "「" + tIn.Text + "」不存在了。请在第 ② 步点「换一个…」选一个文件夹。", 3);
            else if (running)
                SetBanner("正在等你导出文件",
                          "在 ZBrush 里把水贴导出成 OBJ，存到第 ② 步的文件夹，几秒后就会自动开始处理。"
                          + (jobs.Count == 0 ? "第一次用？可以先点右边的「用示例眼贴试一下」。" : ""), 0);
            else
                SetBanner("已暂停自动处理", "暂停期间导出的文件先不处理，点右边「继续自动处理」后会接着处理。", 2);

            btnToggle.Enabled = true;
            btnToggle.Text = running ? "暂停自动处理" : "继续自动处理";
            Theme.SetPrimary(btnToggle, !running);
            btnSample.Enabled = btnSample2.Enabled = true;
            // 第一个文件还在处理时：别让人以为没反应而再点一次
            if (jobs.Count == 0)
            {
                string t = cur != null ? "正在处理第一个文件，结果马上就会出现在这里。\n\n第一次要先打开 RizomUV，大约需要半分钟。" : EmptyHint;
                if (emptyText.Text != t) emptyText.Text = t;
                btnSample.Visible = cur == null;
            }

            var key = string.Join("|", jobs.Cast<object>().Select(j => Plain.Str(Plain.Get((Dictionary<string, object>)j, "id")) + ":" + Plain.Str(Plain.Get((Dictionary<string, object>)j, "ok"))));
            if (key != jobsKey)
            {
                jobsKey = key;
                string keep = lv.SelectedItems.Count > 0 ? Plain.Str(Plain.Get((Dictionary<string, object>)lv.SelectedItems[0].Tag, "id")) : null;
                bool newest = lv.Items.Count > 0 && lv.SelectedItems.Count > 0 && lv.SelectedItems[0].Index == 0;
                lv.BeginUpdate();
                lv.Items.Clear();
                foreach (Dictionary<string, object> j in jobs)
                {
                    int k = Plain.Kind(j);
                    var m = Plain.Get(j, "metrics") as Dictionary<string, object>;
                    var it = new ListViewItem(new[] {
                        Plain.Time(Plain.Get(j, "time")),
                        Plain.Str(Plain.Get(j, "name")),
                        Plain.KindText(k),
                        m == null ? "—" : Plain.PctText(Plain.Pct(Plain.Get(m, "p95"))),
                        Plain.Num(Plain.Get(j, "seconds")).ToString("0", CultureInfo.InvariantCulture) + " 秒" });
                    it.UseItemStyleForSubItems = false;
                    it.SubItems[2].ForeColor = k == 0 ? Theme.Ok : Theme.Bad;
                    it.ToolTipText = Plain.ShortReason(j) + "（选中这一行，下面有详细说明）";
                    it.Tag = j;
                    lv.Items.Add(it);
                }
                lv.EndUpdate();
                emptyPanel.Visible = lv.Items.Count == 0;
                // 选中：原来选的那条；原来选的是最新一条或没选，就选新的最新一条，让用户马上看到结果说明
                ListViewItem sel = null;
                if (keep != null && !newest)
                    foreach (ListViewItem it in lv.Items)
                        if (Plain.Str(Plain.Get((Dictionary<string, object>)it.Tag, "id")) == keep) sel = it;
                if (sel == null && lv.Items.Count > 0) sel = lv.Items[0];
                if (sel != null) { sel.Selected = true; sel.EnsureVisible(); }
                ShowDetail();
            }
        }

        internal void SelectJob(int index)
        {
            if (index < 0 || index >= lv.Items.Count) return;
            lv.SelectedItems.Clear();
            lv.Items[index].Selected = true;
            ShowDetail();
        }

        void ShowDetail()
        {
            if (lv.SelectedItems.Count == 0)
            {
                tDetail.Text = "选中上面的一条记录，这里会用大白话说明结果，以及下一步该怎么做。";
                btnOpenResult.Enabled = false;
                return;
            }
            var job = (Dictionary<string, object>)lv.SelectedItems[0].Tag;
            tDetail.Text = Plain.Detail(job, cfg);
            string p = Plain.Get(job, "out") as string;
            btnOpenResult.Enabled = !string.IsNullOrEmpty(p);
        }

        // ------------------------------------------------------------ 操作
        void Toggle()
        {
            if (!connected) return;
            Post(running ? "api/stop" : "api/start", null);
        }

        bool Post(string path, object body)
        {
            try { api.Post(path, body); ThreadPool.QueueUserWorkItem(_ => Poll()); return true; }
            catch (Exception e)
            {
                MessageBox.Show(this, "和后台程序通信失败：" + e.Message, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
        }

        void ChangeFolder(bool isInput)
        {
            using (var d = new FolderBrowserDialog
            {
                Description = isInput ? "选择 ZBrush 导出 OBJ 的文件夹（本软件会自动处理放进这里的 OBJ）" : "选择存放结果的文件夹",
                SelectedPath = isInput ? tIn.Text : tOut.Text,
                ShowNewFolderButton = true,
            })
            {
                if (d.ShowDialog(this) != DialogResult.OK) return;
                var upd = new Dictionary<string, object>();
                upd[isInput ? "input_dir" : "output_dir"] = d.SelectedPath;
                if (Post("api/config", upd)) (isInput ? tIn : tOut).Text = d.SelectedPath;
            }
        }

        void TrySample()
        {
            string src = Path.Combine(bridgeDir, "sample", "示例眼贴.obj");
            if (!File.Exists(src))
            {
                MessageBox.Show(this, "示例文件不见了：\n" + src, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            try
            {
                Directory.CreateDirectory(tIn.Text);
                string dst = Path.Combine(tIn.Text, "示例眼贴_" + DateTime.Now.ToString("HHmmss") + ".obj");
                File.Copy(src, dst, false);
                if (!running) Post("api/start", null);
                SetBanner("示例眼贴已放进导出文件夹", "几秒后会自动开始处理，结果会出现在右边「处理结果」里。", 1);
            }
            catch (Exception e)
            {
                MessageBox.Show(this, "没能放入示例文件：" + e.Message, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        void OpenSelectedResult()
        {
            if (lv.SelectedItems.Count == 0) return;
            var p = Plain.Get((Dictionary<string, object>)lv.SelectedItems[0].Tag, "out") as string;
            if (!string.IsNullOrEmpty(p) && File.Exists(p)) Process.Start("explorer.exe", "/select,\"" + p + "\"");
            else if (!string.IsNullOrEmpty(p)) MessageBox.Show(this, "结果文件已经不在了，可能被移走或删除：\n" + p, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
            else OpenFolder(tOut.Text, false);
        }

        void OpenFolder(string dir, bool create)
        {
            try
            {
                if (create && !string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                if (Directory.Exists(dir)) Process.Start("explorer.exe", "\"" + dir + "\"");
                else MessageBox.Show(this, "文件夹不存在：" + dir, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
            catch (Exception e) { MessageBox.Show(this, "打不开文件夹：" + e.Message, Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Information); }
        }

        void ShowAdvanced()
        {
            if (!connected || cfg == null)
            {
                MessageBox.Show(this, "后台程序还没准备好，请稍等几秒再打开。", Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            using (var f = new AdvancedForm(cfg))
            {
                if (f.ShowDialog(this) == DialogResult.OK && Post("api/config", f.Result))
                    MessageBox.Show(this, "高级设置已保存，下一个文件开始生效。", Program.Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        }

        void ShowLog()
        {
            if (logForm == null || logForm.IsDisposed) logForm = new LogForm(Path.Combine(bridgeDir, "logs"));
            logForm.Show(this);
            logForm.Activate();
        }

        void ShowHelp()
        {
            if (helpForm == null || helpForm.IsDisposed) helpForm = new HelpForm(pkgDir);
            helpForm.Show(this);
            helpForm.Activate();
        }

        // ------------------------------------------------------------ 关闭
        void OnClosingWindow(object sender, FormClosingEventArgs e)
        {
            if (backend != null && !backend.HasExited && lblHead.Text.StartsWith("正在处理"))
            {
                var r = MessageBox.Show(this, "正在处理文件。现在关闭会中断这个文件，确定关闭吗？", Program.Title,
                                        MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
                if (r != DialogResult.Yes) { e.Cancel = true; return; }
            }
            closing = true;
            if (poller != null) poller.Dispose();
            if (backend == null || backend.HasExited) return;
            Cursor = Cursors.WaitCursor;
            try { api.Post("api/quit"); } catch { }
            if (!backend.WaitForExit(10000)) KillTree(backend.Id);
        }

        static void KillTree(int pid)
        {
            try
            {
                using (var q = new ManagementObjectSearcher("SELECT ProcessId FROM Win32_Process WHERE ParentProcessId=" + pid))
                    foreach (ManagementObject o in q.Get()) KillTree(Convert.ToInt32(o["ProcessId"]));
            }
            catch { }
            try { Process.GetProcessById(pid).Kill(); } catch { }
        }
    }

    // ---------------------------------------------------------------- 高级设置
    class AdvancedForm : Form
    {
        public Dictionary<string, object> Result;
        NumericUpDown nP95, nP99, nOver2, nIter, nPad, nMar;
        CheckBox cCut;
        TextBox tExe;
        Label lPad, lMar;

        public AdvancedForm(Dictionary<string, object> cfg)
        {
            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            Text = "高级设置（一般不用改）";
            try { Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico")); } catch { }
            Font = Theme.F(9.5f);
            BackColor = Color.White;
            FormBorderStyle = FormBorderStyle.Sizable;
            MinimizeBox = MaximizeBox = false;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;
            Size = new Size(700, 860);
            MinimumSize = new Size(600, 520);

            var st = new Stack { Padding = new Padding(22, 14, 22, 10), BackColor = Color.White };
            st.Add(Theme.Text("这些设置决定「怎样算合格」和「怎么展开、怎么排」。默认值已经适合水贴，不确定的话保持不变即可。", 9.5f, Theme.Dim));

            Section(st, "合格标准");
            st.Add(Theme.Text("变形 = UV 上的形状比模型上被拉长了多少，0% 表示完全没变形。没达到标准的结果会标成「不合格」，文件仍会保留。", 9f, Theme.Dim));
            nP95 = Number(st, "大部分区域（95%）的变形不超过", "％", 0, 500, 0, 1, Plain.Pct(Plain.Get(cfg, "gate_p95")));
            nP99 = Number(st, "几乎所有区域（99%）的变形不超过", "％", 0, 500, 0, 1, Plain.Pct(Plain.Get(cfg, "gate_p99")));
            nOver2 = Number(st, "被拉长一倍以上的面积不超过", "％", 0, 100, 2, 0.1, Plain.Num(Plain.Get(cfg, "gate_over2_pct")));

            Section(st, "展开方式");
            cCut = new CheckBox { Text = "变形太大时自动剪开再展开（推荐）", AutoSize = true, Checked = Plain.Get(cfg, "auto_cut") is bool && (bool)Plain.Get(cfg, "auto_cut"), Margin = new Padding(0, 4, 0, 0) };
            st.Add(cCut);
            st.Add(Theme.Text("水贴很弯时不剪开就铺不平。勾选后会自动在合适的地方剪开，水贴可能分成好几块，但变形会小很多。", 9f, Theme.Dim));
            nIter = Number(st, "展平精细度", "次", 1, 500, 0, 5, Plain.Num(Plain.Get(cfg, "optimize_iters")));
            st.Add(Theme.Text("数值越大越平整，但越慢。一般 10 到 50，默认 20。", 9f, Theme.Dim));

            Section(st, "排版（UV 块怎么放进方框）");
            nPad = Number(st, "UV 块之间的空隙", "　", 0, 0.1m, 3, 0.001, Plain.Num(Plain.Get(cfg, "padding")));
            lPad = Theme.Text("", 9f, Theme.Dim);
            st.Add(lPad);
            nMar = Number(st, "离方框边缘的距离", "　", 0, 0.1m, 3, 0.001, Plain.Num(Plain.Get(cfg, "margin")));
            lMar = Theme.Text("", 9f, Theme.Dim);
            st.Add(lMar);
            nPad.ValueChanged += (s, e) => PxHints();
            nMar.ValueChanged += (s, e) => PxHints();
            PxHints();

            Section(st, "RizomUV 程序");
            tExe = new TextBox { Text = Plain.Str(Plain.Get(cfg, "rizomuv_exe")) };
            var bBrowse = Theme.Btn("浏览…", 0);
            bBrowse.Margin = new Padding(0);
            bBrowse.Click += (s, e) =>
            {
                using (var d = new OpenFileDialog { Title = "选择 RizomUV 2024.1 的 rizomuv.exe", Filter = "rizomuv.exe|rizomuv.exe" })
                    if (d.ShowDialog(this) == DialogResult.OK) tExe.Text = d.FileName;
            };
            st.Add(new LineRow(tExe, bBrowse));
            st.Add(Theme.Text("一般会自动找到 RizomUV 2024.1，不用改。只有换了安装位置才需要改。", 9f, Theme.Dim));

            var bar = new TableLayoutPanel { Dock = DockStyle.Bottom, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = 4, RowCount = 1,
                                             Padding = new Padding(16, 10, 16, 10), BackColor = Theme.Soft };
            bar.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            bar.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            bar.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            bar.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            var bSave = Theme.Btn("保存", 1);
            var bCancel = Theme.Btn("取消", 0);
            var bReset = Theme.Btn("恢复默认", 0);
            bSave.Click += (s, e) => Save();
            bCancel.Click += (s, e) => { DialogResult = DialogResult.Cancel; Close(); };
            bReset.Click += (s, e) => ResetDefaults();
            bar.Controls.Add(bReset, 0, 0);
            bar.Controls.Add(bCancel, 2, 0);
            bar.Controls.Add(bSave, 3, 0);
            Controls.Add(st);
            Controls.Add(bar);
            AcceptButton = bSave;
            CancelButton = bCancel;
            ResumeLayout(false);
            PerformLayout();
        }

        static void Section(Stack st, string title)
        {
            var l = Theme.Text(title, 11f, Theme.Teal);
            l.Font = Theme.B(11f);
            l.Margin = new Padding(0, 16, 0, 2);
            st.Add(l);
        }

        static NumericUpDown Number(Stack st, string label, string unit, decimal min, decimal max, int decimals, double step, double value)
        {
            var n = new NumericUpDown { Minimum = min, Maximum = max, DecimalPlaces = decimals, Increment = (decimal)step,
                                        Width = 110, TextAlign = HorizontalAlignment.Right };
            decimal v = (decimal)Math.Round(value, decimals);
            n.Value = Math.Max(min, Math.Min(max, v));
            var u = new Label { Text = unit, AutoSize = true, ForeColor = Theme.Dim };
            var l = new Label { Text = label, AutoSize = true, ForeColor = Theme.Ink };
            st.Add(new LineRow(l, n, u));
            return n;
        }

        void PxHints()
        {
            lPad.Text = "约等于 2K 贴图上 " + Math.Round((double)nPad.Value * 2048) + " 个像素。用来防止贴图在两块之间串色，默认 0.004。";
            lMar.Text = "约等于 2K 贴图上 " + Math.Round((double)nMar.Value * 2048) + " 个像素，默认 0.004。";
        }

        void ResetDefaults()
        {
            nP95.Value = 20; nP99.Value = 50; nOver2.Value = 0.5m;
            cCut.Checked = true; nIter.Value = 20; nPad.Value = 0.004m; nMar.Value = 0.004m;
        }

        void Save()
        {
            if (!File.Exists(tExe.Text.Trim()))
            {
                MessageBox.Show(this, "RizomUV 程序的位置不对，请点「浏览…」重新选择 rizomuv.exe。", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            Result = new Dictionary<string, object>();
            Result["gate_p95"] = 1 + (double)nP95.Value / 100.0;
            Result["gate_p99"] = 1 + (double)nP99.Value / 100.0;
            Result["gate_over2_pct"] = (double)nOver2.Value;
            Result["auto_cut"] = cCut.Checked;
            Result["optimize_iters"] = (int)nIter.Value;
            Result["padding"] = (double)nPad.Value;
            Result["margin"] = (double)nMar.Value;
            Result["rizomuv_exe"] = tExe.Text.Trim();
            DialogResult = DialogResult.OK;
            Close();
        }
    }

    // ---------------------------------------------------------------- 详细日志
    class LogForm : Form
    {
        readonly string dir;
        readonly TextBox box;
        readonly System.Windows.Forms.Timer timer;
        long lastLen = -1;

        public LogForm(string logDir)
        {
            dir = logDir;
            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            Text = "详细日志（排查问题时看）";
            Font = Theme.F(9.5f);
            Size = new Size(960, 620);
            StartPosition = FormStartPosition.CenterParent;
            try { Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico")); } catch { }
            var note = new Label { Dock = DockStyle.Top, Height = 40, Padding = new Padding(12, 10, 12, 0), ForeColor = Theme.Dim,
                                   Text = "这里是给排查问题看的技术记录，平时不用看。出问题时可以点「复制全部」，发给技术人员。" };
            box = new TextBox { Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Both, WordWrap = false,
                                BackColor = Color.FromArgb(24, 28, 36), ForeColor = Color.FromArgb(214, 222, 235), Font = new Font("Consolas", 9.5f), BorderStyle = BorderStyle.None };
            var bClose = Theme.Btn("关闭", 0);
            var bCopy = Theme.Btn("复制全部", 0);
            var bOpen = Theme.Btn("打开日志文件夹", 0);
            bClose.Click += (s, e) => Close();
            bCopy.Click += (s, e) => { if (box.TextLength > 0) Clipboard.SetText(box.Text); };
            bOpen.Click += (s, e) => { if (Directory.Exists(dir)) Process.Start("explorer.exe", "\"" + dir + "\""); };
            var bar = Theme.Row(true, bOpen, bCopy, bClose);
            bar.Dock = DockStyle.Bottom;
            bar.Padding = new Padding(12, 8, 12, 8);
            Controls.Add(box);
            Controls.Add(note);
            Controls.Add(bar);
            ResumeLayout(false);
            timer = new System.Windows.Forms.Timer { Interval = 1500 };
            timer.Tick += (s, e) => Reload();
            Shown += (s, e) => { Reload(); timer.Start(); };
            FormClosed += (s, e) => timer.Dispose();
        }

        void Reload()
        {
            try
            {
                string p = Path.Combine(dir, "bridge-" + DateTime.Now.ToString("yyyyMMdd") + ".log");
                if (!File.Exists(p))
                {
                    var last = Directory.Exists(dir) ? new DirectoryInfo(dir).GetFiles("bridge-*.log").OrderByDescending(f => f.LastWriteTime).FirstOrDefault() : null;
                    if (last == null) { box.Text = "（还没有日志）"; return; }
                    p = last.FullName;
                }
                long len = new FileInfo(p).Length;
                if (len == lastLen) return;
                lastLen = len;
                string text;
                using (var fs = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (var r = new StreamReader(fs, Encoding.UTF8)) text = r.ReadToEnd();
                var lines = text.Split(new[] { "\r\n", "\n" }, StringSplitOptions.None);
                box.Text = string.Join("\r\n", lines.Skip(Math.Max(0, lines.Length - 600)));
                box.SelectionStart = box.TextLength;
                box.ScrollToCaret();
            }
            catch { }
        }
    }

    // ---------------------------------------------------------------- 使用帮助
    class HelpForm : Form
    {
        static readonly string[][] Faq =
        {
            new[] { "这个软件是做什么的？",
                    "给 ZBrush 里提取出来的水贴自动展 UV。你只要把水贴导出成 OBJ，它会自动交给 RizomUV 展开、整齐放进 0–1 方框（也就是 UDIM 1001），再检查有没有拉伸变形，最后把带 UV 的 OBJ 放到结果文件夹。" },
            new[] { "第一次怎么用？",
                    "照主界面左边的三步做：① 在 ZBrush 里遮罩出水贴，用 Tool › SubTool › Extract 提取（Thick 设成 0）；② 选中提取出的子工具，Tool › Export 导出 OBJ 到指定文件夹；③ 等十几秒，到结果文件夹拿文件。\n也可以先点「用示例眼贴试一下」，看看完整效果。" },
            new[] { "怎么知道成功了？",
                    "右边「处理结果」里会多一行「✓ 合格」，结果文件夹里会多一个文件名带 _RizomUV 的 OBJ。选中那一行，下面会用大白话说明结果。" },
            new[] { "RizomUV 窗口弹出来了，要做什么吗？",
                    "不用。它是本软件自动打开的，用来展开 UV，并显示最新的结果。处理过程中请不要关它；万一关了，下一个文件会自动重新打开。" },
            new[] { "「变形」是什么意思？",
                    "UV 上的形状比模型上被拉长了多少。0% 表示一点没变形。默认要求大部分区域（95%）不超过 20%，水贴一般在 5% 以内。" },
            new[] { "水贴被分成了好几块，正常吗？",
                    "正常。水贴很弯时不剪开就铺不平，软件会自动剪开再展开，这样变形更小。不想剪开的话，在「高级设置」里取消「变形太大时自动剪开再展开」。" },
            new[] { "显示「不合格」或「没成功」怎么办？",
                    "选中那一行，下面会写原因和建议。改好后在 ZBrush 里重新导出（覆盖原来的文件）就会自动再处理。文件没改动的话，不会重复处理。\n「不合格」是做出来了但没达到标准，结果文件仍保留；「没成功」是没做出来。" },
            new[] { "暂停自动处理是什么意思？",
                    "暂停后，新导出的文件先不处理；点「继续自动处理」后再处理。" },
            new[] { "文件名、文件夹名能用中文吗？",
                    "可以。" },
            new[] { "关掉这个窗口会怎样？",
                    "自动处理停止，它打开的 RizomUV 也会一起关掉。下次打开会沿用之前的文件夹和设置。" },
            new[] { "找不到 RizomUV，或者想改合格标准？",
                    "点右上角「高级设置」。每一项都有说明，不确定就保持默认。" },
        };

        public HelpForm(string pkgDir)
        {
            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            Text = "使用帮助";
            Font = Theme.F(9.5f);
            BackColor = Color.White;
            Size = new Size(760, 720);
            StartPosition = FormStartPosition.CenterParent;
            try { Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico")); } catch { }
            var st = new Stack { Padding = new Padding(24, 12, 24, 12), BackColor = Color.White };
            foreach (var qa in Faq)
            {
                var q = Theme.Text(qa[0], 11f, Theme.Teal);
                q.Font = Theme.B(11f);
                q.Margin = new Padding(0, 14, 0, 4);
                st.Add(q);
                st.Add(Theme.Text(qa[1], 10f, Theme.Ink));
            }
            var bClose = Theme.Btn("关闭", 1);
            bClose.Click += (s, e) => Close();
            var items = new List<Control>();
            string manual = Path.Combine(pkgDir, "使用说明.html");
            if (File.Exists(manual))
            {
                var bManual = Theme.Btn("打开完整说明书", 0);
                bManual.Click += (s, e) => { try { Process.Start(manual); } catch { } };
                items.Add(bManual);
            }
            items.Add(bClose);
            var bar = Theme.Row(true, items.ToArray());
            bar.Dock = DockStyle.Bottom;
            bar.Padding = new Padding(12, 8, 12, 8);
            bar.BackColor = Theme.Soft;
            Controls.Add(st);
            Controls.Add(bar);
            CancelButton = bClose;
            ResumeLayout(false);
        }
    }
}
