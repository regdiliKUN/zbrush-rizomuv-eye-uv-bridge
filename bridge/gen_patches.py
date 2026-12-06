# -*- coding: utf-8 -*-
"""生成结构等价于「ZBrush 遮罩提取眼贴」的测试网格。

特征对齐原始样例：两片互不相连的开口薄片、无 UV、约 1.9 万顶点 / 3.7 万面。
仅用于管线开发与阈值校准；最终验收另用 ZBrush 真实遮罩提取的 OBJ（见 bridge/sample/示例眼贴.obj）。
"""
import math
import sys


def patch(cx, cy, cz, rx, ry, dome, rings=96, segs=96, tilt=0.0):
    """椭圆杏仁形穹面片，极坐标网格，中心扇形收口。"""
    # 中心点与环上点走同一变换（r=0：x=y=0, z=dome，再做同样的 tilt 旋转），
    # 否则加 tilt 后中心点会落到第一环外，中心扇三角形在 3D 中自折叠。
    x0, z0 = 0.0, dome
    if tilt:
        ct, st = math.cos(tilt), math.sin(tilt)
        x0, z0 = -dome * st, dome * ct
    vs = [(cx + x0, cy, cz + z0)]
    for i in range(1, rings + 1):
        r = i / float(rings)
        for j in range(segs):
            t = 2.0 * math.pi * j / segs
            # 杏仁形：V 向压缩 + 内眼角收窄
            ax = r * math.cos(t)
            ay = r * math.sin(t) * (0.62 - 0.22 * math.cos(t) ** 2)
            x = ax * rx
            y = ay * ry
            z = dome * (1.0 - r * r)
            # 轻微上翘，模拟眼睑曲面
            z += dome * 0.25 * (y / ry)
            if tilt:
                ct, st = math.cos(tilt), math.sin(tilt)
                x, z = x * ct - z * st, x * st + z * ct
            vs.append((cx + x, cy + y, cz + z))
    fs = []
    # 中心扇（顶点 0 是穹顶中心）
    for j in range(segs):
        a = 1 + j
        b = 1 + (j + 1) % segs
        fs.append((0, a, b))
    # 环带
    for i in range(rings - 1):
        base = 1 + i * segs
        nxt = base + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            a, b = base + j, base + j2
            c, d = nxt + j, nxt + j2
            fs.append((a, c, d))
            fs.append((a, d, b))
    return vs, fs


def main(out_path):
    allv, allf = [], []

    def add(vs, fs):
        off = len(allv)
        allv.extend(vs)
        allf.extend([(a + off, b + off, c + off) for (a, b, c) in fs])

    # 左右眼：间距与尺寸近似人脸比例
    v1, f1 = patch(-3.05, 0.0, 0.0, 3.0, 1.55, 0.55, tilt=0.06)
    v2, f2 = patch(3.05, 0.0, 0.0, 3.0, 1.55, 0.55, tilt=-0.06)
    add(v1, f1)
    add(v2, f2)

    with open(out_path, "w", encoding="ascii", newline="\n") as f:
        f.write("# eye patches stand-in: 2 disconnected open shells, no UV\n")
        for (x, y, z) in allv:
            f.write("v %.6f %.6f %.6f\n" % (x, y, z))
        for (a, b, c) in allf:
            f.write("f %d %d %d\n" % (a + 1, b + 1, c + 1))
    print("written %s  v=%d f=%d" % (out_path, len(allv), len(allf)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "eyesUV_standin.obj")
