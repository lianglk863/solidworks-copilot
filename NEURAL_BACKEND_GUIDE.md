# 神经模型怎么添加、怎么使用（V3.8.0 接线指南）

结论先行：神经模型**不是改几行配置就能直接出图**。正确做法是把它作为「候选提议器」挂在 `gen_adapter` 后端，输出受控 `cadcmd/1` 命令序列，然后必须走完四段式门禁（几何内核 → 视觉判官 → 人工确认）。下面给出三种接线方式、真模型部署条件与可直接复制的命令。

---

## 1. 先确认当前状态

```bash
cd "D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot"
"/c/Users/zhang/.workbuddy/binaries/python/envs/default/Scripts/python" -c "
from pipeline import gen_adapter
import json
print(json.dumps(gen_adapter.upstream_catalog()['providers'], ensure_ascii=False, indent=2))
"
```

本机实测结果：`cuda=False`、`CadQuery/OCP` 冲突（`OCP 8.0.1` vs CAD-Recode 要求 `cadquery-ocp==7.7.2`）、权重未缓存 → 所有官方模型 `ready=false`，默认 `UPSTREAM_UNAVAILABLE`。这是诚实结论，不是配置错误。

### 1.1 已接入状态（2026-12-27，B 方式已启用）

- `config/neural_backends.json` 已按模板生成并启用：`cad_recode → http://127.0.0.1:8090/infer`（`enabled=true`，`allow_upstream=true`）。
- 示例骨架常驻启动命令（重启机器后执行一次）：
  ```bash
  cd "D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot"
  "/c/Users/zhang/.workbuddy/binaries/python/envs/default/Scripts/python" -u tools/neural_infer_server_example.py --port 8090
  ```
- 端到端实测脚本：`_run_v40_http_e2e.py`，结果 `_v40_verify/http_e2e.json`：`neural_cad_recode` 0.8053、`cand_00` 0.8034 全过四段门禁；人工确认前 `block`、四项清单 + operator 后 `allow`；`skip_gates` → `GATE_BYPASS_DENIED`；无标尺 → `block`。
- 后端标签由服务端自报：配置写 `http_json` 传输类型，服务端返回 `backend_kind=mock_probe` 时结果仍为 `is_neural_inference=False`、`inference_claim="mock_probe 接线自检（非神经推理）"`。
- 说明：示例骨架 `mock_propose()` 返回的是确定性标尺候选（`default_program` + `ADD_FRONT_DOOR`），**不是神经网络输出**；它跑通的是 B 通道与四段门禁，不构成神经推理证据。

---

## 2. 三种添加方式

### 方式 A：进程内 Python 函数（最快验证接线）

适合你已有一个返回 `cadcmd/1` 字典的推理函数。

```python
from pipeline import gen_adapter, gated_pipeline

def my_infer(observation):
    # 这里调用你的模型；必须返回 cadcmd/1 dict，禁止返回 Python 源码字符串
    from pipeline import cad_candidate
    prog = cad_candidate.default_program("drum_screen")
    return prog

gen_adapter.register_backend("cad_recode", my_infer,
                             backend_kind="python_callable",
                             note="本机自训/复现模型")
r = gen_adapter.propose_from_upstream("cad_recode", allow_upstream=True)
print(r["status"], r["validation"]["ok"])
```

### 方式 B：HTTP 推理服务 + 配置文件（推荐，智能体/MCP 也能用）

进程内函数只在当前 Python 进程有效；要让它对 `agent.dispatch`、`gated_pipeline`、MCP 工具都生效，用 HTTP 后端：

1. 启动示例骨架（**仅验证契约，非神经推理**）：
   ```bash
   cd "D:/deliverables/接收项目/2026-12-23/project/solidworks-copilot"
   "/c/Users/zhang/.workbuddy/binaries/python/envs/default/Scripts/python" tools/neural_infer_server_example.py --port 8090
   ```
2. 复制配置模板并启用：
   ```bash
   cp config/neural_backends.example.json config/neural_backends.json
   ```
   把 `enabled` 改为 `true`。也可用环境变量指向任意位置：`SW_AI_NEURAL_BACKEND_CONFIG=D:/.../my_backends.json`。
3. 验证接线状态与调用：
   ```bash
   "/c/Users/zhang/.workbuddy/binaries/python/envs/default/Scripts/python" -c "
   from pipeline import gen_adapter
   import json
   print(json.dumps(gen_adapter.provider_status(), ensure_ascii=False, indent=2))
   r = gen_adapter.propose_from_upstream('cad_recode', allow_upstream=True)
   print(r['status'], r['backend']['backend_kind'], r['is_neural_inference'], r['validation']['ok'])
   "
   ```
   示例骨架返回 `backend_kind=mock_probe`、`is_neural_inference=False`，不伪装成神经推理。

### 方式 C：部署真实神经模型（CAD-Recode 可复现路径）

