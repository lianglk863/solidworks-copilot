# C 路线：真实 CAD-Recode 部署接入说明（GPU / 权重 / 隔离 / 翻译器）

日期：2026-12-27｜版本：3.9.0（V3.12.0 补测，见下）｜适用项目：`solidworks-copilot`

> **2026-12-27 后续（V3.12.0）已在本机 GPU 实测**：本机带 RTX 2080 8GB，已本地起 `server.py` 真跑 `filapro/cad-recode-v1.5`（权重 `hf-mirror` 下载，SHA256 `6fe6acab…a05d6c` 与 HF 一致）+ Qwen2-1.5B tokenizer。5 个基准样本：`is_neural_inference=true`（5/5 自报）、**`translate_hit_rate=0.0`（0/5）**、`sandbox_rescue_rate=0.0`——4 条有效源码（语法均 ok）全是 `Workplane('ZX'/'XY').sketch().segment().arc()…extrude()` 草图链，被翻译器拒（`AST_TOO_LARGE`×2 / `UNSUPPORTED_CADQUERY`×2），1 条 768 token 截断（502 `EMPTY_OUTPUT`）。同轮修 3 处契约：`measure_hit_rate.py` 请求体改 `{model, observation:{points}}`、`server.py` 502 带 `is_neural_inference=true`/`device`/`elapsed_s`、`extract_model_class.py` 过滤 demo import。详见 `V3.12.0_真实GPU推理实测报告.md`；下文第五节「未实测」第 1、3 条已被该轮覆盖。

---

## 一、先说结论

1. **C 路线是「模型来源」，不是整套方案**。CAD-Recode（ICCV 2025，`filaPro/cad-recode`）解决的是「点云 → CadQuery Python 源码」这一段，**不产出**可编辑特征树、独立验收证据，也不认车间照片（它吃的是点云，不是图片）。
2. **本机跑不了真模型，原因已实测**：`torch 2.14.1+cpu`、`cuda=False`；`cadquery-ocp` 要求 **7.7.2**，本机是 OCP **8.0.1** 冲突；权重 `filapro/cad-recode-v1.5`（3.08 GB，CC-BY-NC-4.0）未缓存。这些事实不因文档而改变，所以本次**不谎报真机推理**。
3. **本次已交付并实测的是「部署套件 + 安全接线」**：
   - GPU 侧：`tools/cadrecode/`（Dockerfile、HTTP 推理服务 `server.py`、模型类抽取脚本、Colab 笔记本、`set_backend.py` 改配置带备份）；
   - 本机侧：`pipeline/cadquery_translator.py`（**纯 AST 白名单翻译**，把 CadQuery 源码翻译成 `cadcmd/1` 的 `generic_csg` 程序，**绝不执行**模型给的 Python）；
   - 接线：`gen_adapter` 的 HTTP 后端新增 `cadquery_code` 返回形态 → 自动翻译 → 不合格返回 `UPSTREAM_TRANSLATE_FAILED` → 合格进原有四段式门禁（OCP 内核 → 独立 STEP 复测 → 视觉判官 → 人工确认）。
4. **真模型推理仍需外部 GPU 跑一次**。免费渠道能覆盖（见第五节），推荐 **魔搭 ModelScope 免费 A10 24G（36h）**，备选 Colab 免费 T4 / 百度 AI Studio V100。跑完把地址写进 `config/neural_backends.json` 即可，无需改代码。

---

## 二、CAD-Recode 到底怎么工作（按官方 README / Dockerfile / demo.ipynb 核实）

| 项目 | 实测/官方事实 |
|---|---|
| 仓库 | `github.com/filaPro/cad-recode`（代码与权重许可均为 **CC-BY-NC-4.0，非商用**） |
| 权重 | `filapro/cad-recode-v1.5`，`model.safetensors` 3,087,786,824 B（BF16 1.54B 参数 → 约 3.1 GB），基座 Qwen2-1.5B |
| 输出 | 一段 **CadQuery Python 源码**（变量 `r` 为 Workplane；官方 demo 用 `exec(py)` 后 `r.val()` 导出 STEP/STL） |
| 输入 | **256×3 点云**（先曲面采样 8192 点，Farthest Point Sampling 取 256 点，缩放到边长 2、中心原点，即 [-1,1]³）。**不是照片！** |
| 编码 | `FourierPointEncoder`：3 维点 + 8 个频率的 sin/cos → 51 维 → 线性投影到 hidden；256 个点 token 替换 `attention_mask=-1` 的占位位置 |
| 推理 | `model.generate(max_new_tokens=768)` 贪心解码；官方 Dockerfile 基于 `pytorch/pytorch:2.5.1-cuda12.4-cudnn9-devel`，锁 `cadquery-ocp==7.7.2` |
| 硬件 | 1.5B 模型推理，**T4 16GB / A10 24G 足够**（权重 ~3GB + KV 很小，预计 5–7 GB 显存）；CPU 也能跑但每次生成慢很多；不需要训练 |

