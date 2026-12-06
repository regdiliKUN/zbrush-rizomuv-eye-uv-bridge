# -*- coding: utf-8 -*-
"""bridge_core.py - 单个 OBJ 的完整处理流程

为什么分两遍：
  RizomUV 的 Pack 主算法在"岛屿总尺寸大于 box"时会把 box 撑大（文档 step 4），
  而不是自动缩小岛屿。实测 6.3:1 的眼贴布局会被撑成 12.19 x 2.28。
  而 LayoutScalingMode 的 FORCE_FIT 是非等比（禁止），BEST_FIT 之外的枚举值
  在本汉化版上还导致过进程崩溃。
  因此改为：先由 RizomUV 展开并优化，再由本程序做一次**单一标量**的等比预缩，
  然后让 Pack 只做刚体排布（旋转+平移）进 1001。全程没有任何分轴缩放。
"""
import os
import shutil

import rzpipeline as RZ
import uvmetrics as UM


class JobResult(object):
    def __init__(self):
        self.ok = False
        self.stage = ""
        self.message = ""
        self.out_path = None
        self.metrics = None
        self.log = []

    def add(self, m):
        self.log.append(m)

    def as_text(self):
        return "\n".join(self.log)


def _fail(r, stage, msg):
    r.ok = False
    r.stage = stage
    r.message = msg
    r.add("[失败:%s] %s" % (stage, msg))
    return r


# ---- 超标时自动切缝 ----
# 双向弯曲的面片（球冠、深眼贴）不切缝不可能等距展平。Pass 1 拉伸超门槛时，
# 依次尝试下列自动切缝方案：Select(Auto...) 选边 -> Cut -> Unfold -> Optimize，
# 取第一个过门槛的；都不过则取拉伸最小的，仍由最终门槛如实判定，绝不放水。
# 2026-12-04 实测（球冠测试件 cap75，见 tests/gen_curved.py）：
#   Auto.StretchLimiter（点号平铺写法）有效：1 岛 -> 4 岛，P95 1.226 -> 1.032；
#   加 Auto.Skeleton.Open 结果逐字节相同（被忽略）；
#   嵌套 dict 写法的三种、以及 QuasiDevelopable 平铺写法，要么不切、要么让 RizomUV 崩溃，已删除。
#   Cut 之后的 Unfold/Optimize 偶发崩溃（0xC0000005，同一方案 2 次里崩 1 次），
#   所以同一方案崩溃后换新会话重试，最多 CUT_RETRIES 次。
_SEL = {"PrimType": "Edge", "WorkingSet": "Visible", "Select": True, "ResetBefore": True}
CUT_RETRIES = 3
# 切缝路径的单步超时（秒）。实测 RizomUV 崩溃后要等到超时才能发现（pyd 调用期间不释放 GIL，
# 轮询进程的办法无效），桥接器默认 240 s 太久；眼贴规模（~3.7 万面）单步 < 3 s，60 s 留足余量。
CUT_STEP_TIMEOUT = 60


def _sel(extra):
    d = dict(_SEL)
    d.update(extra)
    return d


# (名字, Select 参数, 切完是否先存盘再以 XYZUVW 重新载入后展开)
# 重新载入的写法是为了让 Unfold 从干净状态开始，看能否降低切缝后的崩溃率（回归实测比较）。
CUT_VARIANTS = [
    ("stretchlimiter_reload", _sel({"Auto.StretchLimiter": {}, "Auto.Quality": 0.9}), True),
    ("stretchlimiter", _sel({"Auto.StretchLimiter": {}, "Auto.Quality": 0.9}), False),
]


def stretch_ok(res, p95_max=1.20, p99_max=1.50, over2_pct_max=0.5):
    """只看拉伸三项（展开阶段还没排布，不看范围/重叠）。"""
    if res.get("stretch_p95") is None:
        return False
    return (res["stretch_p95"] <= p95_max and res["stretch_p99"] <= p99_max
            and res["stretch_over2_pct"] <= over2_pct_max)


def try_auto_cut(session, in_obj, has_uv, workdir, base_res, optimize_iters=20,
                 variants=None, gate=None, say=None):
    """依次试切缝方案。返回 (最佳 obj 路径或 None, 方案名, 度量, 日志行)。

    会话在某个方案上死掉（坑 5）时就地重建，继续下一个方案。
    """
    say = say or (lambda m: None)
    gate = gate or {}
    lines = []
    best = None  # (p95, path, name, res)

    def note(m):
        # 只进 JobResult 日志；调用方最后统一输出，避免同一行打两遍
        lines.append(m)

    saved_t = dict(getattr(session, "t", {}) or {})
    if saved_t:
        for k in ("load", "unfold", "optimize", "save"):
            session.t[k] = min(saved_t.get(k, CUT_STEP_TIMEOUT), CUT_STEP_TIMEOUT)
    try:
        return _try_auto_cut(session, in_obj, has_uv, workdir, base_res, optimize_iters,
                             variants, gate, note, lines)
    finally:
        if saved_t:
            session.t.update(saved_t)


