# -*- coding: utf-8 -*-
"""判断一份 UV 是「真展开」还是「平面投影」。

两个独立证据：
  1. 拉伸：结果 UV 的 s1/s2 分位数，对比同一网格三个坐标轴平面投影的 s1/s2。
     （投影基线由本脚本直接从 3D 坐标算出，不依赖 RizomUV。）
  2. 相似度：逐岛把结果 UV 与每个轴投影做最小二乘相似变换（旋转+等比+平移+可镜像）
     对齐，报告归一化残差。残差≈0 说明 UV 只是投影的相似变换 —— Unfold 什么都没做。

依赖：输出 OBJ 的 v 顺序与输入一致（RizomUV 实测保持 v/f 数量与顺序）。
用法: python unfold_evidence.py <输入.obj(无UV也可)> <结果.obj(有UV)>
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import uvmetrics as UM  # noqa: E402


def _proj_mesh(src, axis):
    """复制网格，vt 设为去掉 axis 轴后的平面投影（每个 v 一个 vt）。"""
    m = UM.ObjMesh()
    m.v = list(src.v)
    keep = [k for k in range(3) if k != axis]
    m.vt = [(p[keep[0]], p[keep[1]]) for p in src.v]
    m.faces = [list(f) for f in src.faces]
    m.face_vt = [list(f) for f in src.faces]
    return m


def _vertex_uv(mesh):
    """每个 3D 顶点取一个 UV（接缝处取首次出现的那个），并给出它所在的 UV 岛。"""
    dsu = UM.DSU(len(mesh.vt))
    for ts in mesh.face_vt:
        for i in range(1, len(ts)):
            dsu.union(ts[0], ts[i])
    uv, isl = {}, {}
    for fv, ts in zip(mesh.faces, mesh.face_vt):
        for vi, ti in zip(fv, ts):
            if vi not in uv:
                uv[vi] = mesh.vt[ti]
                isl[vi] = dsu.find(ti)
    return uv, isl


def _similarity_residual(P, Q):
    """把 Q 用相似变换对齐到 P（允许镜像），返回 RMS 残差 / P 的 RMS 半径。"""
    n = len(P)
    pcx = sum(p[0] for p in P) / n
    pcy = sum(p[1] for p in P) / n
    qcx = sum(q[0] for q in Q) / n
    qcy = sum(q[1] for q in Q) / n
    p = [(a - pcx, b - pcy) for a, b in P]
    q = [(a - qcx, b - qcy) for a, b in Q]
    sp = sum(a * a + b * b for a, b in p)
    sq = sum(a * a + b * b for a, b in q)
    if sp <= 0 or sq <= 0:
        return None
    best = None
    for mirror in (1, -1):
        qm = [(a, mirror * b) for a, b in q]
        # 复数最小二乘：z = sum(conj(q)*p)/sum(|q|^2)
        re = sum(qa * pa + qb * pb for (qa, qb), (pa, pb) in zip(qm, p))
        im = sum(qa * pb - qb * pa for (qa, qb), (pa, pb) in zip(qm, p))
        zr, zi = re / sq, im / sq
        err = 0.0
        for (qa, qb), (pa, pb) in zip(qm, p):
            ra = zr * qa - zi * qb - pa
            rb = zr * qb + zi * qa - pb
            err += ra * ra + rb * rb
        rel = math.sqrt(err / sp)
        best = rel if best is None else min(best, rel)
    return best


def tri_ratios(mesh):
    """逐三角形 s1/s2（与 uvmetrics 同口径），退化三角形记 None。"""
    out = []
    for fv, ts in zip(mesh.faces, mesh.face_vt):
        if ts is None:
            continue
        for k in range(1, len(fv) - 1):
            p0, p1, p2 = mesh.v[fv[0]], mesh.v[fv[k]], mesh.v[fv[k + 1]]
            e1 = [p1[i] - p0[i] for i in range(3)]
            e2 = [p2[i] - p0[i] for i in range(3)]
            L1 = math.sqrt(sum(x * x for x in e1))
            n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            nl = math.sqrt(sum(x * x for x in n))
            if L1 < 1e-12 or nl < 1e-18:
                out.append(None)
                continue
            u1 = [x / L1 for x in e1]
            n = [x / nl for x in n]
            u2 = (n[1] * u1[2] - n[2] * u1[1], n[2] * u1[0] - n[0] * u1[2], n[0] * u1[1] - n[1] * u1[0])
            a1 = (L1, 0.0)
            a2 = (sum(e2[i] * u1[i] for i in range(3)), sum(e2[i] * u2[i] for i in range(3)))
            q0, q1, q2 = mesh.vt[ts[0]], mesh.vt[ts[k]], mesh.vt[ts[k + 1]]
            r, _ = UM._jac_singular_ratio(a1, a2, (q1[0] - q0[0], q1[1] - q0[1]), (q2[0] - q0[0], q2[1] - q0[1]))
            out.append(r if (r is not None and r < 1e6) else None)
    return out


def fmt_stretch(r):
    if r["stretch_p50"] is None or r["stretch_p50"] > 1e6:
        return "投影退化(三角形被压成线)"
    return "p50=%.3f p95=%.3f p99=%.3f over2=%.2f%%" % (
        r["stretch_p50"], r["stretch_p95"], r["stretch_p99"], r["stretch_over2_pct"])


def evidence(in_path, out_path):
    """主判据：拉伸改善倍数 = 最佳轴投影 P95 / 结果 P95。
    辅助判据：逐三角形「与投影拉伸相同(±1%)」的比例——Unfold 没做事时接近 100%。
    投影一律取**结果网格自身**的 3D 坐标，不依赖输入与输出的顶点顺序一致。
    位置相似残差只作参考：真展开对长条/浅曲面也可能很小（审查实测 0.005~0.12）。
    """
    lines = []
    out = UM.parse_obj(out_path)
    ro = UM.analyze(out, raster_n=0)
    if not ro["has_uv"]:
        return "结果没有 UV", None
    if in_path:
        src = UM.parse_obj(in_path)
        if (len(src.v), len(src.faces)) != (len(out.v), len(out.faces)):
            lines.append("[警告] 拓扑数量不一致 in=%d/%d out=%d/%d"
                         % (len(src.v), len(src.faces), len(out.v), len(out.faces)))
    lines.append("结果 UV: 岛=%s  %s  翻面面积=%.4f%%"
                 % (ro["islands_uv"], fmt_stretch(ro), 100 * (ro.get("flip_area_ratio") or 0)))
    res_tri = tri_ratios(out)
    uv, isl = _vertex_uv(out)
    best = None
    for axis, nm in ((2, "XY"), (1, "XZ"), (0, "YZ")):
        pm = _proj_mesh(out, axis)
        rp = UM.analyze(pm, raster_n=0)
        s = "投影 %s:  %s" % (nm, fmt_stretch(rp))
        if rp["stretch_p50"] is not None and rp["stretch_p50"] < 1e6:
            pt = tri_ratios(pm)
            pairs = [(a, b) for a, b in zip(res_tri, pt) if a is not None and b is not None]
            same = sum(1 for a, b in pairs if abs(a - b) <= 0.01 * b)
            frac = same / float(len(pairs)) if pairs else 0.0
            s += "  |逐三角形拉伸与投影相同(±1%%)=%.1f%%" % (100 * frac)
            if best is None or rp["stretch_p95"] < best[1]:
                best = (nm, rp["stretch_p95"], frac)
        keep = [k for k in range(3) if k != axis]
        groups = {}
        for vi in uv:
            groups.setdefault(isl[vi], []).append(vi)
        resid = []
        for vis in groups.values():
            if len(vis) >= 3:
                x = _similarity_residual([(out.v[i][keep[0]], out.v[i][keep[1]]) for i in vis], [uv[i] for i in vis])
                if x is not None:
                    resid.append(x)
        s += "  |位置相似残差(参考)=%s" % ", ".join("%.4f" % x for x in resid)
        lines.append(s)
    verdict = {
        "result_p95": ro["stretch_p95"],
        "best_proj": best[0] if best else None,
        "best_proj_p95": best[1] if best else None,
        "same_as_proj_frac": best[2] if best else None,
        "improve": (best[1] / ro["stretch_p95"]) if (best and ro["stretch_p95"]) else None,
    }
    return "\n".join(lines), verdict


if __name__ == "__main__":
    txt, v = evidence(sys.argv[1] if sys.argv[1] != "-" else None, sys.argv[2])
    print(txt)
    print("VERDICT", v)