**关键缺口（必须先说清）**：从「车间手机拍几张照」到 CAD-Recode 需要的「256×3 点云」还差一步——多视图三维重建（VGGT / 摄影测量 / 扫描仪）。也就是说完整链路是：

```
现场照片(多视角) → [VGGT / SfM 点云] → 归一化 256×3 点云 → [CAD-Recode GPU 推理]
→ CadQuery 源码(不可信文本) → [本机 AST 翻译器] → cadcmd/1 generic_csg
→ OCP 内核校验 → 独立 STEP 复测 → 视觉判官 → 人工确认
```

CAD-Recode 训练数据是**程序化干净 CAD 点云**（DeepCAD/Fusion360/CC3D 基准），对车间随手拍 + 重建噪声的迁移未经验证；命令序列本身也有失效率（同类 VGGT-CAD 论文 VideoCAD 上 IR=0.3020）。所以 C 路线只能当「候选提议器」，不能跳门禁。

---

## 三、GPU / 权重 / 隔离环境，分别怎么解决

### 3.1 GPU：用免费云端（推荐顺序）

| 平台 | 免费额度（2026-12 公开信息，以官网实时为准） | 适合度 | 坑 |
|---|---|---|---|
| **魔搭 ModelScope Notebook** | 新用户 **36h 免费 GPU（A10 24G 级）** + 长期免费 CPU；AMD×魔搭活动另有 100h（192G 显存，截止 12-31，需实名） | ★★★★★ 国内直连、A10 24G 足够 | 仅 `/mnt/workspace` 持久；闲置约 1h 自动停；单次上限约 4h；需绑阿里云中国站实名 |
| 百度 AI Studio | 每日送算力点，V100 32G | ★★★★ | 默认飞桨环境，PyTorch 手装 |
| Google Colab 免费 | T4 16G，单次 ≤12h，配额滚动 | ★★★ | 需网络条件；年底排队；不适合长稳服务 |
| Kaggle Notebooks | T4×2，约 30h/周 | ★★★ | 年底排队严重，交互会话可能等数小时 |
| HF ZeroGPU（官方 Space `filapro/cad-recode`） | 官方演示空间 | ★★ 只适合网页试 | 不方便当稳定 API 接本机 |
| AutoDL / 恒源云（付费兜底） | 4090 约 ¥2/h、3090 ¥0.9–1.3/h，注册送额度 | ★★★★ 稳定 | 按量计费，跑完关机 |

**选定建议**：先在魔搭开 **CPU 免费环境**把仓库/依赖/服务脚本准备好（不烧 GPU 时长），切 GPU 后下载权重（3.1 GB）→ 起服务 → 本地跑完一轮验证 → **立刻关机**。单轮验证 GPU 用时预计 10 分钟内，36h 额度绰绰有余。
**合规提醒**：免费公共实例不要上传客户现场照片/图纸；权重 CC-BY-NC-4.0 **仅可研究/评估，不可商用**。

### 3.2 权重与依赖（隔离环境，绝不能装进主环境）

- 主环境（本项目）：Python 3.13 + OCP **8.0.1** + build123d 0.13；
- CAD-Recode 官方要求：`cadquery-ocp==7.7.2` + CadQuery 指定 commit `e99a15d` + `transformers==4.47.1` + `tokenizers==0.21.0` + `pytorch 2.5.1 + cuda12.4`；
- 结论：**必须隔离**（Docker 或云端独立实例），**不要** `pip install` 到本机环境，否则会把 OCP/trimesh/transformers 版本冲掉。

已提供的隔离资产 `tools/cadrecode/`：

