# -*- coding: utf-8 -*-
"""启动器选路测试：不启动后台，也不碰注册表和真实安装。

把启动器复制到临时目录（路径里带空格、中文、括号、感叹号和 &），只把它查找的几个位置
换成假的，再把最后的 start 换成 echo，看它选中哪一份。
用法: python tests/test_launcher.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))
CMD = "① 双击这里启动（浏览器版）.cmd"
VM = r"C:\RizomUV\2024.1"


def console_codec():
    """启动器在当前控制台里用哪个代码页读写「记住的位置」文件。
    测试必须按同一个代码页写，否则控制台是 UTF-8（chcp 65001）时中文路径会读错。"""
    import re
    out = subprocess.run("chcp", shell=True, stdout=subprocess.PIPE).stdout.decode("ascii", "ignore")
    m = re.search(r"(\d+)", out)
    cp = int(m.group(1)) if m else 0
    return "utf-8" if cp == 65001 else ("cp%d" % cp if cp else "mbcs")


def fake_rizom(d, full=True):
    for f in ("rizomuv.exe", "python.exe"):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, f), "w").close()
    if full:
        os.makedirs(os.path.join(d, "RizomUVLink", "win"))
        open(os.path.join(d, "python310.dll"), "w").close()
        open(os.path.join(d, "RizomUVLink", "win", "rizomuvlink_python310.pyd"), "w").close()
    else:
        open(os.path.join(d, "python37.dll"), "w").close()
    return d


def console_child(cmdline, lines, outfile):
    """在本进程自己的（隐藏）控制台里跑 cmdline，逐行键入 lines，再把屏幕文字存下来。"""
    import ctypes
    import time
    from ctypes import wintypes as W
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = W.HANDLE
    k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]

    class KEY(ctypes.Structure):
        _fields_ = [("down", W.BOOL), ("rep", W.WORD), ("vk", W.WORD), ("scan", W.WORD),
                    ("ch", W.WCHAR), ("ctl", W.DWORD)]

    class REC(ctypes.Structure):
        _fields_ = [("type", W.WORD), ("key", KEY)]

    k.WriteConsoleInputW.argtypes = [W.HANDLE, ctypes.POINTER(REC), W.DWORD, W.LPVOID]
    k.ReadConsoleOutputCharacterW.argtypes = [W.HANDLE, W.LPWSTR, W.DWORD, W.DWORD, W.LPVOID]
    cin = k.CreateFileW("CONIN$", 0xC0000000, 3, None, 3, 0, None)
    cout = k.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)
    fin, fout = open("CONIN$", "r"), open("CONOUT$", "w")
    p = subprocess.Popen(cmdline, stdin=fin, stdout=fout, stderr=fout)
    n = W.DWORD()
    for line in lines:
        time.sleep(2.5)  # 等它停在提示符
        for ch in line + "\r":
            for down in (1, 0):
                r = REC(1, KEY(down, 1, 13 if ch == "\r" else 0, 0, ch, 0))
                k.WriteConsoleInputW(cin, ctypes.byref(r), 1, ctypes.byref(n))
    try:
        rc = p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = -1
    buf = ctypes.create_unicode_buffer(40000)
    k.ReadConsoleOutputCharacterW(cout, buf, 39999, 0, ctypes.byref(n))
    with open(outfile, "w", encoding="utf-8") as f:
        f.write("%d\n%s" % (rc, buf[:n.value]))


def run_typed(root, lines):
    """真控制台版：都找不到时，把 lines 逐行输入，返回 (选中的 python, 屏幕文字, 记住的位置)。"""
    import json
    run(root, reg=False)  # 借它生成好测试包
    pkg = os.path.join(root, "包 (1) & 测试!")
    cmd, pick = os.path.join(pkg, CMD), os.path.join(root, "pick.txt")
    if os.path.exists(pick):
        os.remove(pick)
    s = open(cmd, encoding="mbcs", newline="").read()
    s = s.replace("echo PICK ", '>"%s" echo PICK ' % pick)
    open(cmd, "w", encoding="mbcs", newline="").write(s)
    scr = os.path.join(root, "screen.txt")
    job = os.path.join(root, "job.json")
    json.dump(['cmd /d /c ""%s""' % cmd, lines, scr], open(job, "w", encoding="utf-8"))
    si = subprocess.STARTUPINFO()
    si.dwFlags, si.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 0
    subprocess.run([sys.executable, os.path.abspath(__file__), "--console", job],
                   creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=si, timeout=90)
    text = open(scr, encoding="utf-8").read().replace("\0", "")
    got = open(pick, encoding="mbcs").read().split('"')[1] if os.path.exists(pick) else None
    sv = os.path.join(pkg, "bridge", "rizomuv_dir.txt")
    rem = open(sv, encoding="mbcs").read().strip().strip('"') if os.path.exists(sv) else None
    return got, text, rem


def run(root, vm=None, reg=True, saved=None, stdin="\r\n", bridge=True):
    pkg = os.path.join(root, "包 (1) & 测试!")
    shutil.rmtree(pkg, ignore_errors=True)
    os.makedirs(os.path.join(pkg, "bridge"))
    if bridge:
        for f in ("bridge.py", "launcher_msg.txt", "launcher_msg_bad.txt"):
            shutil.copy(os.path.join(PKG, "bridge", f), os.path.join(pkg, "bridge"))
    s = open(os.path.join(PKG, CMD), encoding="ascii", newline="").read()
    for a, b in ((VM, vm or r"C:\__none__"),
                 (r"%ProgramFiles%\Rizom Lab\RizomUV 2024.1", r"C:\__none2__"),
                 ('start "Figure Decal Auto UV" ', "echo PICK ")):
        assert a in s, a
        s = s.replace(a, b)
    if not reg:
        s = s.replace(r"HKLM\SOFTWARE\Rizom Lab", r"HKLM\SOFTWARE\__no_such_key__")
    open(os.path.join(pkg, CMD), "w", encoding="mbcs", newline="").write(s)
    sv = os.path.join(pkg, "bridge", "rizomuv_dir.txt")
    if saved:
        open(sv, "w", encoding=console_codec()).write(saved + "\n")
    # 双层引号 = 资源管理器双击 .cmd 时的调用方式
    p = subprocess.run('cmd /d /c ""%s""' % os.path.join(pkg, CMD), input=stdin.encode("mbcs"),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    txt = p.stdout.decode("utf-8", "replace") + "\n" + p.stdout.decode("mbcs", "replace")
    pick = [x for x in p.stdout.decode(console_codec(), "replace").splitlines() if x.startswith("PICK ")]
    remembered = open(sv, encoding=console_codec()).read().strip().strip('"') if os.path.exists(sv) else None
    return p.returncode, (pick[0].split('"')[1] if pick else None), txt, remembered


def main():
    root = tempfile.mkdtemp(prefix="rz_launcher_")
    ok = True

    def check(name, cond, info=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("%s %s %s" % ("PASS" if cond else "FAIL", name, info))

    try:
        good = fake_rizom(os.path.join(root, "汉化 RizomUV (2024) & x"))
        vmdir = fake_rizom(os.path.join(root, "vm"))
        old = fake_rizom(os.path.join(root, "old2023"), full=False)
        py = lambda d: os.path.join(d, "python.exe")

        rc, pick, _, _ = run(root, vm=vmdir)
        check("虚拟机路径存在时优先用它（原用法）", pick == py(vmdir), pick)
        rc, pick, _, _ = run(root, vm=vmdir, reg=False)
        check("虚拟机没有安装登记也能用", pick == py(vmdir), pick)
        rc, pick, _, _ = run(root)
        check("真机：从安装登记找到 2024.1", pick and "2024.1" in pick and os.path.isfile(pick), pick)
        rc, pick, txt, _ = run(root, reg=False)
        check("找不到：中文说明，不启动", pick is None and rc == 1 and "没有找到 RizomUV 2024.1" in txt)
        rc, pick, _, _ = run(root, vm=old, reg=False)
        check("旧版本 (Python 3.7) 不会被选中", pick is None)
        pick, txt, rem = run_typed(root, ['"%s"' % good])
        check("拖入文件夹后启动并记住（真控制台）", pick == py(good) and rem == good, rem)
        # 宽字符在屏幕缓冲里可能夹空格，去掉空白再比
        check("控制台里中文显示正常", "没有找到RizomUV2024.1" in "".join(txt.split()))
        pick, txt, rem = run_typed(root, [old, '"%s\\rizomuv.exe"' % good])
        check("先拖错再拖 rizomuv.exe（真控制台）",
              pick == py(good) and "不是完整的RizomUV" in "".join(txt.split()), pick)
        pick, txt, rem = run_typed(root, [""])
        check("直接回车：关闭，不启动", pick is None and rem is None)
        rc, pick, _, _ = run(root, reg=False, saved=good)
        check("下次直接用记住的位置", pick == py(good), pick)
        rc, pick, _, _ = run(root, reg=False, saved='"%s"' % good)
        check("记住的位置带引号（启动器自己写的格式）", pick == py(good), pick)
        rc, pick, _, _ = run(root, vm=vmdir, saved=r"Z:\moved")
        check("记住的位置失效时继续往下找", pick == py(vmdir), pick)
        rc, pick, txt, _ = run(root, bridge=False)
        check("缺少 bridge 文件夹：中文说明", pick is None and rc == 1 and "缺少 bridge 文件夹" in txt)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--console":
        import json
        console_child(*json.load(open(sys.argv[2], encoding="utf-8")))
        sys.exit(0)
    sys.exit(main())
