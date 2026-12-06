"""uvmetrics.py - OBJ 解析与 UV 质量度量（独立于 RizomUV，用于验收取证）

度量口径：
  - islands: UV 空间连通分量（按 vt 索引并查集），与 RizomUV 的岛定义一致
  - stretch: 每个三角形 3D->UV 的仿射映射雅可比 J 的奇异值比 s1/s2
             (>=1，1.0 表示该三角形无形状畸变；整体等比缩放不改变该值)
  - flip:   同一岛内 UV 绕向不一致的三角形数
  - overlap: 光栅化互斥检测（跨岛/同岛非相邻三角形占据同一像素）
"""
import math
from collections import defaultdict


class ObjMesh:
    __slots__ = ("v", "vt", "faces", "face_vt", "name")

    def __init__(self):
        self.v = []          # [(x,y,z)]
        self.vt = []         # [(u,v)]
        self.faces = []      # [[v0,v1,v2,...]] 0-based
        self.face_vt = []    # [[vt0,vt1,...]] 与 faces 等长, None 表示该面无 vt
        self.name = ""


def parse_obj(path):
    m = ObjMesh()
    nv = nvt = 0
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line:
                continue
            c = line[0]
            if c == "v" and line[1:2] == " ":
                p = line.split()
                m.v.append((float(p[1]), float(p[2]), float(p[3])))
                nv += 1
            elif c == "v" and line[1:2] == "t":
                p = line.split()
                m.vt.append((float(p[1]), float(p[2])))
                nvt += 1
            elif c == "f" and line[1:2] == " ":
                vs, ts = [], []
                ok_uv = True
                for tok in line.split()[1:]:
                    parts = tok.split("/")
                    vi = int(parts[0])
                    vi = vi - 1 if vi > 0 else nv + vi
                    vs.append(vi)
                    if len(parts) > 1 and parts[1] != "":
                        ti = int(parts[1])
                        ti = ti - 1 if ti > 0 else nvt + ti
                        ts.append(ti)
                    else:
                        ok_uv = False
                if len(vs) >= 3:
                    m.faces.append(vs)
                    m.face_vt.append(ts if (ok_uv and len(ts) == len(vs)) else None)
            elif c == "o" and line[1:2] == " ":
                if not m.name:
                    m.name = line[2:].strip()
    return m


class DSU:
    def __init__(self, n):
        self.p = list(range(n))
        self.r = [0] * n

    def find(self, a):
        p = self.p
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.r[ra] < self.r[rb]:
            ra, rb = rb, ra
        self.p[rb] = ra
        if self.r[ra] == self.r[rb]:
            self.r[ra] += 1


def _tri2d(p0, p1, p2):
    return (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])


def _jac_singular_ratio(a1, a2, b1, b2):
    """J 满足 J*a1=b1, J*a2=b2；返回 (s_max/s_min, s_max*s_min)

    a1,a2: 3D 三角形在自身平面内的 2D 坐标；b1,b2: UV 平面 2D 坐标
    """
    d = a1[0] * a2[1] - a1[1] * a2[0]
    if abs(d) < 1e-20:
        return None, None
    id00 = a2[1] / d
    id01 = -a2[0] / d
    id10 = -a1[1] / d
    id11 = a1[0] / d
    # J = [b1 b2] * inv([a1 a2])
    j00 = b1[0] * id00 + b2[0] * id10
    j01 = b1[0] * id01 + b2[0] * id11
    j10 = b1[1] * id00 + b2[1] * id10
    j11 = b1[1] * id01 + b2[1] * id11
    # 奇异值：J^T J 特征值
    s00 = j00 * j00 + j10 * j10
    s11 = j01 * j01 + j11 * j11
    s01 = j00 * j01 + j10 * j11
    tr = s00 + s11
    det = s00 * s11 - s01 * s01
    disc = max(0.0, tr * tr / 4.0 - det)
    sq = math.sqrt(disc)
    l1 = tr / 2.0 + sq
    l2 = tr / 2.0 - sq
    if l1 <= 0:
        return None, None
    l2 = max(l2, 0.0)
    s1 = math.sqrt(l1)
    s2 = math.sqrt(l2)
    if s2 < 1e-12:
        return float("inf"), s1 * s2
    return s1 / s2, s1 * s2