| 文件 | 作用 |
|---|---|
| `Dockerfile` | 基于官方 `pytorch/pytorch:2.5.1-cuda12.4-cudnn9-devel`，锁 `cadquery-ocp==7.7.2` + CadQuery 官方 commit + transformers 4.47.1，暴露 8091 |
| `extract_model_class.py` | 部署时从克隆的官方 `demo.ipynb` 抽取 `FourierPointEncoder` / `CADRecode` 类（本仓库**不内嵌**官方源码，跟随上游） |
| `server.py` | 标准库 HTTP 服务：`GET /health`、`POST /infer`；只返回 `cadquery_code` 文本 + 语法体检，**绝不在服务端 exec** |
| `colab_cadrecode.ipynb` | Colab / 魔搭 Jupyter 通用 5 步：切 GPU → 克隆+装依赖 → 抽类 → 起服务 → cloudflared 隧道 |
| `set_backend.py` | 把公网地址写入 `config/neural_backends.json`，写前自动备份到 `config/backups/` |

**Docker 启动示例（有自己 GPU 的机器）**：

```bash
cd tools/cadrecode
docker build -t cadrecode-svc .
docker run --gpus all -p 8091:8091 -v cadrecode_hf:/cache/huggingface cadrecode-svc
# 另开终端看状态
curl http://127.0.0.1:8091/health
```

**服务端安全边界**：GPU 机只做「点云进、源码文本出」；不执行生成代码、不挂 Docker socket、不暴露除 8091 外端口。cloudflared 临时隧道用完即关。

### 3.3 翻译器：CadQuery 源码 → `cadcmd/1`（本机，零信任）

`pipeline/cadquery_translator.py` 的设计：

- 只用 `ast.parse` 读语法树，**不 compile、不 exec、不 import 输入代码**；
- 白名单：`import cadquery as cq`、单根 `cq.Workplane("XY"[, origin=(x,y,z)])` 链上的
  `box / cylinder / circle(r).extrude(h) / rect(w,h).extrude(h)` 与 `cut / union / add`；
  参数只能是数字或数字算术表达式（如 `196/2`）；
- 输出：`{"schema":"cadcmd/1","template":"generic_csg","commands":[BUILD_TEMPLATE, ADD_BOX, CUT_CYL, ...]}`，随后走原有 `validate_program` + OCP 编译 + 磁盘 STEP 复检；
- **白名单外一律 fail-closed**：`UNSUPPORTED_CADQUERY` + 行号 + 原因（已实测拒绝 10 类：`import os`、循环/函数、`fillet`、`faces/cutThruAll`、双独立根、非字面量参数、YZ 平面、空串、超长、超深嵌套）。

**翻译不了怎么办（如实说明）**：CAD-Recode 在 DeepCAD 风格数据上会输出草图、约束、圆角等，白名单覆盖不了全部。两条合规出路：

1. **隔离沙箱执行 CadQuery 导出 STEP**（可另建一个 Docker 服务，非 root、禁网、只读挂载、`timeout 30s`、内存限制，只回传 STEP 文件）→ STEP 作为「外部 STEP 候选」进同一套内核/视觉/人工门禁，但**不可参数化编辑**；
2. 交人工在 FreeCAD/CadQuery 环境复核改写成受控程序。

> 原则不变：宁可不接，也不在本机 `exec` 模型输出。

---

## 四、接入步骤（做完这 6 步，整条链路就通了）

1. **云端起服务**：打开 `tools/cadrecode/colab_cadrecode.ipynb`（魔搭 Notebook 同样适用），把 `server.py`、`extract_model_class.py` 上传到 `/content`（或魔搭 workspace），按顺序执行；首次加载 + 下载权重约 2–4 分钟。
2. **拿公网地址**：notebook 第 4 步输出 `https://xxxx.trycloudflare.com`，推理地址为 `https://xxxx.trycloudflare.com/infer`。
3. **本机写配置（自动备份）**：
   ```bash
   python tools/cadrecode/set_backend.py --endpoint https://xxxx.trycloudflare.com/infer
   ```
   生成条目：`{"model":"cad_recode","endpoint":".../infer","enabled":true,"allow_upstream":true,"backend_kind":"http_cadquery_v1.5","timeout_s":180}`。