def _try_auto_cut(session, in_obj, has_uv, workdir, base_res, optimize_iters,
                  variants, gate, note, lines):
    best = None  # (p95, path, name, res)
    for name, params, reload_after_cut in (variants or CUT_VARIANTS):
        out = os.path.join(workdir, "_cut_%s.obj" % name)
        if os.path.exists(out):
            os.remove(out)
        done = False
        for attempt in range(1, CUT_RETRIES + 1):
            try:
                if not session.alive():
                    session.stop()
                    session.start()
                session.load(in_obj, has_uv=has_uv)
                rs = session.select(params, timeout_s=CUT_STEP_TIMEOUT)
                rc = session.cut()
                if reload_after_cut:
                    seams = os.path.join(workdir, "_seams_%s.obj" % name)
                    if os.path.exists(seams):
                        os.remove(seams)
                    session.save(seams)
                    session.load(seams, has_uv=True)
                session.unfold()
                session.optimize({"Iterations": optimize_iters})
                session.save(out)
                done = True
                break
            except RZ.RizomError as e:
                note("切缝[%s] 第 %d 次失败: %s" % (name, attempt, e))
        if not done:
            continue
        if not os.path.isfile(out):
            note("切缝[%s] 未生成文件" % name)
            continue
        res = UM.analyze(UM.parse_obj(out), raster_n=0)
        if res.get("stretch_p95") is None:
            note("切缝[%s] 结果无拉伸数据" % name)
            continue
        note("切缝[%s] Select=%r Cut=%r -> 岛=%s vt=%d P95=%.4f P99=%.4f"
             % (name, rs, rc, res["islands_uv"], res["nvt"], res["stretch_p95"], res["stretch_p99"]))
        if res["islands_uv"] == base_res["islands_uv"] and res["nvt"] == base_res["nvt"]:
            note("  -> 没切开（岛数与 UV 点数都没变），本方案无效")
            continue
        if best is None or res["stretch_p95"] < best[0]:
            best = (res["stretch_p95"], out, name, res)
        if stretch_ok(res, **gate):
            break
    if best is None:
        return None, None, None, lines
    return best[1], best[2], best[3], lines


