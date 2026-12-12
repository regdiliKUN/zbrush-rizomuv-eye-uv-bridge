# -*- coding: utf-8 -*-
"""bridge.py - ZBrush 导出 OBJ -> RizomUV 自动展开（手办水贴自动展UV 的后台，后台常驻）

形态说明：本机 RizomUV 随附的 Python 3.10 未打包 tkinter（缺 Tcl/Tk），
因此控制面板用标准库 http.server 起本地网页，不引入任何第三方依赖，
也不需要额外安装 Python。启动后自动打开浏览器。

职责边界：
  * 只监听用户指定的 ZBrush 导出目录，不监听输出目录
  * 不做遮罩、不改 ZBrush、不加插件按钮
  * 不伪造成功：任何一步失败都保留原始输入并写明原因
"""
import json
import os
import re
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import rzpipeline as RZ
import bridge_core as BC
import uvmetrics as UM

CONFIG_PATH = os.path.join(BASE, "config.json")
STATE_PATH = os.path.join(BASE, "state.json")
LOG_DIR = os.path.join(BASE, "logs")
WORK_DIR = os.path.join(BASE, "work")
OUT_DEFAULT = os.path.join(BASE, "out")


def _ascii_dir(path):
    """RizomUV 读写不了含中文等非 ASCII 字符的路径（实测 Load/Save 立即失败）。
    给它用的暂存目录必须是纯 ASCII：本目录不是的话，依次试 8.3 短路径和公共文档目录。"""
    def ok(p):
        try:
            p.encode("ascii")
            return True
        except UnicodeEncodeError:
            return False
    if ok(path):
        return path
    try:
        import ctypes
        os.makedirs(path, exist_ok=True)
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024) and ok(buf.value):
            return buf.value
    except Exception:
        pass
    for p in (os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "RizomUVBridge", "work"),
              r"C:\RizomUVBridgeWork"):
        if ok(p):
            return p
    return path


RZ_WORK_DIR = _ascii_dir(WORK_DIR)   # 交给 RizomUV 的文件只放这里

DEFAULT_CONFIG = {
    "input_dir": r"C:\ZBrushExport",
    "output_dir": OUT_DEFAULT,
    "rizomuv_exe": r"C:\RizomUV\2024.1\rizomuv.exe",
    "padding": 0.004,
    "margin": 0.004,
    "optimize_iters": 20,
    "gate_p95": 1.20,
    "gate_p99": 1.50,
    "gate_over2_pct": 0.5,
    "auto_cut": True,
    "show_in_rizomuv": True,
    "poll_interval": 1.2,
    "stable_polls": 3,
    "auto_start": True,
    "ui_port": 8777,
}


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(default, dict):
            out = dict(default)
            out.update(d or {})
            return out
        return d
    except Exception:
        return default if not isinstance(default, dict) else dict(default)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def resolve_rizomuv_exe(configured):
    """设置里的 rizomuv.exe 存在就用它；不存在则用启动器选中的那份。

    启动器是用 RizomUV 2024.1 自带的 python.exe 启动本程序的，
    所以 rizomuv.exe 就在当前解释器旁边。
    """
    if configured and os.path.isfile(configured):
        return configured
    beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "rizomuv.exe")
    return beside if os.path.isfile(beside) else configured


