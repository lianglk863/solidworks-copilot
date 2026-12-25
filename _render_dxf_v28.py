# -*- coding: utf-8 -*-
"""把 V2.8 DXF 各图幅渲染为 PNG（PIL + 中文字体），并检查所有实体是否落在内框内。"""
import sys, os, math, ezdxf
from PIL import Image, ImageDraw, ImageFont

FONT = r"C:\Windows\Fonts\simhei.ttf"


def render_region(doc, out, x0, y0, x1, y1, W=1600, font_path=FONT):
    sc = W / (x1 - x0)
    H = int(round((y1 - y0) * sc))
    im = Image.new("RGB", (W, H), (252, 252, 248))
    dr = ImageDraw.Draw(im)
    col = {"OUTLINE": (20, 20, 20), "THIN": (90, 90, 90), "FRAME": (0, 0, 0),
           "DIM": (0, 120, 0), "TEXT": (150, 90, 0), "CENT": (200, 0, 0), "HIDDEN": (0, 90, 200)}

    def P(x, y):
        return ((x - x0) * sc, (y1 - y) * sc)

    fc = {}

    def font(px):
        px = max(6, int(round(px)))
        if px not in fc:
            fc[px] = ImageFont.truetype(font_path, px)
        return fc[px]

    msp = doc.modelspace()
    for e in msp:
        t = e.dxftype()
        if t == "LINE":
            c = col.get(e.dxf.layer, (0, 0, 0))
            dr.line([P(e.dxf.start.x, e.dxf.start.y), P(e.dxf.end.x, e.dxf.end.y)], fill=c, width=1)
        elif t == "LWPOLYLINE":
            c = col.get(e.dxf.layer, (0, 0, 0))
            pts = [P(p[0], p[1]) for p in e.get_points("xy")]
            if e.closed:
                pts.append(pts[0])
            if len(pts) >= 2:
                dr.line(pts, fill=c, width=1)
        elif t == "CIRCLE":
            c = col.get(e.dxf.layer, (0, 0, 0))
            cx, cy = e.dxf.center.x, e.dxf.center.y
            r = e.dxf.radius
            a = P(cx - r, cy + r); b = P(cx + r, cy - r)
            dr.ellipse([a[0], a[1], b[0], b[1]], outline=c, width=1)
        elif t == "ARC":
            c = col.get(e.dxf.layer, (0, 0, 0))
            cx, cy = e.dxf.center.x, e.dxf.center.y
            r = e.dxf.radius
            a0, a1 = e.dxf.start_angle, e.dxf.end_angle
            if a1 < a0:
                a1 += 360.0
            n = max(8, int((a1 - a0) / 3))
            pts = [P(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                     cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
            dr.line(pts, fill=c, width=1)
        elif t == "TEXT":
            c = col.get(e.dxf.layer, (0, 0, 0))
            s = e.dxf.text
            hpx = e.dxf.height * sc
            f = font(hpx * 1.02)
            ang = math.radians(e.dxf.get("rotation", 0.0) or 0.0)
            # 估算文字宽度
            bb = dr.textbbox((0, 0), s, font=f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            # 以渲染后基线定位；先生成透明片再旋转
            pad = 4
            tile = Image.new("RGBA", (tw + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
            td = ImageDraw.Draw(tile)
            td.text((pad - bb[0], pad - bb[1]), s, font=f, fill=c + (255,))
            ins = e.dxf.insert
            halign = e.dxf.get("halign", 0) or 0
            valign = e.dxf.get("valign", 0) or 0
            px, py = P(ins.x, ins.y)
            # 对齐点（近似）：默认左基线
            if halign == 1:
                ax, ay = 0, -th / 2.0
            elif halign == 2:
                ax, ay = -tw, -th / 2.0
            else:
                ax, ay = 0, -th
            if valign == 2:
                ay = -th / 2.0
            elif valign == 3:
                ay = 0
            elif valign == 1:
                ay = -th
            # 在文字局部坐标（x 右, y 上）中，(ax, ay) 对齐到插入点
            if abs(ang) < 1e-6:
                im.paste(tile, (int(round(px + ax - pad)), int(round(py + ay - pad))), tile)
            else:
                rot = tile.rotate(math.degrees(ang), expand=True, resample=Image.BICUBIC)
                # 旋转中心：tile 内对齐点在 tile 坐标中的位置
                tx, ty = pad + ax, pad + ay
                cx0, cy0 = tile.size[0] / 2.0, tile.size[1] / 2.0
                vx, vy = tx - cx0, ty - cy0
                ca, sa = math.cos(ang), math.sin(ang)
                # 屏幕 y 向下，角度逆时针（数学正向）→ 屏幕旋转 -ang
                rx = vx * ca + vy * sa
                ry = -vx * sa + vy * ca
                rcx, rcy = rot.size[0] / 2.0, rot.size[1] / 2.0
                im.paste(rot, (int(round(px - (rcx + rx))), int(round(py - (rcy + ry)))), rot)
    im.save(out)
    return im.size


def check_inside(doc, x0, y0, x1, y1):
    """统计本图幅内超出内框（左25/下10/右831/上584）的实体（FRAME 图层除外）。"""
    bad = []
    lo_x, hi_x, lo_y, hi_y = 24.5, 831.5, 9.5, 584.5
    for e in doc.modelspace():
        if e.dxf.layer == "FRAME":
            continue
        t = e.dxftype()
        pts = []
        extra_y = 0.0
        if t == "LINE":
            pts = [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
        elif t == "CIRCLE":
            cx, cy, r = e.dxf.center.x, e.dxf.center.y, e.dxf.radius
            pts = [(cx - r, cy - r), (cx + r, cy + r)]
        elif t == "ARC":
            cx, cy, r = e.dxf.center.x, e.dxf.center.y, e.dxf.radius
            pts = [(cx - r, cy - r), (cx + r, cy + r)]
        elif t == "TEXT":
            pts = [(e.dxf.insert.x, e.dxf.insert.y)]
            extra_y = (e.dxf.height or 0.0) * 0.95
            if abs(e.dxf.get("rotation", 0.0) or 0.0) > 1:
                extra_y = 0.0
        else:
            continue
        pts_abs = [(x, y) for (x, y) in pts]
        # 仅检查落在本图幅范围内的实体
        xs = [p[0] for p in pts_abs]
        if max(xs) < x0 - 0.5 or min(xs) > x0 + 842:
            continue
        for (x, y) in pts_abs:
            lx, ly = x - x0, y - y0
            if lx < lo_x or lx > hi_x or ly < lo_y or (ly + extra_y) > hi_y:
                bad.append((t, e.dxf.layer, round(float(lx), 1), round(float(ly), 1),
                            e.dxf.text[:26] if t == "TEXT" else ""))
                break
    return bad


def check_text(doc, x0, cells=None):
    """按估算字宽检查所有 TEXT 的外包框：越出内框 / 越出所属格子 / 压到其他文字。"""
    from gen_silo_v28_docs import _tw
    issues = []
    boxes = []
    for e in doc.modelspace().query("TEXT"):
        if e.dxf.layer == "FRAME":
            continue
        x, y = e.dxf.insert.x - x0, e.dxf.insert.y
        if x < -5 or x > 900:
            continue
        s = e.dxf.text
        h = e.dxf.height or 3.0
        rot = e.dxf.get("rotation", 0.0) or 0.0
        w = _tw(s, h)
        ha = e.dxf.get("halign", 0) or 0
        va = e.dxf.get("valign", 0) or 0
        if abs(rot) < 1.0:
            if ha == 1 or ha == 4:
                bx0, bx1 = x - w / 2.0, x + w / 2.0
            elif ha == 2:
                bx0, bx1 = x - w, x
            else:
                bx0, bx1 = x, x + w
            if va == 2 or ha == 4:
                by0, by1 = y - h / 2.0, y + h / 2.0
            else:
                by0, by1 = y, y + h
        elif abs(rot - 90.0) < 1.0:
            bx0, bx1 = x - h / 2.0, x + h / 2.0
            by0, by1 = y - w / 2.0, y + w / 2.0
        else:
            continue
        boxes.append((bx0, by0, bx1, by1, s))
        if bx0 < 24.5 or bx1 > 831.5 or by0 < 9.5 or by1 > 584.5:
            issues.append(("越框", s[:26], round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)))
        if cells:
            for (cx0, cy0, cx1, cy1) in cells:
                if cx0 <= x <= cx1 and cy0 <= y <= cy1:
                    if bx0 < cx0 + 1.0 or bx1 > cx1 - 1.0 or by0 < cy0 + 1.0 or by1 > cy1 - 1.0:
                        issues.append(("出格", s[:26], round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)))
                    break
    # 文字互相压叠（仅报重叠面积 > 4 且非同串）
    for i in range(len(boxes)):
        a = boxes[i]
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            ox = min(a[2], b[2]) - max(a[0], b[0])
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if ox > 0.8 and oy > 0.8:
                issues.append(("压字", a[4][:16] + " x " + b[4][:16], round(ox, 1), round(oy, 1)))
    return issues


if __name__ == "__main__":
    path, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    doc = ezdxf.readfile(path)
    titles = {}
    for e in doc.modelspace().query("TEXT"):
        s = e.dxf.text
        if "  第 " in s and s.endswith("张"):
            try:
                k = int(s.split("第 ")[1].split(" 张")[0])
                titles[k] = s
            except Exception:
                pass
    print("sheets found:", sorted(titles))
    for k in sorted(titles):
        x0 = (k - 1) * 921.0
        out = os.path.join(outdir, "sheet%d.png" % k)
        sz = render_region(doc, out, x0, 0, x0 + 841, 594, W=1800)
        bad = check_inside(doc, x0, 0, x0 + 841, 594)
        cells = None
        if k in (3, 4):
            cells = [(x0 + cx, cy, x0 + cx + 230, cy + 170) for cx in (45, 300, 555) for cy in (330, 110)]
        tis = check_text(doc, x0, cells)
        print("sheet%d" % k, titles[k], sz, "越界实体", len(bad), bad[:6])
        for it in tis[:40]:
            print("    ", it)
        print("    文字问题数", len(tis))
    # flat dxf: whole extents
    if not titles:
        ext = doc.header["$EXTMAX"], doc.header["$EXTMIN"]
        print("extents", ext)
