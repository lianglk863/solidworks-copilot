# -*- coding: utf-8 -*-
"""FreeCAD Part::FeaturePython 参数化代理类（V3.6）。

独立成模块以便 FCStd 保存时 pickle 记录 fc_proxy.<Class> 而非 __main__.<Class>，
从而在 FreeCAD 中重新打开 .FCStd 后仍可改 Spreadsheet 参数并自动重算。
"""
import math

import FreeCAD as App
import Part


class PerforatedTube:
    """参数化冲孔对象：execute() 每次 recompute 按当前属性重切真实错排径向圆孔。"""
    def __init__(self, obj):
        obj.Proxy = self
        for name, typ, default in (
            ("BaseShape", "App::PropertyLink", None),
            ("HoleRadius", "App::PropertyLength", 5.0),
            ("RingRadius", "App::PropertyLength", 451.0),
            ("Cols", "App::PropertyInteger", 16),
            ("Rows", "App::PropertyInteger", 3),
            ("Length", "App::PropertyLength", 860.0),
            ("Margin", "App::PropertyLength", 45.0),
        ):
            obj.addProperty(typ, name)
            setattr(obj, name, default)

    def execute(self, obj):
        base = getattr(obj, "BaseShape", None)
        if base is None or base.Shape.isNull():
            obj.Shape = Part.Shape()
            return
        hr = float(obj.HoleRadius.Value)
        rr = float(obj.RingRadius.Value)
        cols, rows = int(obj.Cols), int(obj.Rows)
        length = float(obj.Length.Value)
        margin = float(obj.Margin.Value)
        if hr <= 0 or cols <= 0 or rows <= 0:
            obj.Shape = base.Shape.copy()
            return
        y0 = margin
        span = max(1.0, length - 2.0 * margin)
        tools = []
        for j in range(rows):
            y = y0 + (j * span / max(1, rows - 1))
            off = (j % 2) * math.pi / cols
            for i in range(cols):
                a = 2.0 * math.pi * i / cols + off
                dx, dz = math.cos(a), math.sin(a)
                tools.append(Part.makeCylinder(hr, 24.0,
                                               App.Vector(rr * dx, y, rr * dz),
                                               App.Vector(-dx, 0.0, -dz)))
        obj.Shape = base.Shape.cut(Part.makeCompound(tools))


class BoltPattern:
    """参数化法兰螺栓孔阵列：execute() 按参数表实时生成绕 Y 轴均布的真实圆孔。"""
    def __init__(self, obj):
        obj.Proxy = self
        for name, typ, default in (
            ("BaseShape", "App::PropertyLink", None),
            ("HoleRadius", "App::PropertyLength", 9.0),
            ("PCD", "App::PropertyLength", 980.0),
            ("Count", "App::PropertyInteger", 16),
            ("Thick", "App::PropertyLength", 22.0),
        ):
            obj.addProperty(typ, name)
            setattr(obj, name, default)

    def execute(self, obj):
        base = getattr(obj, "BaseShape", None)
        if base is None or base.Shape.isNull():
            obj.Shape = Part.Shape()
            return
        hr = float(obj.HoleRadius.Value)
        r = float(obj.PCD.Value) / 2.0
        n = int(obj.Count)
        t = float(obj.Thick.Value)
        if hr <= 0 or n <= 0:
            obj.Shape = base.Shape.copy()
            return
        tools = []
        for i in range(n):
            a = 2.0 * math.pi * i / n
            dx, dz = math.cos(a), math.sin(a)
            tools.append(Part.makeCylinder(hr, t, App.Vector(r * dx, -2.0, r * dz),
                                           App.Vector(0.0, 1.0, 0.0)))
        obj.Shape = base.Shape.cut(Part.makeCompound(tools))


class HoopArray:
    """参数化加强箍阵列：execute() 按 hoop_n / hoop_pitch 沿 Y 生成多圈箍。"""
    def __init__(self, obj):
        obj.Proxy = self
        for name, typ, default in (
            ("BaseShape", "App::PropertyLink", None),
            ("Count", "App::PropertyInteger", 3),
            ("Pitch", "App::PropertyLength", 385.0),
            ("StartY", "App::PropertyLength", 31.0),
        ):
            obj.addProperty(typ, name)
            setattr(obj, name, default)

    def execute(self, obj):
        base = getattr(obj, "BaseShape", None)
        if base is None or base.Shape.isNull():
            obj.Shape = Part.Shape()
            return
        n = int(obj.Count)
        pitch = float(obj.Pitch.Value)
        sh = base.Shape.copy()
        parts = []
        for i in range(max(1, n)):
            s = sh.copy()
            s.translate(App.Vector(0.0, float(obj.StartY.Value) + i * pitch, 0.0))
            parts.append(s)
        obj.Shape = Part.makeCompound(parts)
