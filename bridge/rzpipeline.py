# -*- coding: utf-8 -*-
"""rzpipeline.py - RizomUV 2024.1 自动展开管线（会话封装）

实测得到的四条硬约束：
 1. RunRizomUV 在已有实例时会再开一个，所以绝不对同一 link 反复调用；
    本模块自行 Popen 启动，以便持有进程句柄判断存活。
 2. 不能用 RizomUVVersion() 轮询探测就绪：REQ 套接字一旦发出请求未收到回复，
    就永久停在等待状态（ZMQ EFSM），后续调用全部报 "Operation cannot be
    accomplished in current state"。必须先等 TCP 端口监听再握手。
 3. 任一调用超时即意味着 RizomUV 侧已死，该会话不可恢复，必须重建进程。
 4. 汉化版返回的状态串是 GBK，pyd 按 UTF-8 解码会抛 UnicodeDecodeError；
    此时任务通常已执行，成败改由产物度量判定。
"""
import os
import socket
import subprocess
import sys
import threading
import time

DEFAULT_EXE = r"C:\RizomUV\2024.1\rizomuv.exe"
DEFAULT_LINK = r"C:\RizomUV\2024.1\RizomUVLink"


class RizomError(Exception):
    pass


def _load_link(link_dir):
    if link_dir not in sys.path:
        sys.path.insert(0, link_dir)
    from RizomUVLink import CRizomUVLink, CZEx
    return CRizomUVLink, CZEx


