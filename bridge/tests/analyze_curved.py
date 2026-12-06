# -*- coding: utf-8 -*-
"""宿主机复算强曲面测试结果：每一步(s0 载入/s1 Unfold/s2 Optimize)是不是真展开。
用法: python tests/analyze_curved.py <放着 *_s0_load/_s1_unfold/_s2_opt.obj 的目录>
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import uvmetrics as UM  # noqa: E402
import unfold_evidence as E  # noqa: E402


def area_ratio_p5_p95(m):
    """UV 面积 / 3D 面积，按中位数归一化后的 P5/P95（衡量面积畸变，s1/s2 测不到）。"""
    a = []
    for fv, ts in zip(m.faces, m.face_vt):
        for k in range(1, len(fv) - 1):
            p = [m.v[fv[0]], m.v[fv[k]], m.v[fv[k + 1]]]
            q = [m.vt[ts[0]], m.vt[ts[k]], m.vt[ts[k + 1]]]
            e1 = [p[1][i] - p[0][i] for i in range(3)]
            e2 = [p[2][i] - p[0][i] for i in range(3)]
            c = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            a3 = 0.5 * math.sqrt(sum(x * x for x in c))
            a2 = 0.5 * abs((q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[1][1] - q[0][1]) * (q[2][0] - q[0][0]))
            if a3 > 1e-12:
                a.append(a2 / a3)
    a.sort()
    med = a[len(a) // 2]
    return a[int(0.05 * len(a))] / med, a[int(0.95 * len(a))] / med


def main(d):
    for n in ["halfcyl", "cap75", "eyesdeep", "halfcyl_planarUV", "cap75_planarUV"]:
        for st in ["s0_load", "s1_unfold", "s2_opt"]:
            p = os.path.join(d, "%s_%s.obj" % (n, st))
            if not os.path.isfile(p):
                continue
            m = UM.parse_obj(p)
            if not m.vt:
                print("%-17s %-9s 无UV" % (n, st))
                continue
            _, v = E.evidence(None, p)
            lo, hi = area_ratio_p5_p95(m)
            print("%-17s %-9s P95=%.3f  最佳投影%s P95=%.3f  改善x%.2f  与投影相同=%5.1f%%  面积比P5/P95=%.2f/%.2f"
                  % (n, st, v["result_p95"], v["best_proj"], v["best_proj_p95"], v["improve"],
                     100 * v["same_as_proj_frac"], lo, hi))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "curved_results"))
