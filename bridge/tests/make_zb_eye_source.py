# -*- coding: utf-8 -*-
"""给头模的左右眼球涂上「眼裂」顶点色，供真机 ZBrush 导入后用 Mask By Intensity 生成遮罩。

黑 = 要遮罩（眼裂内），白 = 不遮罩，边缘用灰度过渡，细分后轮廓才平滑。
顶点不改，只把多于 4 边的面拆开；只追加 ZBrush 的 #MRGB 块（MMRRGGBB，MM 固定 ff = 无遮罩，
遮罩由 ZBrush 自己算，不从文件带进去）。
用法: python make_zb_eye_source.py <头模.obj> <输出.obj>
"""
import sys


def main(src, dst):
    v, faces, owner = [], [], {}
    obj = None
    for line in open(src, encoding="utf-8"):
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            v.append(tuple(float(x) for x in p[1:4]))
        elif p[0] == "o":
            obj = p[1]
        elif p[0] == "f":
            ids = [int(t.split("/")[0]) - 1 for t in p[1:]]
            faces.append(ids)
            for i in ids:
                owner[i] = obj
    cols = []
    for i, (x, y, z) in enumerate(v):
        g = 255
        if owner.get(i) in ("Eyeball_L", "Eyeball_R"):
            cx = 2.9 if x > 0 else -2.9
            if z > 4.25:  # 只要朝前的半边
                # 眼裂：椭圆 1.55 x 0.85，眼球半轴是 1.78 x 1.2
                r = (((x - cx) / 1.55) ** 2 + ((y - 18.0) / 0.85) ** 2) ** 0.5
                g = max(0, min(255, int(round(127.5 + (r - 1.0) * 400))))
        cols.append("ff%02x%02x%02x" % (g, g, g))
    with open(dst, "w", encoding="ascii", newline="\n") as f:
        for p in v:
            f.write("v %.6f %.6f %.6f\n" % p)
        for k in range(0, len(cols), 64):
            f.write("#MRGB %s\n" % "".join(cols[k:k + 64]))
        split = []
        for ids in faces:  # 多于 4 边的面扇形拆开，否则 ZBrush 导入时弹窗询问
            if len(ids) <= 4:
                split.append(ids)
            else:
                split.extend([ids[0], ids[k], ids[k + 1]] for k in range(1, len(ids) - 1))
        for ids in split:
            f.write("f %s\n" % " ".join(str(i + 1) for i in ids))
    print("v=%d f=%d dark=%d" % (len(v), len(faces), sum(1 for c in cols if c[2:4] < "80")))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