4. **健康检查**：浏览器/curl 打开 `https://xxxx.trycloudflare.com/health`，看到 `"loaded": true` 再继续；`"loaded": false` 时看 `error`（多为显存不足/权重未下完/flash-attn 缺失，server 会自动退回普通注意力）。
5. **本机端到端验证**（需要 256×3 点云 JSON；没有就从 DeepCAD/官方数据集取一份，或先用合成点云测通服务）：
   ```python
   from pipeline import gen_adapter
   r = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True,
                                         observation={"points": points_256x3})
   print(r["ok"], r.get("code"), r.get("program_source"), r["backend"].get("translation"))
   ```
   成功标志：`program_source == "cadquery_translated"`，`program.template == "generic_csg"`；再把它丢进 `gated_pipeline`（`upstream_model="cad_recode", allow_upstream=True`）完成内核→STEP 复测→视觉判官→人工确认。
6. **用完停实例**：释放 GPU（尤其 Colab/魔搭/按量平台），关闭隧道。

**HTTP 契约（`server.py`）**

- `POST /infer`：`{"model":"cad_recode","observation":{"points":[[x,y,z] × 256]}}`（`points` 也可以是 JSON 文件路径）
- 成功：`{"ok":true,"cadquery_code":"...","syntax":{"ok":true},"backend_kind":"cad_recode_v1.5_cuda","is_neural_inference":true,"device":"cuda"}`
- 失败：`400 BAD_POINTS`（数量/维度/非数值/超出 [-1,1]）、`503 MODEL_NOT_LOADED`、`500 INFER_FAILED`、`502 EMPTY_OUTPUT`
- `GET /health`：`{"ok","loaded","device","model_dir","load_seconds","error","recent":[...]}`

---

## 五、本次实测了什么、没实测什么

**已实测（离线、可复跑；`tests/test_v42_c_route.py` 4 项通过）**：

| 项目 | 结果 |
|---|---|
| 翻译器合法样例 | `box(100,60,10).cut(cylinder(8,30)).union(box(20,20,10))` → `ADD_BOX→CUT_CYL→ADD_BOX`；OCP 编译体积 **61989.4 mm³**，与解析值 100×60×10 − π·8²·10 + 20×20×10 一致（|<2 mm³|）；磁盘 STEP 复检有效；`executed_python=false` |
| 翻译器拒绝面 | 10 类白名单外输入全部 `rejected`；带 `open(...).write` 的恶意源码被拒且未产生文件；超深嵌套 `AST_TOO_DEEP` |
| HTTP 后端接线（契约桩） | 返回 `cadquery_code` → `program_source=cadquery_translated`、`is_neural_inference=true`（服务端自报）、可编译；白名单外 → `UPSTREAM_TRANSLATE_FAILED`；`import os` 源码 → 翻译阶段即拒（不执行） |
| GPU 服务契约 | `validate_points`（256×3/越界/非数值/NaN 拒绝）、`extract_code`、`syntax_check`、`/health` 在本机无 torch 时如实返回 `loaded=false`；`/infer` 坏点云 400 |
| 部署资产 | Dockerfile 锁 `cadquery-ocp==7.7.2`+CUDA12.4 镜像；Colab 笔记本 5 单元；`extract_model_class` 对合成 notebook 抽取成功；`set_backend` 写前备份、disable 保留 endpoint |

**未实测（诚实登记）**：

1. **真 CAD-Recode 权重 GPU 推理**：本机无 CUDA、无权重（3.08 GB）、OCP 版本冲突 → 未跑；`/infer` 真实输出尚未验证，须按第四节在免费 GPU 上补一轮。
2. **照片 → 点云** 的多视图重建（VGGT/SfM）未接入本链路；当前 observation 需调用方给点云。
3. 真实模型输出对翻译器白名单的**命中率**未知（需 GPU 跑 20–50 个样本统计 `UNSUPPORTED_CADQUERY` 比例）；因此暂定能力等级 `pilot`，不写成 `verified`。
4. 商用合规未解决：代码/权重/数据集均 CC-BY-NC-4.0，商用须换权重或重训。

---

## 六、边界（不因接线完成而扩大承诺）

即便 C 路线全通，**也不承诺「凭几张无标尺现场照自动出可投产工业 CAD」**——这是物理条件与 SOTA 的共同上限（尺度缺失、遮挡、干净重渲染训练域与车间噪声的域差、命令失效率）。补齐后的准确目标是：**AI 出候选 → 几何内核校验 → 独立视觉判官打分 → 人工确认**，每一步留数值证据、可审计、可回溯；最终放行权在人。
