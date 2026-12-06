# -*- coding: utf-8 -*-
"""强曲面测试件：用来证实/证伪「Unfold 是否真的展平」，而不是只做了平面投影。

思路：选平面投影会产生大拉伸、而真正展开后拉伸应明显下降的形状。
  cap75     球冠，极角 0..75 度（接近半球的开口面片）。XY 投影边缘拉伸 1/cos75 = 3.86；
            它有高斯曲率，任何展开都有残余形变，但应远低于投影。
  halfcyl   半圆柱面 170 度（可展曲面）。真正展开应接近 1.0；
            沿 Z 投影时边缘拉伸 1/cos85 = 11.5。这是最干净的判据。
  eyesdeep  两片杏仁形眼贴，穹高从 0.55 加到 2.2（与原测试件同拓扑，只是更深）。
  *_planarUV 同一网格，但 UV 预置为 XY 平面投影；用 XYZUVW 载入后再 Unfold，
            检验 Unfold 会不会改写已有 UV。

所有件：开口薄片、无 UV（除 *_planarUV）。
用法: python tests/gen_curved.py <输出目录>
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from gen_patches import patch  # noqa: E402


def cap(R=3.0, max_deg=75.0, rings=70, segs=140):
    th_max = math.radians(max_deg)
    vs = [(0.0, 0.0, R)]
    for i in range(1, rings + 1):
        th = th_max * i / float(rings)
        for j in range(segs):
            ph = 2 * math.pi * j / segs
            vs.append((R * math.sin(th) * math.cos(ph), R * math.sin(th) * math.sin(ph), R * math.cos(th)))
    fs = []
    for j in range(segs):
        fs.append((0, 1 + j, 1 + (j + 1) % segs))
    for i in range(rings - 1):
        base = 1 + i * segs
        nxt = base + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            a, b, c, d = base + j, base + j2, nxt + j, nxt + j2
            fs.append((a, c, d))
            fs.append((a, d, b))
    return vs, fs


def halfcyl(R=1.5, L=6.0, deg=170.0, na=100, nl=120):
    span = math.radians(deg)
    vs = []
    for j in range(nl + 1):
        x = -L / 2 + L * j / float(nl)
        for i in range(na + 1):
            a = -span / 2 + span * i / float(na)
            vs.append((x, R * math.sin(a), R * math.cos(a)))
    fs = []
    w = na + 1
    for j in range(nl):
        for i in range(na):
            a = j * w + i
            b, c, d = a + 1, a + w, a + w + 1
            fs.append((a, b, d))
            fs.append((a, d, c))
    return vs, fs


def eyesdeep(dome=2.2):
    allv, allf = [], []
    for (cx, tilt) in ((-3.05, 0.06), (3.05, -0.06)):
        v, f = patch(cx, 0.0, 0.0, 3.0, 1.55, dome, tilt=tilt)
        off = len(allv)
        allv.extend(v)
        allf.extend([(a + off, b + off, c + off) for (a, b, c) in f])
    return allv, allf


def write(path, vs, fs, planar_uv=False, title=""):
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("# %s\n" % title)
        for (x, y, z) in vs:
            f.write("v %.6f %.6f %.6f\n" % (x, y, z))
        if planar_uv:
            xs = [p[0] for p in vs]
            ys = [p[1] for p in vs]
            x0, y0 = min(xs), min(ys)
            s = 1.0 / max(max(xs) - x0, max(ys) - y0)
            for (x, y, z) in vs:
                f.write("vt %.6f %.6f\n" % ((x - x0) * s, (y - y0) * s))
            for (a, b, c) in fs:
                f.write("f %d/%d %d/%d %d/%d\n" % (a + 1, a + 1, b + 1, b + 1, c + 1, c + 1))
        else:
            for (a, b, c) in fs:
                f.write("f %d %d %d\n" % (a + 1, b + 1, c + 1))
    print("written %-28s v=%d f=%d uv=%s" % (os.path.basename(path), len(vs), len(fs), planar_uv))


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    pieces = {
        "cap75": (cap(), "spherical cap 0..75deg, open, no UV"),
        "halfcyl": (halfcyl(), "half cylinder 170deg (developable), open, no UV"),
        "eyesdeep": (eyesdeep(), "two almond patches dome=2.2, open, no UV"),
    }
    for name, ((vs, fs), title) in pieces.items():
        write(os.path.join(out_dir, name + ".obj"), vs, fs, False, title)
    for name in ("cap75", "halfcyl"):
        (vs, fs), title = pieces[name]
        write(os.path.join(out_dir, name + "_planarUV.obj"), vs, fs, True, title + " + planar XY UV")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "curved")
