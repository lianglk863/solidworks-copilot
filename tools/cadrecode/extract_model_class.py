# -*- coding: utf-8 -*-
"""从官方 demo.ipynb 中抽取 CADRecode / FourierPointEncoder 类定义到独立模块。

官方仓库（filaPro/cad-recode）代码与权重为 CC-BY-NC-4.0（非商用）；本脚本不内嵌
其源码，只在部署时从本地克隆的 demo.ipynb 抽取，便于跟随上游更新。
用法：python extract_model_class.py <demo.ipynb> <out.py>
"""
import json
import sys

# demo.ipynb 同一个单元格里还有可视化/评测用 import（open3d/trimesh/cadquery/pytorch3d 等），
# 推理服务只需要 torch + transformers；不过滤会让部署环境被迫安装一堆无关重依赖。
_DEMO_ONLY_IMPORTS = ("open3d", "trimesh", "skimage", "cadquery", "matplotlib",
                      "scipy", "pytorch3d", "numpy")


def _strip_demo_imports(src):
    """删掉 demo 专用的顶层 import 行；模型类自身依赖的 torch/transformers 保留。"""
    out, dropped = [], 0
    for ln in src.splitlines():
        st = ln.strip()
        if st.startswith("import ") or st.startswith("from "):
            mod = st.split()[1].split(".")[0]
            if mod in _DEMO_ONLY_IMPORTS:
                dropped += 1
                continue
        out.append(ln)
    return "\n".join(out), dropped


def extract(notebook_path, out_path):
    with open(notebook_path, "r", encoding="utf-8") as f:
        nb = json.load(f)
    chunks = []
    need = ("class FourierPointEncoder", "class CADRecode")
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        src = "".join(cell.get("source") or [])
        if any(k in src for k in need):
            chunks.append(src)
    joined = "\n\n".join(chunks)
    missing = [k for k in need if k not in joined]
    if missing:
        raise SystemExit("demo.ipynb 中未找到类定义：%s" % ", ".join(missing))
    joined, dropped = _strip_demo_imports(joined)
    header = ("# Auto-extracted from filaPro/cad-recode demo.ipynb\n"
              "# License: CC-BY-NC-4.0 (non-commercial) - research/evaluation use only.\n")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(header + joined + "\n")
    return {"out": out_path, "bytes": len(header) + len(joined) + 1, "chunks": len(chunks),
            "dropped_imports": dropped}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(extract(sys.argv[1], sys.argv[2]))