def process(session, in_obj, out_obj, workdir,
            padding=0.004, margin=0.004,
            optimize_iters=20, max_fit_attempts=4, log=None,
            auto_cut=True, gate=None, cut_variants=None):
    """执行 加载->展开->优化->等比预缩->打包->导出，返回 JobResult"""
    say = log or (lambda m: None)
    r = JobResult()

    # ---- 预检 ----
    if not os.path.isfile(in_obj):
        return _fail(r, "preflight", "输入文件不存在: %s" % in_obj)
    try:
        m0 = UM.parse_obj(in_obj)
        r0 = UM.analyze(m0, raster_n=0)
    except Exception as e:
        return _fail(r, "preflight", "OBJ 解析失败: %s" % e)
    if r0["nf"] == 0:
        return _fail(r, "preflight", "OBJ 没有面数据")
    has_uv = r0["has_uv"]
    r.add("输入: v=%d f=%d tris=%d 分量=%d 有UV=%s vt=%d"
          % (r0["nv"], r0["nf"], r0["tris"], r0["islands_3d"], has_uv, r0["nvt"]))
    r.in_stats = r0

    os.makedirs(workdir, exist_ok=True)
    tmp1 = os.path.join(workdir, "_pass1.obj")
    tmp2 = os.path.join(workdir, "_pass2.obj")

    # ---- Pass 1: 展开 + 优化 ----
    try:
        session.load(in_obj, has_uv=has_uv)
        r.add("Load 完成 (分支=%s)" % ("XYZUVW" if has_uv else "XYZ"))
        res_u = session.unfold()
        r.add("Unfold 返回: %r" % (res_u,))
        bad = []
        if isinstance(res_u, dict):
            bad = res_u.get("BijectionFailedIslandIDs") or []
        if bad:
            r.add("  [警告] Unfold 报告双射失败岛: %s" % bad)
        res_o = session.optimize({"Iterations": optimize_iters})
        r.add("Optimize 返回: %r" % (res_o,))
        session.save(tmp1)
    except RZ.RizomError as e:
        return _fail(r, "unfold", str(e))

    if not os.path.isfile(tmp1):
        return _fail(r, "unfold", "展开后未生成中间文件")
    m1 = UM.parse_obj(tmp1)
    r1 = UM.analyze(m1, raster_n=0)
    if not r1["has_uv"]:
        return _fail(r, "unfold", "展开结果没有 UV 坐标")
    r.cut_variant = None
    r.add("展开后拉伸: P95=%.4f P99=%.4f >2.0占比=%.3f%%"
          % (r1["stretch_p95"] or -1, r1["stretch_p99"] or -1, r1.get("stretch_over2_pct") or 0))
    if auto_cut and not stretch_ok(r1, **(gate or {})):
        r.add("拉伸超门槛，尝试自动切缝重展")
        best, name, rb, lines = try_auto_cut(session, in_obj, has_uv, workdir, r1,
                                             optimize_iters=optimize_iters,
                                             variants=cut_variants, gate=gate, say=say)
        for ln in lines:
            r.add("  " + ln)
        if best and rb["stretch_p95"] < r1["stretch_p95"]:
            shutil.copyfile(best, tmp1)
            m1, r1 = UM.parse_obj(tmp1), rb
            r.cut_variant = name
            r.add("采用切缝方案 [%s]: 岛 %s, P95=%.4f%s"
                  % (name, rb["islands_uv"], rb["stretch_p95"],
                     "" if stretch_ok(rb, **(gate or {})) else "（仍超门槛，交由最终门槛判定）"))
        else:
            r.add("所有切缝方案都没有改善，保留不切缝的结果")
        if not session.alive():
            session.stop()
            session.start()
    bb = r1["uv_bbox"]
    r.add("展开后 UV bbox: U=[%.4f,%.4f] V=[%.4f,%.4f] 岛数=%s"
          % (bb[0], bb[1], bb[2], bb[3], r1["islands_uv"]))

    # ---- Pass 2: 等比预缩 + 排布 ----
    # 预缩目标：让整体布局在一个轴上刚好接近满幅，Pack 只需做刚体排布即可落进 1001
    w = bb[1] - bb[0]
    h = bb[3] - bb[2]
    if w <= 0 or h <= 0:
        return _fail(r, "prescale", "UV bbox 退化，无法排布")
    target = 0.94
    factor = target / max(w, h)
    final = None
    for attempt in range(1, max_fit_attempts + 1):
        UM.uniform_scale_uv(tmp1, tmp2, factor)
        try:
            session.load(tmp2, has_uv=True)
            session.pack(padding=padding, margin=margin)
            session.save(out_obj)
        except RZ.RizomError as e:
            return _fail(r, "pack", str(e))
        if not os.path.isfile(out_obj):
            return _fail(r, "pack", "打包后未生成输出文件")
        mf = UM.parse_obj(out_obj)
        rf = UM.analyze(mf, raster_n=0)
        bbf = rf["uv_bbox"]
        inb = (bbf[0] >= -1e-6 and bbf[1] <= 1 + 1e-6 and
               bbf[2] >= -1e-6 and bbf[3] <= 1 + 1e-6)
        r.add("尝试%d: 预缩因子=%.6f -> bbox U=[%.4f,%.4f] V=[%.4f,%.4f] 在[0,1]内=%s"
              % (attempt, factor, bbf[0], bbf[1], bbf[2], bbf[3], inb))
        if inb:
            final = rf
            break
        # 没进框：继续等比缩小后重试（仍然只改一个标量）
        factor *= 0.7

    if final is None:
        return _fail(r, "pack", "多次等比预缩后 UV 仍未落入 1001 [0,1] 框内")

    r.ok = True
    r.stage = "done"
    r.out_path = out_obj
    r.metrics = final
    r.add("输出: %s" % out_obj)
    return r


def quality_gate(res, p95_max=1.20, p99_max=1.50, over2_pct_max=0.5,
                 flip_area_max=1e-4):
    """拉伸与拓扑质量门槛，返回 (pass, [失败原因])

    翻面按**面积占比**判定：真正翻面的区域会有可观面积，
    而细长退化三角形在浮点下绕向符号不稳，按个数判会误报。
    """
    why = []
    if res.get("stretch_p95") is None:
        why.append("无拉伸数据")
    else:
        if res["stretch_p95"] > p95_max:
            why.append("P95 拉伸 %.3f > %.2f" % (res["stretch_p95"], p95_max))
        if res["stretch_p99"] > p99_max:
            why.append("P99 拉伸 %.3f > %.2f" % (res["stretch_p99"], p99_max))
        if res["stretch_over2_pct"] > over2_pct_max:
            why.append("拉伸>2.0 的三角形占比 %.2f%% > %.2f%%"
                       % (res["stretch_over2_pct"], over2_pct_max))
    far = res.get("flip_area_ratio") or 0.0
    if far > flip_area_max:
        why.append("UV 翻面面积占比 %.4f%% > %.4f%% (%d 个三角形)"
                   % (100 * far, 100 * flip_area_max, res.get("flips") or 0))
    if res.get("overlap_px"):
        why.append("UV 重叠像素 %d 个" % res["overlap_px"])
    return (len(why) == 0), why
