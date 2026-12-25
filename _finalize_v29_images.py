# -*- coding: utf-8 -*-
"""V2.9 交付效果图收尾：去 SolidWorks 蓝色坐标标记/轴线 → 旋转转正 → 内容裁边/聚焦 → PNG + 手机版 JPG。

用法：python _finalize_v29_images.py <交付目录>
输入取自 _test/ 下各取景目录，输出到 <交付目录>/效果图_V2.9/ 与 效果图_V2.9/手机版/。
"""
import os
import sys
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(ROOT, "_test")
BG = (247, 255, 238)
PAD = 30


def deblue(im, th=40):
    """把强蓝像素（SolidWorks 原点坐标/蓝色轴线）按同列上下非蓝像素线性插值抹平。"""
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = np.maximum(r, g)
    m = ((b - mx > th) & (b > 90)) | ((b - mx > 14) & (b > 80) & (mx < 135))
    n = int(m.sum())
    if n == 0:
        return im, 0
    out = a.copy()
    H, W = m.shape
    cols = {}
    ys, xs = np.nonzero(m)
    for y, x in zip(ys.tolist(), xs.tolist()):
        cols.setdefault(x, []).append(y)
    for x, yl in cols.items():
        yl.sort()
        runs = []
        s = p = yl[0]
        for y in yl[1:]:
            if y == p + 1:
                p = y
            else:
                runs.append((s, p))
                s = p = y
        runs.append((s, p))
        for (s, e) in runs:
            ya = s - 1
            while ya >= 0 and m[ya, x]:
                ya -= 1
            yb = e + 1
            while yb < H and m[yb, x]:
                yb += 1
            ca = out[ya, x] if ya >= 0 else None
            cb = out[yb, x] if yb < H else None
            if ca is None and cb is None:
                out[s:e + 1, x] = BG
            elif ca is None:
                out[s:e + 1, x] = cb
            elif cb is None:
                out[s:e + 1, x] = ca
            else:
                for y in range(s, e + 1):
                    t = (y - ya) / float(yb - ya)
                    out[y, x] = ca * (1 - t) + cb * t
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)), n


def crop_content(im, tol=14, pad=PAD):
    a = np.asarray(im.convert("RGB")).astype(np.int16)
    bg = np.array(im.getpixel((3, 3)), dtype=np.int16)
    d = np.abs(a - bg).max(axis=2)
    m = d > tol
    ys, xs = np.nonzero(m)
    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    H, W = m.shape
    box = (max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad + 1), min(H, y1 + pad + 1))
    return im.crop(box), box


# (源截图, 逆时针旋转角, 输出名, 聚焦框) ；聚焦框=(x0,y0,x1,y1,放大倍数)，None=自动裁边
JOBS = [
    ("shots_v29/a_fit_az24.png", 0, "01_整机轴测效果图", None),
    ("shots_v29full/full_R.png", 90, "02_整机立面_检修门侧", None),
    ("shots_v29full/full_L.png", -90, "03_整机立面_外爬梯侧", None),
    ("shots_v29full/top_back.png", 0, "04_俯视图_顶盖爬梯穿护栏门洞", None),
    ("shots_v29/d_bottom_z43.png", 90, "05_底部_支腿与柱间支撑柱脚段", None),
    ("shots_v29/e_bay_z62.png", 90, "06_柱间支撑整跨_上下横撑2道加单斜撑", None),
    ("shots_v29/f_node_lo_z18.png", 90, "07_下节点特写_插板节点板与M16穿螺栓", None),
    ("shots_v29/e_bay_z70.png", 90, "08_柱间支撑整跨近景_两道横撑与单斜撑及节点板", None),
    ("shots_v29door/f_door_z12_tx1150.png", 90, "09_检修门特写_门框760x1070_门板_铰链_锁盒", (232, 500, 960, 1450, 1.55)),
    ("shots_v29/d_top_z46.png", 90, "10_顶部_护栏与檐口对夹法兰", None),
    ("shots_v29/f_hoop_z16.png", 90, "11_环箍搭接板特写_M16六角头外露", (417, 1376, 777, 1736, 2.8)),
    ("shots_v29full/top_back_mid.png", 0, "12_顶盖爬梯入口特写_护栏门洞与踏棍", None),
]


def main():
    outdir = os.path.abspath(sys.argv[1])
    d_png = os.path.join(outdir, "效果图_V2.9")
    d_jpg = os.path.join(d_png, "手机版")
    os.makedirs(d_jpg, exist_ok=True)
    for src, rot, name, focus in JOBS:
        p = os.path.join(T, src)
        im = Image.open(p).convert("RGB")
        im, nb = deblue(im)
        if rot:
            im = im.rotate(rot, expand=True)
        if focus is None:
            im, box = crop_content(im)
        else:
            x0, y0, x1, y1, sc = focus
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(im.size[0], x1), min(im.size[1], y1)
            im = im.crop((x0, y0, x1, y1))
            if abs(sc - 1.0) > 1e-6:
                im = im.resize((int(round(im.size[0] * sc)), int(round(im.size[1] * sc))), Image.LANCZOS)
            box = (x0, y0, x1, y1)
        op = os.path.join(d_png, name + ".png")
        im.save(op, optimize=True)
        im2 = im.copy()
        im2.thumbnail((1400, 1400), Image.LANCZOS)
        jp = os.path.join(d_jpg, name + ".jpg")
        im2.convert("RGB").save(jp, quality=84, optimize=True)
        print("%-46s src=%s blue=%4d rot=%4d -> %dx%d  PNG %7d B  JPG %7d B" % (
            name, os.path.basename(src), nb, rot, im.size[0], im.size[1], os.path.getsize(op), os.path.getsize(jp)))


if __name__ == "__main__":
    main()