def analyze(mesh, raster_n=1024):
    nv = len(mesh.v)
    nvt = len(mesh.vt)
    nf = len(mesh.faces)
    has_uv = nvt > 0 and all(fv is not None for fv in mesh.face_vt)

    res = {
        "nv": nv, "nvt": nvt, "nf": nf, "has_uv": has_uv,
        "tris": 0, "uv_bbox": None, "islands_uv": None,
        "stretch_p50": None, "stretch_p95": None, "stretch_max": None,
        "stretch_mean": None, "flips": None, "overlap_px": None,
        "degenerate": 0,
    }

    # 3D 连通分量（用于核对拓扑）；只统计被面引用的顶点，孤立点单独计数
    used_v = set()
    for fv in mesh.faces:
        used_v.update(fv)
    res["isolated_v"] = nv - len(used_v)
    dsu3 = DSU(nv)
    for fv in mesh.faces:
        for i in range(1, len(fv)):
            dsu3.union(fv[0], fv[i])
    res["islands_3d"] = len({dsu3.find(i) for i in used_v}) if used_v else 0

    if not has_uv:
        return res

    # UV 岛
    dsu = DSU(nvt)
    for ts in mesh.face_vt:
        for i in range(1, len(ts)):
            dsu.union(ts[0], ts[i])
    used_vt = set()
    for ts in mesh.face_vt:
        used_vt.update(ts)
    res["islands_uv"] = len({dsu.find(t) for t in used_vt})

    us = [mesh.vt[t][0] for t in used_vt]
    vs = [mesh.vt[t][1] for t in used_vt]
    res["uv_bbox"] = (min(us), max(us), min(vs), max(vs))

    # 逐三角形拉伸
    ratios = []
    areas = []
    recs = []  # (ratio, area3d)
    tri_sgn = []  # (island, sign, area3d)
    flip_by_island = defaultdict(lambda: [0, 0])  # island -> [pos, neg]
    tris = []
    for fi, fv in enumerate(mesh.faces):
        ts = mesh.face_vt[fi]
        if ts is None:
            continue
        for k in range(1, len(fv) - 1):
            i0, i1, i2 = fv[0], fv[k], fv[k + 1]
            t0, t1, t2 = ts[0], ts[k], ts[k + 1]
            tris.append((i0, i1, i2, t0, t1, t2))
    res["tris"] = len(tris)

    for (i0, i1, i2, t0, t1, t2) in tris:
        p0, p1, p2 = mesh.v[i0], mesh.v[i1], mesh.v[i2]
        e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        L1 = math.sqrt(e1[0] ** 2 + e1[1] ** 2 + e1[2] ** 2)
        if L1 < 1e-12:
            res["degenerate"] += 1
            continue
        u1 = (e1[0] / L1, e1[1] / L1, e1[2] / L1)
        # n = e1 x e2
        nx = e1[1] * e2[2] - e1[2] * e2[1]
        ny = e1[2] * e2[0] - e1[0] * e2[2]
        nz = e1[0] * e2[1] - e1[1] * e2[0]
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nl < 1e-18:
            res["degenerate"] += 1
            continue
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        u2 = (ny * u1[2] - nz * u1[1], nz * u1[0] - nx * u1[2], nx * u1[1] - ny * u1[0])
        a1 = (L1, 0.0)
        a2 = (e2[0] * u1[0] + e2[1] * u1[1] + e2[2] * u1[2],
              e2[0] * u2[0] + e2[1] * u2[1] + e2[2] * u2[2])
        q0, q1, q2 = mesh.vt[t0], mesh.vt[t1], mesh.vt[t2]
        b1 = (q1[0] - q0[0], q1[1] - q0[1])
        b2 = (q2[0] - q0[0], q2[1] - q0[1])
        r, ar = _jac_singular_ratio(a1, a2, b1, b2)
        if r is None:
            res["degenerate"] += 1
            continue
        a3d = 0.5 * abs(a1[0] * a2[1] - a1[1] * a2[0])
        if r != float("inf"):
            ratios.append(r)
            recs.append((r, a3d))
        if ar is not None:
            areas.append(ar)
        sgn = 1 if _tri2d(q0, q1, q2) > 0 else -1
        isl = dsu.find(t0)
        flip_by_island[isl][0 if sgn > 0 else 1] += 1
        tri_sgn.append((isl, sgn, a3d))

    if ratios:
        ratios.sort()
        n = len(ratios)

        def pct(q):
            return ratios[min(n - 1, int(q * (n - 1)))]

        res["stretch_p50"] = pct(0.50)
        res["stretch_p90"] = pct(0.90)
        res["stretch_p95"] = pct(0.95)
        res["stretch_p99"] = pct(0.99)
        res["stretch_max"] = ratios[-1]
        res["stretch_mean"] = sum(ratios) / n
        res["stretch_n"] = n
        res["stretch_over2"] = sum(1 for r in ratios if r > 2.0)
        res["stretch_over2_pct"] = 100.0 * res["stretch_over2"] / n

        # 剔除可忽略细长三角形后复核（3D 面积 < 总面积 1e-6）
        tot = sum(a for _, a in recs) or 1.0
        thr = tot * 1e-6
        rob = sorted(r for r, a in recs if a >= thr)
        res["sliver_excluded"] = len(recs) - len(rob)
        if rob:
            m = len(rob)

            def pctr(q):
                return rob[min(m - 1, int(q * (m - 1)))]

            res["stretch_p95_robust"] = pctr(0.95)
            res["stretch_max_robust"] = rob[-1]
            res["stretch_p99_robust"] = pctr(0.99)
    flips = 0
    for isl, (pos, neg) in flip_by_island.items():
        flips += min(pos, neg)
    res["flips"] = flips

    # 翻面三角形的面积占比：真正翻面的区域会有可观面积，
    # 细长退化三角形在浮点下符号不稳，需按面积区分
    dom = {isl: (1 if pos >= neg else -1) for isl, (pos, neg) in flip_by_island.items()}
    tot_area = sum(a for _, _, a in tri_sgn) or 1.0
    flip_area = sum(a for isl, s, a in tri_sgn if s != dom[isl])
    res["flip_area_ratio"] = flip_area / tot_area
    res["flip_max_area_share"] = 0.0
    if flips:
        fa = [a for isl, s, a in tri_sgn if s != dom[isl]]
        mean_a = tot_area / max(1, len(tri_sgn))
        res["flip_max_area_share"] = (max(fa) / mean_a) if fa else 0.0

    # 光栅互斥检测
    if raster_n and tris:
        N = raster_n
        owner = {}
        overlap_px = 0
        for ti, (i0, i1, i2, t0, t1, t2) in enumerate(tris):
            q0, q1, q2 = mesh.vt[t0], mesh.vt[t1], mesh.vt[t2]
            xs = (q0[0], q1[0], q2[0])
            ys = (q0[1], q1[1], q2[1])
            x0 = max(0, int(math.floor(min(xs) * N)))
            x1 = min(N - 1, int(math.ceil(max(xs) * N)))
            y0 = max(0, int(math.floor(min(ys) * N)))
            y1 = min(N - 1, int(math.ceil(max(ys) * N)))
            if x1 < x0 or y1 < y0:
                continue
            den = (q1[1] - q2[1]) * (q0[0] - q2[0]) + (q2[0] - q1[0]) * (q0[1] - q2[1])
            if abs(den) < 1e-18:
                continue
            for cy in range(y0, y1 + 1):
                py = (cy + 0.5) / N
                for cx in range(x0, x1 + 1):
                    px = (cx + 0.5) / N
                    w0 = ((q1[1] - q2[1]) * (px - q2[0]) + (q2[0] - q1[0]) * (py - q2[1])) / den
                    if w0 < -1e-9:
                        continue
                    w1 = ((q2[1] - q0[1]) * (px - q2[0]) + (q0[0] - q2[0]) * (py - q2[1])) / den
                    if w1 < -1e-9:
                        continue
                    w2 = 1.0 - w0 - w1
                    if w2 < -1e-9:
                        continue
                    key = cy * N + cx
                    prev = owner.get(key)
                    if prev is None:
                        owner[key] = ti
                    elif prev != ti:
                        overlap_px += 1
        res["overlap_px"] = overlap_px
    return res