class Bridge(object):
    def __init__(self):
        self.cfg = load_json(CONFIG_PATH, DEFAULT_CONFIG)
        self.cfg["rizomuv_exe"] = resolve_rizomuv_exe(self.cfg.get("rizomuv_exe"))
        self.state = load_json(STATE_PATH, {"done": {}, "jobs": []})
        self.lock = threading.Lock()
        self.running = False
        self.session = None
        self.thread = None
        self.current = None          # 当前任务描述
        self.status = "空闲"
        self.last_error = ""
        self.seen = {}               # path -> (size, mtime, count)
        self.queue = []
        self.session_version = None

    # ---------- 日志 ----------
    def log(self, msg):
        os.makedirs(LOG_DIR, exist_ok=True)
        line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
        with open(os.path.join(LOG_DIR, "bridge-%s.log" % time.strftime("%Y%m%d")),
                  "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)

    # ---------- 会话 ----------
    def ensure_session(self):
        if self.session is not None and self.session.alive():
            return self.session
        if self.session is not None:
            self.log("RizomUV 会话已失效，重建")
            try:
                self.session.stop()
            except Exception:
                pass
        link_dir = os.path.join(os.path.dirname(self.cfg["rizomuv_exe"]), "RizomUVLink")
        s = RZ.RizomSession(exe=self.cfg["rizomuv_exe"], link_dir=link_dir,
                            log=self.log)
        s.start()
        self.session = s
        self.session_version = s.version
        return s

    # ---------- 监听 ----------
    def start(self):
        if self.running:
            return
        self.running = True
        self.status = "监听中"
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        self.log("开始监听: %s" % self.cfg["input_dir"])

    def stop(self):
        self.running = False
        self.status = "已停止"
        self.log("停止监听")

    def _is_stable(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return False
        key = (st.st_size, int(st.st_mtime))
        prev = self.seen.get(path)
        if prev is None or prev[0] != key[0] or prev[1] != key[1]:
            self.seen[path] = (key[0], key[1], 1)
            return False
        cnt = prev[2] + 1
        self.seen[path] = (key[0], key[1], cnt)
        if cnt < int(self.cfg["stable_polls"]):
            return False
        # 再确认能被独占打开（ZBrush 写完会释放句柄）
        try:
            with open(path, "rb"):
                pass
        except OSError:
            return False
        return True

    def _already_done(self, path):
        """处理过（通过或失败）且文件没变就跳过；重新导出（大小或时间变了）才会再处理。
        失败也要记：否则同一个坏文件会被每秒重试一次，刷满任务表。"""
        try:
            st = os.stat(path)
        except OSError:
            return True
        key = os.path.abspath(path)
        for bucket in ("done", "failed"):
            rec = self.state.get(bucket, {}).get(key)
            if rec and rec.get("size") == st.st_size and rec.get("mtime") == int(st.st_mtime):
                return True
        return False

    def _loop(self):
        while self.running:
            try:
                inp = self.cfg["input_dir"]
                if not os.path.isdir(inp):
                    self.status = "输入目录不存在: %s" % inp
                else:
                    for name in sorted(os.listdir(inp)):
                        if not name.lower().endswith(".obj"):
                            continue
                        # 跳过本程序自己的输出（含重名时的 _RizomUV_2.obj）。
                        # 以前还会跳过「结果目录里的所有文件」，结果目录和导出目录设成同一个时就什么都不处理了。
                        if re.search(r"_rizomuv(_\d+)?\.obj$", name, re.I):
                            continue
                        p = os.path.join(inp, name)
                        if not os.path.isfile(p):
                            continue
                        if self._already_done(p):
                            continue
                        if p in self.queue:
                            continue
                        if self._is_stable(p):
                            self.queue.append(p)
                            self.log("检测到导出完成: %s" % name)
                while self.queue and self.running:
                    p = self.queue.pop(0)
                    self._run_job(p)
            except Exception as e:
                self.last_error = "%s: %s" % (type(e).__name__, e)
                self.log("监听循环异常: %s" % traceback.format_exc())
            time.sleep(float(self.cfg["poll_interval"]))

    # ---------- 任务 ----------
    def _unique_out(self, name):
        stem = os.path.splitext(name)[0]
        cand = os.path.join(self.cfg["output_dir"], stem + "_RizomUV.obj")
        i = 2
        while os.path.exists(cand):
            cand = os.path.join(self.cfg["output_dir"], "%s_RizomUV_%d.obj" % (stem, i))
            i += 1
        return cand

    def _run_job(self, src):
        name = os.path.basename(src)
        jobid = time.strftime("%Y%m%d-%H%M%S") + "-" + os.path.splitext(name)[0][:24]
        # 暂存目录名只用时间戳：文件名可能含中文，RizomUV 打不开
        work = os.path.join(RZ_WORK_DIR, time.strftime("%Y%m%d-%H%M%S") + "-%03d" % (int(time.time() * 1000) % 1000))
        os.makedirs(work, exist_ok=True)
        os.makedirs(self.cfg["output_dir"], exist_ok=True)
        staged = os.path.join(work, "in.obj")
        self.current = {"id": jobid, "name": name, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.status = "处理中: %s" % name
        t0 = time.time()
        self.log("==== 任务 %s ====" % jobid)

        rec = {"id": jobid, "name": name, "src": src, "ok": False,
               "time": time.strftime("%Y-%m-%d %H:%M:%S"), "stage": "", "message": "",
               "out": None, "metrics": None, "seconds": 0.0}

        try:
            shutil.copy2(src, staged)
            out = self._unique_out(name)
            rz_out = os.path.join(work, "result.obj")   # RizomUV 先写到纯 ASCII 路径，再复制到结果目录
            res = None
            last_err = None
            for attempt in (1, 2):
                try:
                    s = self.ensure_session()
                    res = BC.process(
                        s, staged, rz_out, work,
                        padding=float(self.cfg["padding"]),
                        margin=float(self.cfg["margin"]),
                        optimize_iters=int(self.cfg["optimize_iters"]),
                        log=self.log,
                        auto_cut=bool(self.cfg.get("auto_cut", True)),
                        gate={"p95_max": float(self.cfg["gate_p95"]),
                              "p99_max": float(self.cfg["gate_p99"]),
                              "over2_pct_max": float(self.cfg["gate_over2_pct"])})
                    break
                except Exception as e:
                    last_err = e
                    self.log("第 %d 次尝试异常: %s" % (attempt, e))
                    # 会话可能已死，重建后重试一次
                    if self.session is not None:
                        try:
                            self.session.stop()
                        except Exception:
                            pass
                    self.session = None
            if res is None:
                raise RZ.RizomError("处理失败: %s" % last_err)

            rec["stage"] = res.stage
            rec["message"] = res.message
            for line in res.log:
                self.log("  " + line)
            if not res.ok:
                rec["ok"] = False
                self.log("任务失败: %s" % res.message)
            else:
                shutil.copy2(rz_out, out)
                m = UM.parse_obj(out)
                metrics = UM.analyze(m, raster_n=1024)
                passed, why = BC.quality_gate(
                    metrics,
                    p95_max=float(self.cfg["gate_p95"]),
                    p99_max=float(self.cfg["gate_p99"]),
                    over2_pct_max=float(self.cfg["gate_over2_pct"]))
                # 拓扑一致性
                topo_ok = (metrics["nv"] == res.in_stats["nv"]
                           and metrics["nf"] == res.in_stats["nf"])
                if not topo_ok:
                    passed = False
                    why.append("拓扑不一致: 输入 v=%d f=%d, 输出 v=%d f=%d"
                               % (res.in_stats["nv"], res.in_stats["nf"],
                                  metrics["nv"], metrics["nf"]))
                rec["metrics"] = {
                    "nv": metrics["nv"], "nf": metrics["nf"],
                    "islands_uv": metrics["islands_uv"],
                    "uv_bbox": metrics["uv_bbox"],
                    "p50": metrics["stretch_p50"], "p95": metrics["stretch_p95"],
                    "p99": metrics["stretch_p99"], "max": metrics["stretch_max"],
                    "over2_pct": metrics["stretch_over2_pct"],
                    "flips": metrics["flips"],
                    "flip_area_pct": 100.0 * (metrics.get("flip_area_ratio") or 0),
                    "overlap_px": metrics["overlap_px"],
                }
                rec["parts"] = res.in_stats.get("islands_3d")       # 模型本来有几片
                rec["cut"] = getattr(res, "cut_variant", None)       # 是否自动剪开过
                rec["ok"] = bool(passed)
                rec["out"] = out
                rec["message"] = "通过" if passed else "; ".join(why)
                self.log("质量门槛: %s %s" % ("PASS" if passed else "FAIL", why))
                if passed:
                    self._mark_done(src, out)
                else:
                    self.log("未通过验收，输出保留供排查: %s" % out)
        except Exception as e:
            rec["ok"] = False
            rec["message"] = "%s: %s" % (type(e).__name__, e)
            self.log("任务异常: %s" % traceback.format_exc())

        rec["seconds"] = round(time.time() - t0, 1)
        if not rec["ok"]:
            self._mark_failed(src)
        with self.lock:
            self.state.setdefault("jobs", []).insert(0, rec)
            self.state["jobs"] = self.state["jobs"][:60]
            save_json(STATE_PATH, self.state)
        self._write_report(rec)
        self.current = None
        self.status = "监听中"
        self.log("==== 任务结束 ok=%s (%.1fs) ====" % (rec["ok"], rec["seconds"]))

    def _mark_failed(self, src):
        try:
            st = os.stat(src)
            self.state.setdefault("failed", {})[os.path.abspath(src)] = {
                "size": st.st_size, "mtime": int(st.st_mtime), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
            self.log("这个文件不会自动重试；在 ZBrush 里重新导出（覆盖它）后会再处理")
        except OSError:
            pass

    def _mark_done(self, src, out):
        try:
            st = os.stat(src)
            self.state.setdefault("done", {})[os.path.abspath(src)] = {
                "size": st.st_size, "mtime": int(st.st_mtime),
                "out": out, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
            save_json(STATE_PATH, self.state)
        except OSError:
            pass

    def _write_report(self, rec):
        os.makedirs(LOG_DIR, exist_ok=True)
        p = os.path.join(LOG_DIR, "report-%s.txt" % rec["id"])
        lines = [
            "任务: %s" % rec["id"],
            "输入: %s" % rec["src"],
            "时间: %s   耗时: %.1fs" % (rec["time"], rec["seconds"]),
            "结果: %s" % ("通过" if rec["ok"] else "未通过"),
            "说明: %s" % rec["message"],
            "输出: %s" % (rec["out"] or "-"),
        ]
        m = rec.get("metrics")
        if m:
            bb = m["uv_bbox"]
            lines += [
                "",
                "顶点/面: %d / %d" % (m["nv"], m["nf"]),
                "UV 岛数: %s" % m["islands_uv"],
                "UV 范围: U=[%.4f, %.4f]  V=[%.4f, %.4f]" % tuple(bb),
                "拉伸 s1/s2: p50=%.4f p95=%.4f p99=%.4f max=%.4f" %
                (m["p50"], m["p95"], m["p99"], m["max"]),
                "拉伸>2.0 占比: %.3f%%" % m["over2_pct"],
                "翻面: %d 个 (面积 %.5f%%)" % (m["flips"], m["flip_area_pct"]),
                "重叠像素: %s" % m["overlap_px"],
            ]
        with open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    # ---------- 供 UI ----------
    def snapshot(self):
        return {
            "cfg": self.cfg,
            "running": self.running,
            "status": self.status,
            "current": self.current,
            "queue": len(self.queue),
            "session": self.session_version if (self.session and self.session.alive()) else None,
            "last_error": self.last_error,
            "jobs": self.state.get("jobs", [])[:20],
            "log_tail": self._log_tail(),
        }

    def _log_tail(self, n=40):
        p = os.path.join(LOG_DIR, "bridge-%s.log" % time.strftime("%Y%m%d"))
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                return f.read().splitlines()[-n:]
        except OSError:
            return []


BRIDGE = Bridge()


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>ZBrush → RizomUV 自动桥接</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--line:#e2e5ea;--tx:#1d2129;--dim:#6b7280;
--ok:#0f9d58;--bad:#d93025;--pri:#1a73e8}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);
font:14px/1.6 "Microsoft YaHei","Segoe UI",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:22px}
h1{font-size:20px;margin:0 0 4px}
.sub{color:var(--dim);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:16px 18px;margin-bottom:14px}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.state{display:flex;align-items:center;gap:14px}
.dot{width:12px;height:12px;border-radius:50%;background:#bbb;flex:0 0 auto}
.dot.on{background:var(--ok);box-shadow:0 0 0 4px rgba(15,157,88,.15)}
.dot.busy{background:#f9ab00;box-shadow:0 0 0 4px rgba(249,171,0,.18)}
.big{font-size:16px;font-weight:600}
button{border:1px solid var(--line);background:#fff;border-radius:8px;
padding:8px 16px;font-size:14px;cursor:pointer}
button.pri{background:var(--pri);color:#fff;border-color:var(--pri)}
button.danger{color:var(--bad);border-color:#f2c6c2}
button:disabled{opacity:.45;cursor:not-allowed}
label{display:block;font-size:12px;color:var(--dim);margin-bottom:4px}
input[type=text],input[type=number]{width:100%;padding:7px 10px;border:1px solid var(--line);
border-radius:7px;font:13px/1.5 Consolas,monospace;background:#fbfbfc}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line)}
th{color:var(--dim);font-weight:500;font-size:12px}
td.num{font-family:Consolas,monospace}
.tag{padding:1px 8px;border-radius:20px;font-size:12px}
.tag.ok{background:#e6f4ea;color:#0f7b45}
.tag.bad{background:#fce8e6;color:#b3261e}
pre{background:#1e1e22;color:#d6d8dc;padding:12px;border-radius:8px;
font:12px/1.55 Consolas,monospace;max-height:230px;overflow:auto;margin:0}
.hint{color:var(--dim);font-size:12px;margin-top:6px}
</style></head><body><div class="wrap">
<h1>ZBrush → RizomUV 自动桥接</h1>
<div class="sub">把 ZBrush 遮罩提取后导出的 OBJ 自动送入 RizomUV，展开并排进 1001 框</div>

<div class="card">
  <div class="state">
    <span class="dot" id="dot"></span>
    <div style="flex:1">
      <div class="big" id="st">读取中…</div>
      <div class="hint" id="st2"></div>
    </div>
    <button class="pri" id="bStart" onclick="act('start')">开始监听</button>
    <button class="danger" id="bStop" onclick="act('stop')">停止</button>
  </div>
</div>

<div class="card">
  <div class="grid">
    <div><label>ZBrush 导出目录（监听这个文件夹）</label>
      <input type="text" id="input_dir"></div>
    <div><label>处理结果目录</label>
      <input type="text" id="output_dir"></div>
  </div>
  <div class="grid" style="margin-top:12px">
    <div><label>RizomUV 可执行文件</label>
      <input type="text" id="rizomuv_exe"></div>
    <div><label>处理完在 RizomUV 窗口显示</label>
      <select id="show_in_rizomuv" style="width:100%;padding:7px 10px;border:1px solid var(--line);border-radius:7px">
        <option value="true">是</option><option value="false">否</option></select></div>
  </div>
  <div class="g4" style="margin-top:12px">
    <div><label>岛间距 Padding</label><input type="number" step="0.001" id="padding"></div>
    <div><label>边距 Margin</label><input type="number" step="0.001" id="margin"></div>
    <div><label>优化迭代次数</label><input type="number" id="optimize_iters"></div>
    <div><label>P95 拉伸上限</label><input type="number" step="0.01" id="gate_p95"></div>
  </div>
  <div class="g4" style="margin-top:12px">
    <div><label>P99 拉伸上限</label><input type="number" step="0.01" id="gate_p99"></div>
    <div><label>&gt;2.0 三角形占比上限 %</label><input type="number" step="0.1" id="gate_over2_pct"></div>
    <div><label>文件稳定判定次数</label><input type="number" id="stable_polls"></div>
    <div><label>扫描间隔（秒）</label><input type="number" step="0.1" id="poll_interval"></div>
  </div>
  <div class="row" style="margin-top:14px">
    <button class="pri" onclick="saveCfg()">保存设置</button>
    <span class="hint" id="saved"></span>
  </div>
</div>

<div class="card">
  <div style="font-weight:600;margin-bottom:8px">最近任务</div>
  <table><thead><tr>
    <th>时间</th><th>文件</th><th>结果</th><th class="num">岛</th>
    <th class="num">P95</th><th class="num">P99</th><th class="num">重叠</th>
    <th class="num">耗时</th><th>说明</th></tr></thead>
    <tbody id="jobs"><tr><td colspan="9" class="hint">暂无</td></tr></tbody></table>
</div>

<div class="card">
  <div style="font-weight:600;margin-bottom:8px">运行日志</div>
  <pre id="log"></pre>
</div>
</div>
<script>
const F=["input_dir","output_dir","rizomuv_exe","padding","margin","optimize_iters",
"gate_p95","gate_p99","gate_over2_pct","stable_polls","poll_interval"];
function fmt(b){return b?(b[0].toFixed(3)+" ~ "+b[1].toFixed(3)+" / "+b[2].toFixed(3)+" ~ "+b[3].toFixed(3)):"-"}
async function refresh(){
  const r=await fetch('/api/status');const d=await r.json();
  const dot=document.getElementById('dot'),st=document.getElementById('st');
  if(d.current){dot.className='dot busy';st.textContent='处理中：'+d.current.name}
  else if(d.running){dot.className='dot on';st.textContent='监听中'}
  else{dot.className='dot';st.textContent='已停止'}
  document.getElementById('st2').textContent=
    'RizomUV: '+(d.session||'未启动')+'　队列: '+d.queue+
    (d.last_error?('　错误: '+d.last_error):'');
  document.getElementById('bStart').disabled=d.running;
  document.getElementById('bStop').disabled=!d.running;
  const c=d.cfg;F.forEach(k=>{const e=document.getElementById(k);
    if(e&&document.activeElement!==e){e.value=c[k]}});
  const sel=document.getElementById('show_in_rizomuv');
  if(sel&&document.activeElement!==sel){sel.value=String(c.show_in_rizomuv)}
  const tb=document.getElementById('jobs');
  if(!d.jobs.length){tb.innerHTML='<tr><td colspan="9" class="hint">暂无</td></tr>'}
  else{tb.innerHTML=d.jobs.map(j=>{const m=j.metrics||{};
    return '<tr><td>'+j.time+'</td><td>'+j.name+'</td><td><span class="tag '+
    (j.ok?'ok':'bad')+'">'+(j.ok?'通过':'未通过')+'</span></td><td class="num">'+
    (m.islands_uv??'-')+'</td><td class="num">'+(m.p95?m.p95.toFixed(3):'-')+
    '</td><td class="num">'+(m.p99?m.p99.toFixed(3):'-')+'</td><td class="num">'+
    (m.overlap_px??'-')+'</td><td class="num">'+j.seconds+'s</td><td>'+
    (j.message||'')+'</td></tr>'}).join('')}
  document.getElementById('log').textContent=(d.log_tail||[]).join('\n');
}
async function act(a){await fetch('/api/'+a,{method:'POST'});refresh()}
async function saveCfg(){
  const b={};F.forEach(k=>{const e=document.getElementById(k);
    b[k]=(e.type==='number')?parseFloat(e.value):e.value});
  b.show_in_rizomuv=document.getElementById('show_in_rizomuv').value==='true';
  await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(b)});
  document.getElementById('saved').textContent='已保存 '+new Date().toLocaleTimeString();
  refresh();
}
refresh();setInterval(refresh,1500);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path.startswith("/api/status"):
            self._send(200, json.dumps(BRIDGE.snapshot(), ensure_ascii=False))
        else:
            self._send(404, "{}")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        if self.path.startswith("/api/config"):
            try:
                upd = json.loads(raw.decode("utf-8"))
                for k, v in upd.items():
                    if k in DEFAULT_CONFIG:
                        BRIDGE.cfg[k] = v
                save_json(CONFIG_PATH, BRIDGE.cfg)
                BRIDGE.log("设置已更新: 输入=%s 输出=%s"
                           % (BRIDGE.cfg["input_dir"], BRIDGE.cfg["output_dir"]))
                self._send(200, '{"ok":true}')
            except Exception as e:
                self._send(500, json.dumps({"ok": False, "err": str(e)}))
        elif self.path.startswith("/api/start"):
            BRIDGE.start()
            self._send(200, '{"ok":true}')
        elif self.path.startswith("/api/stop"):
            BRIDGE.stop()
            self._send(200, '{"ok":true}')
        elif self.path.startswith("/api/quit"):
            # 桌面窗口关闭时调用：停止监听、关掉本程序开的 RizomUV，然后退出进程
            self._send(200, '{"ok":true}')
            threading.Thread(target=quit_bridge, daemon=True).start()
        else:
            self._send(404, "{}")


def quit_bridge():
    time.sleep(0.3)
    BRIDGE.stop()
    BRIDGE.log("桌面窗口已关闭，后台退出")
    s = BRIDGE.session
    if s:
        # 正常请 RizomUV 退出；它卡住时（例如刚出过错）最多等 6 秒，然后直接结束它
        t = threading.Thread(target=s.stop, daemon=True)
        t.start()
        t.join(6)
        try:
            if s._proc is not None and s._proc.poll() is None:
                s._proc.kill()
        except Exception:
            pass
    os._exit(0)


def port_owner(port):
    """返回 "free" / "bridge"（后台已经开着）/ "other"（别的程序占用）。

    不能靠绑定失败来判断：HTTPServer 在 Windows 上允许两个进程绑同一端口，
    重复双击会得到两个同时监听同一目录的后台。
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        s.connect(("127.0.0.1", port))
    except OSError:
        return "free"
    finally:
        s.close()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:%d/api/status" % port, timeout=3) as r:
            d = json.loads(r.read().decode("utf-8"))
        return "bridge" if "cfg" in d and "queue" in d else "other"
    except Exception:
        return "other"


def pause_before_close():
    """双击启动时窗口会随程序退出而消失，停住让人看到原因。"""
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\n按回车键关闭这个窗口...")
        except EOFError:
            pass


def main():
    port = int(BRIDGE.cfg.get("ui_port") or 8777)
    owner = port_owner(port)
    if owner == "bridge":
        print("手办水贴自动展UV 已经开着，不用再启动一次，直接打开控制面板。", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open("http://127.0.0.1:%d/" % port)
        time.sleep(4)
        return
    if owner == "other":
        print("没有启动：端口 %d 被别的程序占用了。\n"
              "请关掉占用的程序，或者把 %s 里的 ui_port 改成别的数字（例如 8778）。"
              % (port, CONFIG_PATH), flush=True)
        pause_before_close()
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(WORK_DIR, exist_ok=True)
    os.makedirs(BRIDGE.cfg["output_dir"], exist_ok=True)
    if not os.path.isdir(BRIDGE.cfg["input_dir"]):
        try:
            os.makedirs(BRIDGE.cfg["input_dir"], exist_ok=True)
        except OSError:
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:%d/" % port
    BRIDGE.log("控制面板: %s" % url)
    BRIDGE.log("RizomUV: %s" % BRIDGE.cfg["rizomuv_exe"])
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    if BRIDGE.cfg.get("auto_start"):
        BRIDGE.start()
    print("控制面板已启动: %s  (关闭此窗口即停止)" % url, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        BRIDGE.stop()
        if BRIDGE.session:
            try:
                BRIDGE.session.stop()
            except Exception:
                pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        print("\n手办水贴自动展UV 启动失败，原因见上面最后一行。", flush=True)
        pause_before_close()
        sys.exit(1)
