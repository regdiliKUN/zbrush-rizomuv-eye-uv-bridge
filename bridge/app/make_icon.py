# -*- coding: utf-8 -*-
"""生成「手办水贴自动展UV」图标：圆角深色底 + UV 1001 方框 + 两片展平后的杏仁形眼贴岛。

大尺寸（>=96，桌面图标）额外画一片弯曲的 3D 眼贴和一道「展平」箭头；
小尺寸（16~64：标题栏、任务栏、Alt+Tab 用的就是这几档，200% 缩放下任务栏取 64）单独简化，只留方框和两片岛，保证任务栏上看得清。
用法: python make_icon.py <输出目录>    产出 app.ico 和预览 preview.png
"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

BG_A = (30, 36, 84)       # 深靛（左上）
BG_B = (8, 92, 108)       # 深青（右下）
FRAME = (130, 236, 222)   # 1001 方框
WARM_A, WARM_B = (255, 176, 96), (255, 112, 84)   # 上岛：暖橙
COOL_A, COOL_B = (110, 226, 255), (58, 150, 255)  # 下岛：冰蓝


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def gradient(size, c0, c1, angle_deg=45):
    """沿 angle_deg 方向从 c0 渐变到 c1（0 度向右，90 度向下）。"""
    w, h = size
    n = int(math.ceil(math.hypot(w, h))) + 4
    ramp = Image.linear_gradient("L").resize((n, n))           # 自上而下 0→255
    ramp = ramp.rotate(90 - angle_deg, resample=Image.BICUBIC, expand=False)
    ramp = ramp.crop(((n - w) // 2, (n - h) // 2, (n - w) // 2 + w, (n - h) // 2 + h))
    return Image.composite(Image.new("RGB", size, c1), Image.new("RGB", size, c0), ramp)


def almond(cx, cy, rx, ry, n=160):
    """杏仁形：上下两条弧，内眼角略收窄（与测试件同形）。"""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = math.cos(t)
        y = math.sin(t) * (1.0 - 0.16 * math.cos(t) ** 2)   # 眼形：两端略收，不要尖
        pts.append((cx + rx * x, cy + ry * y))
    return pts


def paint_shape(img, pts, c0, c1, angle=90, shadow=True, S=1024):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    if shadow:
        sh = mask.filter(ImageFilter.GaussianBlur(S * 0.018))
        dark = Image.new("RGBA", img.size, (0, 0, 0, 0))
        dark.putalpha(sh.point(lambda v: int(v * 0.45)))
        img.alpha_composite(dark, (0, int(S * 0.012)))
    fill = gradient(img.size, c0, c1, angle).convert("RGBA")
    fill.putalpha(mask)
    img.alpha_composite(fill)
    return mask


def mesh_lines(img, mask, color, step, width):
    """岛上的四边面网格线：只画在岛内部。"""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w, h = img.size
    for x in range(0, w, step):
        d.line([(x, 0), (x, h)], fill=color, width=width)
    for y in range(0, h, step):
        d.line([(0, y), (w, y)], fill=color, width=width)
    a = layer.getchannel("A")
    layer.putalpha(Image.composite(a, Image.new("L", img.size, 0), mask))
    img.alpha_composite(layer)


def render(S, detail):
    """在 S x S 画布上画一枚图标（S 取渲染尺寸，后面再缩小）。"""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    m = S * 0.04
    r = S * 0.22
    bgmask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(bgmask).rounded_rectangle([m, m, S - m, S - m], radius=r, fill=255)
    bg = gradient((S, S), BG_A, BG_B, 55).convert("RGBA")
    # 左上柔光
    glow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(glow).ellipse([-S * 0.25, -S * 0.40, S * 0.70, S * 0.35], fill=46)
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.12))
    tint = Image.new("RGBA", (S, S), (150, 200, 255, 0))
    tint.putalpha(glow)
    bg.alpha_composite(tint)
    bg.putalpha(bgmask)
    img.alpha_composite(bg)
    d = ImageDraw.Draw(img)

    if detail:
        tile = (S * 0.38, S * 0.32, S * 0.86, S * 0.80)   # 1001 方框，偏右下
    else:
        tile = (S * 0.20, S * 0.20, S * 0.80, S * 0.80)
    x0, y0, x1, y1 = tile
    tw = x1 - x0
    # 方框内淡网格
    if detail:
        for k in range(1, 4):
            gx = x0 + tw * k / 4
            gy = y0 + tw * k / 4
            d.line([(gx, y0), (gx, y1)], fill=FRAME + (40,), width=max(1, int(S * 0.004)))
            d.line([(x0, gy), (x1, gy)], fill=FRAME + (40,), width=max(1, int(S * 0.004)))
    fw = max(1, int(S * (0.014 if detail else 0.045)))
    d.rectangle(tile, outline=FRAME + (235,), width=fw)

    # 两片展平后的岛：上下堆叠，正如真实输出
    cx = (x0 + x1) / 2
    rx = tw * 0.40
    ry = tw * (0.175 if detail else 0.19)
    up = almond(cx, y0 + tw * 0.28, rx, ry)
    dn = almond(cx, y0 + tw * 0.72, rx, ry)
    mu = paint_shape(img, up, WARM_A, WARM_B, 100, shadow=detail, S=S)
    md = paint_shape(img, dn, COOL_A, COOL_B, 100, shadow=detail, S=S)
    if detail:
        step = max(4, int(S * 0.028))
        mesh_lines(img, mu, (255, 255, 255, 70), step, max(1, int(S * 0.003)))
        mesh_lines(img, md, (255, 255, 255, 70), step, max(1, int(S * 0.003)))

    if detail:
        # 左上：一片弯曲的 3D 眼贴（穹面，球面明暗 + 纬线），一道弧线把它「展平」进方框
        lx, ly, lrx, lry = S * 0.255, S * 0.235, S * 0.150, S * 0.088
        lm = Image.new("L", (S, S), 0)
        ImageDraw.Draw(lm).polygon(almond(lx, ly, lrx, lry), fill=255)
        sh = lm.filter(ImageFilter.GaussianBlur(S * 0.02))
        dark = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        dark.putalpha(sh.point(lambda v: int(v * 0.5)))
        img.alpha_composite(dark, (0, int(S * 0.018)))
        lens = Image.new("RGBA", (S, S), (214, 86, 70, 255))            # 背光面
        hi = Image.new("L", (S, S), 0)
        ImageDraw.Draw(hi).ellipse([lx - lrx * 0.95, ly - lry * 1.05, lx + lrx * 0.55, ly + lry * 0.55], fill=255)
        hi = hi.filter(ImageFilter.GaussianBlur(S * 0.035))
        lens = Image.composite(Image.new("RGBA", (S, S), (255, 196, 140, 255)), lens, hi)
        spec = Image.new("L", (S, S), 0)
        ImageDraw.Draw(spec).ellipse([lx - lrx * 0.55, ly - lry * 0.75, lx - lrx * 0.05, ly - lry * 0.25], fill=255)
        spec = spec.filter(ImageFilter.GaussianBlur(S * 0.012))
        lens = Image.composite(Image.new("RGBA", (S, S), (255, 246, 226, 255)), lens, spec.point(lambda v: int(v * 0.8)))
        ld = ImageDraw.Draw(lens)
        lw = max(1, int(S * 0.0035))
        for k in range(-3, 4):                                           # 纬线：向下弯，体现穹面
            off = k / 4.0
            ys = ly + lry * off
            half = lrx * math.sqrt(max(0.0, 1 - off * off))
            arc = [(lx + half * u, ys + lry * 0.30 * (1 - u * u)) for u in [j / 20.0 - 1 for j in range(41)]]
            ld.line(arc, fill=(255, 255, 255, 80), width=lw)
        for k in range(-2, 3):                                           # 经线
            u = k / 3.0
            arc = [(lx + lrx * u * math.sqrt(max(0.0, 1 - v * v)), ly + lry * v) for v in [j / 20.0 - 1 for j in range(41)]]
            ld.line(arc, fill=(255, 255, 255, 60), width=lw)
        lens.putalpha(lm)
        img.alpha_composite(lens)
        d = ImageDraw.Draw(img)
        # 展平箭头：从穹面下方弧形落进方框左上
        p0, c, p1 = (S * 0.255, S * 0.36), (S * 0.24, S * 0.50), (S * 0.335, S * 0.52)
        curve = [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
                  (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in [i / 40 for i in range(41)]]
        aw = max(2, int(S * 0.018))
        d.line(curve[:-3], fill=FRAME + (255,), width=aw, joint="curve")
        ex, ey = curve[-1]
        px_, py_ = curve[-6]
        ang = math.atan2(ey - py_, ex - px_)
        hl = S * 0.05
        d.polygon([(ex + math.cos(ang) * hl * 0.35, ey + math.sin(ang) * hl * 0.35),
                   (ex + math.cos(ang + 2.45) * hl, ey + math.sin(ang + 2.45) * hl),
                   (ex + math.cos(ang - 2.45) * hl, ey + math.sin(ang - 2.45) * hl)], fill=FRAME + (255,))
    return img


SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]


def build(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    big = render(1024, True)
    small = render(1024, False)
    frames = {}
    for s in SIZES:
        src = small if s <= 64 else big
        frames[s] = src.resize((s, s), Image.LANCZOS)
    ico = os.path.join(out_dir, "app.ico")
    frames[256].save(ico, format="ICO", sizes=[(s, s) for s in SIZES],
                     append_images=[frames[s] for s in SIZES if s != 256])
    big.resize((512, 512), Image.LANCZOS).save(os.path.join(out_dir, "app_512.png"))
    # 预览：深浅两种背景上各尺寸
    W = 40 + sum(max(s, 16) + 24 for s in SIZES)
    pv = Image.new("RGBA", (W, 2 * 300), (0, 0, 0, 255))
    pd = ImageDraw.Draw(pv)
    pd.rectangle([0, 0, W, 300], fill=(32, 32, 32, 255))
    pd.rectangle([0, 300, W, 600], fill=(238, 238, 238, 255))
    for row, y in ((0, 22), (1, 322)):
        x = 20
        for s in SIZES:
            pv.alpha_composite(frames[s], (x, y + (256 - s) // 2))
            x += s + 24
    pv.save(os.path.join(out_dir, "preview.png"))
    print("written", ico)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