def rewrite_uv(src, dst, fn):
    """按行重写 OBJ 的 vt，保持 v/f 与拓扑不变。fn(u,v)->(u,v)"""
    out = []
    with open(src, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("vt "):
                p = line.split()
                u, v = float(p[1]), float(p[2])
                nu, nv = fn(u, v)
                rest = (" " + " ".join(p[3:])) if len(p) > 3 else ""
                out.append("vt %.9f %.9f%s\n" % (nu, nv, rest))
            else:
                out.append(line if line.endswith("\n") else line + "\n")
    with open(dst, "w", encoding="ascii", newline="\n") as f:
        f.writelines(out)


def uv_bbox_of(mesh):
    if not mesh.vt:
        return None
    us = [p[0] for p in mesh.vt]
    vs = [p[1] for p in mesh.vt]
    return (min(us), max(us), min(vs), max(vs))


def uniform_scale_uv(src, dst, factor):
    """整体等比缩放 UV（单标量）。不改形状，因此不改变任何三角形的 s1/s2。"""
    rewrite_uv(src, dst, lambda u, v: (u * factor, v * factor))


def uniform_fit_uv(src, dst, margin=0.004, box=(0.0, 0.0, 1.0, 1.0), fill=1.0):
    """把整体 UV 等比缩放并平移进 box 内（单标量，保长宽比）。

    这是"贴合"而非"拉伸"：U/V 用同一个比例因子。
    """
    m = parse_obj(src)
    bb = uv_bbox_of(m)
    if not bb:
        raise ValueError("无 UV 数据")
    w = bb[1] - bb[0]
    h = bb[3] - bb[2]
    bw = box[1] - box[0] - 2 * margin
    bh = box[3] - box[2] - 2 * margin
    if w <= 0 or h <= 0:
        raise ValueError("UV bbox 退化")
    s = fill * min(bw / w, bh / h)
    # 缩放后居中
    nw, nh = w * s, h * s
    offx = box[0] + margin + (bw - nw) * 0.5 - bb[0] * s
    offy = box[2] + margin + (bh - nh) * 0.5 - bb[2] * s
    rewrite_uv(src, dst, lambda u, v: (u * s + offx, v * s + offy))
    return s


def summary(mesh, res):
    bb = res["uv_bbox"]
    lines = []
    lines.append("3D: v=%d  f=%d  tris=%d  components3D=%d" % (res["nv"], res["nf"], res["tris"], res["islands_3d"]))
    lines.append("UV: vt=%d  hasUV=%s  islands=%s" % (res["nvt"], res["has_uv"], res["islands_uv"]))
    if bb:
        lines.append("UV bbox: U=[%.5f, %.5f]  V=[%.5f, %.5f]" % bb)
    if res["stretch_p95"] is not None:
        lines.append("stretch s1/s2: p50=%.4f  p90=%.4f  p95=%.4f  p99=%.4f  max=%.4f" % (
            res["stretch_p50"], res["stretch_p90"], res["stretch_p95"],
            res["stretch_p99"], res["stretch_max"]))
        lines.append("  tris>2.0: %d (%.3f%%)   slivers_excluded=%d" % (
            res["stretch_over2"], res["stretch_over2_pct"], res.get("sliver_excluded", 0)))
        if res.get("stretch_p95_robust") is not None:
            lines.append("  robust: p95=%.4f  p99=%.4f  max=%.4f" % (
                res["stretch_p95_robust"], res["stretch_p99_robust"], res["stretch_max_robust"]))
    lines.append("flips=%s (面积占比 %.5f%%, 最大/均面积 %.2f)  overlap_px=%s  degenerate=%d" % (
        res["flips"], 100.0 * (res.get("flip_area_ratio") or 0),
        res.get("flip_max_area_share") or 0, res["overlap_px"], res["degenerate"]))
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    p = sys.argv[1]
    m = parse_obj(p)
    r = analyze(m)
    print(p)
    print(summary(m, r))
