# -*- coding: utf-8 -*-
"""从官方 demo.ipynb 中抽取 CADRecode / FourierPointEncoder 类定义到独立模块。

官方仓库（filaPro/cad-recode）代码与权重为 CC-BY-NC-4.0（非商用）；本脚本不内嵌
其源码，只在部署时从本地克隆的 demo.ipynb 抽取，便于跟随上游更新。
用法：python extract_model_class.py <demo.ipynb> <out.py>
"""
import json
import sys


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
    header = ("# Auto-extracted from filaPro/cad-recode demo.ipynb\n"
              "# License: CC-BY-NC-4.0 (non-commercial) - research/evaluation use only.\n")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(header + joined + "\n")
    return {"out": out_path, "bytes": len(header) + len(joined) + 1, "chunks": len(chunks)}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(extract(sys.argv[1], sys.argv[2]))