开源事实（已从 `filaPro/cad-recode` 仓库核实）：
- 许可：代码/模型/数据集 `CC-BY-NC-4.0`，**仅限非商用**；商用要换可商用权重或自训。
- 权重：`https://huggingface.co/filapro/cad-recode-v1.5`（缓存目录 `~/.cache/huggingface/hub/models--filapro--cad-recode-v1.5`）。
- 官方环境：`pytorch/pytorch:2.5.1-cuda12.4-cudnn9-devel`、`cadquery-ocp==7.7.2`、CadQuery 固定 commit `e99a15df`、Open3D 固定 commit、PyTorch3D 固定 commit，推理入口 `demo.ipynb`。

推荐**隔离部署**，避免破坏本项目的 `OCP 8.0.1`：
1. 在有 NVIDIA GPU 的机器用上述 Docker 镜像跑 CAD-Recode，下载 `cad-recode-v1.5` 权重，按 `demo.ipynb` 把点云推理出 CadQuery Python 程序。
2. 写一个**受控翻译器**：解析 CadQuery 程序里的原语（Box / Cylinder / 布尔 / 参数），映射为 `cadcmd/1` 命令序列；**不要**把模型生成的 Python 源码字符串回传给本项目（会被 `UNSAFE_CODE_REJECTED` 拒绝）。
3. 把翻译结果按 HTTP 契约暴露为 `POST /infer`，返回 `{"program": <cadcmd/1 对象>}`；本项目配置指向该地址（`方式 B`）。
4. 车间手机随手拍 → 点云需要额外 SfM/深度估计（VGGT 或摄影测量），且必须先贴标尺定标；干净重渲染训练数据的域迁移未验证，这一步要有心理预期。

---

## 3. 模型输出契约：`cadcmd/1`

```json
{
  "schema": "cadcmd/1",
  "template": "drum_screen",
  "commands": [
    {"op": "PARAM", "name": "shell_len", "value": 860.0},
    {"op": "BUILD_TEMPLATE"},
    {"op": "ADD_FRONT_DOOR", "params": {"door_w": 559.0, "door_h": 1060.0}}
  ]
}
```

- 合法模板：`drum_screen` / `bracket_plate` / `box_flange` / `frame_weld`（见 `pipeline/oss_build.py` 的 `TEMPLATES` / `DEFAULTS`）。
- 合法命令：`PARAM`、`BUILD_TEMPLATE`、`ADD_BOX`、`CUT_BOX`、`ADD_CYL`、`CUT_CYL`、`ADD_FRONT_DOOR`。
- 数值范围：`0.1 ~ 50000.0 mm`；计数类参数 `0 ~ 1000`；最多 64 条命令。
- 校验失败不会直接崩溃：`execute_with_repair` 做有界修复（夹紧越界值、补 `BUILD_TEMPLATE`、丢弃坏命令），并记录 raw/repaired 失效率。

---

## 4. 怎么使用（进入四段门禁）

神经候选一旦通过 `validate_program`，会自动作为 `neural_<model>` 候选项进入 `gated_pipeline` 的第 2 段，与本地受控候选一起竞争：

```python
from pipeline import gated_pipeline
import json

spec = {
    "photo_path": r"C:/Users/zhang/.workbuddy/clipboard-images/clipboard-2026-12-26T07-02-36-943Z-142b626c.jpg",
    "reference_mm": 559.0, "reference_px": 550.0,
    "template": "drum_screen",
    "upstream_model": "cad_recode", "allow_upstream": True,
    "human_confirm": False, "verify_independent_step": True
}
tr = gated_pipeline.run(spec, out_dir="_v39_verify/neural_demo")
print(tr["stage1"]["neural_candidate_included"], tr["visual_gate"]["ranking"])
```

智能体工具入口（使用配置文件里的后端，无需传函数）：
```python
from pipeline import agent
agent.dispatch("upstream_catalog", {})          # 查看后端接线状态 providers
agent.dispatch("cad_candidate_propose", {"upstream_model": "cad_recode",
                                         "allow_upstream": True,
                                         "photo_path": "...", "reference_mm": 559.0, "reference_px": 550.0})
agent.dispatch("gated_pipeline", {"spec": {"upstream_model": "cad_recode", "allow_upstream": True}})
```

人工确认（前序三段全过才可盖章）：
```python
gated_pipeline.confirm_trace(
    tr["trace_path"], "工艺复核-张工",
    ["尺寸与标尺", "拓扑与特征", "材料与工艺", "干涉与安全"],
    note="复核标尺、冲孔筒与观察窗，同意放行")
```

---

## 5. 安全与门禁纪律
- `skip_gates` / `auto_release` 一律 `GATE_BYPASS_DENIED`，任何后端都不能自动出图。
- 拒绝执行模型输出的 Python 源码字符串（`UNSAFE_CODE_REJECTED`）。
- `mock_probe` 后端明确标注 `is_neural_inference=False`，不算神经推理证据。
- 无标尺强制「仅比例模型，待标定」并阻断绝对毫米；干净重渲染基准向车间手机照迁移标记为 `unverified`。
