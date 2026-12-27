# -*- coding: utf-8 -*-
"""自包含 Three.js 交互预览 + 多视角出图（V3.5，搬运 three.js r128 / MIT）。

补足 V3.4.0 不足 5：不依赖 SolidWorks 内置视图（其默认 Y-up 会让 Z-up 模型侧翻），
直接把无头建模产出的 GLB 三角网转成单文件 HTML，Z-up 相机自适应包围盒；
并可用本机 Edge/Chrome 无头批量导出固定视角 PNG。
"""
import base64
import html as _html
import json
import os
import shutil
import subprocess

try:
    import numpy as np
    import trimesh
    _PRE_OK = True
    _PRE_ERR = ""
except Exception as _e:
    _PRE_OK = False
    _PRE_ERR = repr(_e)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THREE_JS = os.path.join(ROOT, "assets", "three.min.js")
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
VIEWS = {
    "iso": (0.72, 1.12), "front": (1.5708, 1.48), "right": (0.02, 1.35),
    "left": (3.1216, 1.35), "top": (1.15, 0.06), "rear": (-0.76, 1.10),
}


def _b64(arr):
    return base64.b64encode(np.ascontiguousarray(arr).tobytes()).decode("ascii")


def scene_payload(glb_or_scene):
    sc = trimesh.load(glb_or_scene) if isinstance(glb_or_scene, str) else glb_or_scene
    geoms = sc.geometry.values() if hasattr(sc, "geometry") else [sc]
    parts, all_v = [], []
    for g in geoms:
        v = np.asarray(g.vertices, dtype=np.float32)
        f = np.asarray(g.faces, dtype=np.uint32)
        if len(v) == 0 or len(f) == 0:
            continue
        fc = getattr(g.visual, "face_colors", None)
        c = fc[0][:3] if fc is not None and len(fc) else (210, 216, 218)
        parts.append({"v": _b64(v), "f": _b64(f), "n": len(v), "nf": len(f),
                      "c": "#%02X%02X%02X" % tuple(int(x) for x in c)})
        all_v.append(v)
    if not all_v:
        raise ValueError("GLB 中没有可渲染的三角网")
    V = np.vstack(all_v)
    lo, hi = V.min(axis=0), V.max(axis=0)
    return {"parts": parts, "bbox_min": lo.tolist(), "bbox_max": hi.tolist(),
            "size": (hi - lo).tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "radius": float(np.linalg.norm(hi - lo)) * 1.42 + 20.0,
            "triangles": sum(p["nf"] for p in parts)}