class RizomSession(object):
    def __init__(self, exe=DEFAULT_EXE, link_dir=DEFAULT_LINK, log=None,
                 t_load=90, t_unfold=240, t_optimize=240, t_pack=300, t_save=120):
        self.exe = exe
        self.link_dir = link_dir
        self._log = log or (lambda m: None)
        self.link = None
        self.CZEx = None
        self.port = None
        self.version = None
        self._proc = None
        self.t = dict(load=t_load, unfold=t_unfold, optimize=t_optimize,
                      pack=t_pack, save=t_save)

    # ---------- 进程 ----------
    def _free_port(self, start=49152, end=65500):
        for p in range(start, end):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
            finally:
                s.close()
        raise RizomError("找不到可用 TCP 端口")

    def _wait_tcp(self, port, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self._proc is not None and self._proc.poll() is not None:
                raise RizomError("RizomUV 启动即退出, exitcode=%s" % self._proc.returncode)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.5)
            try:
                s.connect(("127.0.0.1", port))
                return time.time() - t0
            except OSError:
                time.sleep(0.25)
            finally:
                s.close()
        raise RizomError("RizomUV 端口 %d 在 %.0fs 内未监听" % (port, timeout))

    def start(self, timeout=120.0):
        CRizomUVLink, CZEx = _load_link(self.link_dir)
        self.CZEx = CZEx
        if not os.path.isfile(self.exe):
            raise RizomError("RizomUV 可执行文件不存在: %s" % self.exe)

        self.port = self._free_port()
        t0 = time.time()
        self._proc = subprocess.Popen([self.exe, "-id", str(self.port)],
                                      cwd=os.path.dirname(self.exe),
                                      close_fds=True)
        self._log("RizomUV 启动中 (pid=%d, port=%d)" % (self._proc.pid, self.port))
        try:
            return self._connect(CRizomUVLink, timeout, t0)
        except Exception:
            # 启动失败也要收掉自己起的进程，避免遗留孤儿 rizomuv
            self.stop()
            raise

    def _connect(self, CRizomUVLink, timeout, t0):
        waited = self._wait_tcp(self.port, timeout)
        time.sleep(2.0)

        last = None
        for _ in range(6):
            try:
                self.link = CRizomUVLink()
                self.link.Connect(self.port)
                v = self.link.RizomUVVersion()
                if v:
                    self.version = v
                    self._log("RizomUV 就绪: %s (端口 %.1fs, 总 %.1fs)"
                              % (v, waited, time.time() - t0))
                    return v
            except Exception as e:
                last = e
                self.link = None
                time.sleep(1.5)
        raise RizomError("RizomUV 握手失败: %s" % last)

    def _invalidate(self):
        self.link = None
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.kill()
            except Exception:
                pass

    def alive(self):
        return self._proc is not None and self._proc.poll() is None and self.link is not None

    def stop(self):
        try:
            if self.link is not None and self.alive():
                self.link.Quit({})
        except Exception:
            pass
        self.link = None
        # 给 Quit 一点时间自行退出，再兜底
        for _ in range(20):
            if self._proc is None or self._proc.poll() is not None:
                break
            time.sleep(0.25)
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None

    # ---------- 任务 ----------
    def _exec(self, name, params, step, timeout_s):
        if self._proc is not None and self._proc.poll() is not None:
            raise RizomError("步骤 %s 前发现 RizomUV 已退出, exitcode=%s"
                             % (step, self._proc.returncode))
        t0 = time.time()
        try:
            r = self._call_watched(name, params, timeout_s)
            self._log("  %s 完成 (%.1fs)" % (step, time.time() - t0))
            return r
        except UnicodeDecodeError:
            self._log("  %s 完成 (%.1fs, 返回串为 GBK 不可解码，改由产物校验)"
                      % (step, time.time() - t0))
            return {"__undecodable__": True}
        except Exception as e:
            # 坑 5：任何非解码类失败都视为会话报废，立即作废句柄并杀进程，
            # 让 alive() 返回 False，调用方据此重建，绝不复用。
            dead = self._proc is not None and self._proc.poll() is not None
            self._invalidate()
            if dead:
                raise RizomError("步骤 %s 期间 RizomUV 进程退出, exitcode=%s (%.1fs)"
                                 % (step, self._proc.returncode, time.time() - t0))
            raise RizomError("步骤 %s 失败: %s: %s (%.1fs)"
                             % (step, type(e).__name__, e, time.time() - t0))

    def _call_watched(self, name, params, timeout_s):
        """直接在调用线程里执行。

        2026-12-05 撤回了「每次调用开一个工作线程、主线程轮询进程」的做法：
        RizomUVLink 底层是 ZMQ 套接字，不能跨线程混用；那样做在桌面窗口每秒查询状态时
        两次让 python.exe 崩溃（0xC0000005）。而且 pyd 调用期间不释放 GIL，轮询本来就不起作用。
        崩溃发现靠调用方把单步超时设短（见 bridge_core.CUT_STEP_TIMEOUT）。
        """
        return self.link.rizomuv.Execute(name, params, int(timeout_s * 1000))

    def load(self, obj_path, has_uv):
        params = {"File.Path": obj_path}
        if has_uv:
            params["File.XYZUVW"] = True
        else:
            params["File.XYZ"] = True
        return self._exec("Load", params, "Load", self.t["load"])

    def unfold(self, params=None):
        # 必须显式 PrimType=Island：默认 "Edge" 会与（空的）边选择集取交集，
        # 实测会导致 Optimize/Unfold 长时间不返回。
        p = {"PrimType": "Island", "WorkingSet": "Visible"}
        if params:
            p.update(params)
        return self._exec("Unfold", p, "Unfold", self.t["unfold"])

    def optimize(self, params=None):
        p = {"PrimType": "Island", "WorkingSet": "Visible", "Iterations": 10}
        if params:
            p.update(params)
        return self._exec("Optimize", p, "Optimize", self.t["optimize"])

    def pack(self, padding=0.004, margin=0.004, extra=None):
        p = {
            "Translate": True,     # 文档: MUST BE EXPLICITLY ENABLED
            "PaddingSize": padding,
            "MarginSize": margin,
        }
        if extra:
            p.update(extra)
        return self._exec("Pack", p, "Pack", self.t["pack"])

    def select(self, params, timeout_s=None):
        return self._exec("Select", params, "Select", timeout_s or self.t["unfold"])

    def cut(self, params=None):
        # Cut 的默认 PrimType 就是 Edge：沿当前边选择集切开 UV
        p = {"PrimType": "Edge", "WorkingSet": "Visible"}
        if params:
            p.update(params)
        return self._exec("Cut", p, "Cut", self.t["unfold"])

    def save(self, out_path):
        return self._exec("Save", {"File.Path": out_path}, "Save", self.t["save"])
