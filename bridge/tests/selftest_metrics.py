# -*- coding: utf-8 -*-
"""uvmetrics 拉伸度量自检（平面、单轴拉伸 2 倍、轴互换三个必过用例 + 补充用例）。

用法: python tests/selftest_metrics.py   全过返回 0，否则返回 1
"""
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import uvmetrics as UM  # noqa: E402


def grid(n=8, uvfn=None, posfn=None):
    vs, vts, fs = [], [], []
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = i / float(n), j / float(n)
            p = posfn(x, y) if posfn else (x, y, 0.0)
            vs.append(p)
            vts.append(uvfn(x, y) if uvfn else (x, y))
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            b, c, d = a + 1, a + n + 1, a + n + 2
            fs.append((a, b, d))
            fs.append((a, d, c))
    return vs, vts, fs


def write(path, vs, vts, fs):
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for p in vs:
            f.write("v %.9f %.9f %.9f\n" % p)
        for t in vts:
            f.write("vt %.9f %.9f\n" % t)
        for (a, b, c) in fs:
            f.write("f %d/%d %d/%d %d/%d\n" % (a + 1, a + 1, b + 1, b + 1, c + 1, c + 1))


def run_case(name, expect, vs, vts, fs, tol=1e-6):
    fd, p = tempfile.mkstemp(suffix=".obj")
    os.close(fd)
    try:
        write(p, vs, vts, fs)
        r = UM.analyze(UM.parse_obj(p), raster_n=0)
    finally:
        os.remove(p)
    got = (r["stretch_p50"], r["stretch_p95"], r["stretch_max"])
    ok = all(abs(g - expect) <= tol for g in got)
    print("%-4s %-38s 期望 %.3f  实测 p50/p95/max = %.6f / %.6f / %.6f"
          % ("PASS" if ok else "FAIL", name, expect, got[0], got[1], got[2]))
    return ok


def main():
    c, s = math.cos(0.7), math.sin(0.7)
    cases = [
        ("平面网格, UV = 3D", 1.0, grid()),
        ("UV 的 U 轴拉伸 2 倍 (分轴缩放)", 2.0, grid(uvfn=lambda x, y: (2 * x, y))),
        ("UV 轴互换 (镜像/旋转)", 1.0, grid(uvfn=lambda x, y: (y, x))),
        # 补充：整体等比缩放与任意角度旋转不应被误判
        ("UV 整体等比 x0.077", 1.0, grid(uvfn=lambda x, y: (0.077 * x, 0.077 * y))),
        ("UV 旋转 40 度", 1.0, grid(uvfn=lambda x, y: (c * x - s * y, s * x + c * y))),
        # 3D 平面倾斜放置、UV 仍为平面内展开 -> 1.0
        ("3D 倾斜平面, UV 为其等距展开", 1.0,
         grid(posfn=lambda x, y: (x * c, y, x * s))),
        ("V 轴压缩到 1/3", 3.0, grid(uvfn=lambda x, y: (x, y / 3.0))),
    ]
    ok = True
    for name, exp, (vs, vts, fs) in cases:
        ok = run_case(name, exp, vs, vts, fs) and ok
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