_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}html,body{width:100%;height:100%;overflow:hidden;background:#f7fff0;font-family:system-ui,"Microsoft YaHei",sans-serif}
#cv{width:100%;height:100%;display:block}
#bar{position:absolute;top:14px;left:14px;display:flex;gap:6px;flex-wrap:wrap}
button{background:#fff;border:1px solid #c9d6d2;border-radius:7px;padding:7px 12px;font-size:13px;color:#223;cursor:pointer}
button:hover{background:#e4f2ee}
#info{position:absolute;bottom:14px;left:16px;font-size:12px;color:#4b5b58;background:#ffffffcc;border:1px solid #d6e2de;border-radius:7px;padding:7px 11px}
</style></head><body><canvas id="cv"></canvas>
<div id="bar">
<button data-v="iso">等轴测</button><button data-v="front">正视</button><button data-v="right">右侧</button>
<button data-v="left">左侧</button><button data-v="top">俯视</button><button data-v="rear">后侧</button>
<button id="bSpin">自动旋转</button><button id="bWire">线框</button>
</div>
<div id="info">__INFO__　·　拖动旋转 / 滚轮缩放</div>
<script>__THREE__</script>
<script>
var DATA = __PAYLOAD__;
var params = new URLSearchParams(location.search);
var clean = params.get('clean') === '1';
if (clean) { document.getElementById('bar').style.display='none'; document.getElementById('info').style.display='none'; }
var cv=document.getElementById('cv'), renderer=new THREE.WebGLRenderer({canvas:cv,antialias:true});
renderer.setPixelRatio(Math.min(2,window.devicePixelRatio||1));
renderer.setClearColor(0xf7fff0,1);
renderer.outputEncoding=THREE.sRGBEncoding;
var scene=new THREE.Scene(), cam=new THREE.PerspectiveCamera(38,1,1,200000);
var target=new THREE.Vector3(DATA.center[0],DATA.center[1],DATA.center[2]);
var root=new THREE.Group(); scene.add(root);
var mats=[];
function f32(s){return new Float32Array(Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer)}
function u32(s){return new Uint32Array(Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer)}
DATA.parts.forEach(function(p){
  var g=new THREE.BufferGeometry();
  g.setAttribute('position',new THREE.BufferAttribute(f32(p.v),3));
  g.setIndex(new THREE.BufferAttribute(u32(p.f),1));
  g.computeVertexNormals();
  var m=new THREE.MeshStandardMaterial({color:new THREE.Color(p.c),metalness:0.12,roughness:0.72,side:THREE.DoubleSide});
  mats.push(m); root.add(new THREE.Mesh(g,m));
});
scene.add(new THREE.HemisphereLight(0xffffff,0xb8c4c0,0.95));
var d1=new THREE.DirectionalLight(0xffffff,0.85); d1.position.set(1,-1.2,1.6); scene.add(d1);
var d2=new THREE.DirectionalLight(0xdfe9e6,0.35); d2.position.set(-1,0.8,0.6); scene.add(d2);
var VIEWS={iso:[0.72,1.12],front:[1.5708,1.48],right:[0.02,1.35],left:[3.1216,1.35],top:[1.15,0.06],rear:[-0.76,1.10]};
var theta=0.72, phi=1.12, radius=DATA.radius, spin=false;
function setView(th,ph,rad){theta=th;phi=ph;if(rad)radius=rad;draw()}
function draw(){
  var r=radius;
  cam.position.set(target.x+r*Math.sin(phi)*Math.sin(theta),target.y-r*Math.sin(phi)*Math.cos(theta),target.z+r*Math.cos(phi));
  cam.up.set(0,0,1); cam.lookAt(target); renderer.render(scene,cam);
}
function resize(){var w=cv.clientWidth||1000,h=cv.clientHeight||1000;renderer.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix();draw()}
window.addEventListener('resize',resize); resize();
var drag=false,lx=0,ly=0;
cv.addEventListener('pointerdown',e=>{drag=true;lx=e.clientX;ly=e.clientY});
window.addEventListener('pointerup',()=>drag=false);
window.addEventListener('pointermove',e=>{if(!drag)return;theta-=(e.clientX-lx)*0.008;phi=Math.max(0.05,Math.min(Math.PI-0.05,phi-(e.clientY-ly)*0.008));lx=e.clientX;ly=e.clientY;draw()});
cv.addEventListener('wheel',e=>{e.preventDefault();radius*=e.deltaY>0?1.09:0.92;draw()},{passive:false});
document.querySelectorAll('button[data-v]').forEach(b=>b.onclick=()=>{var v=VIEWS[b.dataset.v];setView(v[0],v[1]);});
var bSpin=document.getElementById('bSpin'); if(bSpin)bSpin.onclick=()=>{spin=!spin;bSpin.textContent=spin?'停止旋转':'自动旋转'};
var bWire=document.getElementById('bWire'); if(bWire)bWire.onclick=()=>{mats.forEach(m=>m.wireframe=!m.wireframe);draw()};
var v=params.get('view'); if(v&&VIEWS[v])setView(VIEWS[v][0],VIEWS[v][1]);
function loop(){if(spin){theta+=0.006;draw()}requestAnimationFrame(loop)}loop();
</script></body></html>"""


def html_from_glb(glb_path, out_html, title="开源无头三维预览", three_js=THREE_JS):
    if not _PRE_OK:
        return {"ok": False, "status": "failed", "code": "PREVIEW_BACKEND_MISSING", "text": _PRE_ERR}
    payload = scene_payload(glb_path)
    if three_js and os.path.isfile(three_js):
        with open(three_js, encoding="utf-8") as f:
            page = _HTML.replace("__THREE__", f.read())
    else:
        page = _HTML.replace("<script>__THREE__</script>",
                             '<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js"></script>')
    info = "%d 实体 · %d 三角面 · 外形 %s mm" % (
        len(payload["parts"]), payload["triangles"],
        "×".join("%.0f" % x for x in payload["size"]))
    page = page.replace("__TITLE__", _html.escape(title)).replace("__INFO__", info)
    page = page.replace("__PAYLOAD__", json.dumps(payload, separators=(",", ":")))
    os.makedirs(os.path.dirname(os.path.abspath(out_html)), exist_ok=True)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(page)
    return {"ok": True, "status": "ok", "html": os.path.abspath(out_html),
            "html_bytes": os.path.getsize(out_html), "payload": {k: v for k, v in payload.items() if k != "parts"},
            "text": "生成自包含交互 HTML：%d 实体 / %d 三角面 / %.0f KB" % (
                len(payload["parts"]), payload["triangles"], os.path.getsize(out_html) / 1024.0)}


def find_browser():
    for c in EDGE_CANDIDATES:
        if os.path.isfile(c):
            return c
    return shutil.which("msedge") or shutil.which("chrome")


def render_views(html_path, out_dir, views=("iso", "front", "right", "top", "rear"),
                 size="1200,1200", browser=None):
    browser = browser or find_browser()
    if not browser:
        return {"ok": False, "status": "failed", "text": "未找到 Edge/Chrome 无头浏览器"}
    import tempfile
    from urllib.parse import quote
    os.makedirs(out_dir, exist_ok=True)
    url_base = quote("file:///" + os.path.abspath(html_path).replace("\\", "/"), safe="/:")
    # Edge 命令行对非 ASCII 输出路径敏感：先落纯 ASCII 临时目录，再由 Python 搬回目标路径
    tmp = tempfile.mkdtemp(prefix="oss_prev_")
    shots = []
    for v in views:
        out_tmp = os.path.join(tmp, v + ".png")
        out = os.path.join(out_dir, v + ".png")
        cmd = [browser, "--headless=new", "--disable-gpu", "--enable-unsafe-swiftshader",
               "--use-angle=swiftshader", "--hide-scrollbars", "--window-size=" + size,
               "--virtual-time-budget=8000", "--screenshot=" + out_tmp,
               url_base + "?view=" + v + "&clean=1"]
        with open(os.devnull, "w") as devnull:
            subprocess.run(cmd, stdout=devnull, stderr=devnull, timeout=90)
        if os.path.isfile(out_tmp) and os.path.getsize(out_tmp) > 1000:
            shutil.move(out_tmp, out)
            shots.append({"view": v, "path": out, "bytes": os.path.getsize(out)})
    return {"ok": bool(shots), "status": "ok" if shots else "failed", "shots": shots,
            "text": "无头浏览器导出 %d/%d 个视角 PNG" % (len(shots), len(views))}


def preview(glb_path, out_html, out_dir=None, shots=True, views=("iso", "front", "right", "top", "rear")):
    r = html_from_glb(glb_path, out_html)
    if not r["ok"]:
        return r
    if shots:
        r["views"] = render_views(out_html, out_dir or os.path.join(
            os.path.dirname(os.path.abspath(out_html)), "views"), views=views)
    return r


if __name__ == "__main__":
    import sys
    print(json.dumps(preview(sys.argv[1], sys.argv[2]), ensure_ascii=False, indent=2))
