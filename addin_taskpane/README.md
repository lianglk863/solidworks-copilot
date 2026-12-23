# SolidWorks TaskPane 加载项 · 实现说明与部署步骤

**做什么**：在 SolidWorks 2025 右侧任务窗格里嵌一个面板（顶部工具条「刷新 / 浏览器打开」+ WebBrowser 控件，指向 `http://127.0.0.1:8765/ie`）。
**不做什么**：加载项**不直接碰模型**；只读状态、建议卡、白名单写操作全部走已有的 `server.py`（确认 + 审计 + 撤销不变）。

```
SolidWorks 2025
 └─ SwCopilotAddin.dll (C# Add-in, .NET Framework 4.8)
     └─ TaskPane: PaneHost(UserControl) → WebBrowser → http://127.0.0.1:8765/ie
                                                     └─ /api/state  /api/card  /api/apply
```

## 文件

| 文件 | 作用 |
|---|---|
| `SwCopilotAddin.cs` | 加载项源码：`ISwAddin` 实现 + 注册表回调 + `PaneHost`（WebBrowser 宿主） |
| `SwCopilotAddin.bmp` | 16×16 任务窗格图标 |
| `build.ps1` | 用 .NET Framework 自带 `csc.exe` 编译（**不需要 Visual Studio**） |
| `register.ps1` | `RegAsm` 注册（需管理员）+ 校验注册表键 |
| `install.ps1` | **一键装**：自动提权 → 编译 → 注册 → 校验注册表 → 起 `server.py` |
| `unregister.ps1` | 反注册 + 清理注册表 |

## 最快：一条命令（自动提权）

在 `addin_taskpane` 目录打开 PowerShell，执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

它会自动弹 UAC 提权，然后依次做：环境预检 → 编译 → 注册 → 校验 4 个注册表键 → 如果没有服务就新开窗口起 `python server.py`。最后只差你手动的两步：**彻底退出并重开 SolidWorks 2025 → 工具→插件 勾选 SolidWorks Copilot**。
找不到 Interop 时加参数：`.\install.ps1 -SwApiDir "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist"`；不想自动起服务加 `-NoStart`。

下面是分步说明（出问题时按步骤单独跑更好定位）。

## 三步安装（分步版）

### 0. 前提
- Windows 10/11 x64，SolidWorks 2025 已装（装过就有 Interop DLL）。
- 已装 64 位 Python，且 `solidworks-copilot` 根目录的 `python server.py` 能跑起来（可先用 `--mock` 验）。
- 关掉正在运行的 SolidWorks。

### 1. 编译（普通权限即可）
```powershell
cd D:\你的路径\solidworks-copilot\addin_taskpane
powershell -ExecutionPolicy Bypass -File .\build.ps1
```
- 脚本会在 `SolidWorks 安装目录\api\redist` 找 `SolidWorks.Interop.sldworks.dll` 与 `swpublished.dll`；找不到就手动指定：
  ```powershell
  .\build.ps1 -SwApiDir "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist"
  ```
- 成功输出：`bin\SwCopilotAddin.dll` + `bin\SwCopilotAddin.bmp`。
- 用 `/link` 方式嵌入 Interop 类型，**运行时不需要**再带 Interop DLL。

### 2. 注册（**管理员** PowerShell）
```powershell
cd D:\你的路径\solidworks-copilot\addin_taskpane
.\register.ps1
```
- 实际执行 `Framework64\v4.0.30319\RegAsm.exe bin\SwCopilotAddin.dll /codebase`。
- 出现 `RA0000` 警告（未强签名）属正常；关键在于输出的 `[OK] 已写入 HKLM:\SOFTWARE\SolidWorks\AddIns\{...}`。
- 注册时会顺带写入（都在 `ComRegisterFunction` 里）：
  - `HKLM\SOFTWARE\SolidWorks\AddIns\{GUID}`：Title / Description（插件列表显示）
  - `HKCU\Software\SolidWorks\AddInsStartup\{GUID}` = 1（随 SW 启动）
  - `HKCU\...\FeatureControl\FEATURE_BROWSER_EMULATION\SLDWORKS.exe` = 11001（让 WebBrowser 走 IE11 模式）

### 3. 启用 + 打开面板
1. 先启动面板服务：`cd solidworks-copilot` → `python server.py`（黑窗别关）。
2. 启动 SolidWorks 2025 → **工具 → 插件** → 勾选 **SolidWorks Copilot** → 确定。
3. 右侧任务窗格竖条里出现新图标 **「Copilot 建议卡」**，点一下展开。
4. 若面板显示“本地服务还没启动”：先起 `server.py` 再点面板左上角 **刷新**。

> 之后每次开 SW，加载项自动加载；任务窗格标签需要手点一下展开（SW 不会自动展开第三方任务窗格）。

---

## 面板行为（与浏览器版差异）

- TaskPane 里是 .NET `WebBrowser`（IE11 内核）→ 页面走 **`/ie`**（`panel/ie.html`），纯 ES5 + 无 CSS 变量，功能与 `/` 版一致：状态、建议卡、采纳按钮（含确认弹窗）、撤销。
- 没有「复制给 AI」按钮（IE 剪贴板受限）；需要的话点「浏览器打开」用 Chrome 版 `/`。
- WebBrowser 的 IE11 模拟模式是注册时写注册表的，**注册后重启 SolidWorks 才生效**。

---

## 排错

| 现象 | 处理 |
|---|---|
| `build.ps1` 说找不到 csc.exe | 确认系统有 `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`；Win10/11 自带 .NET 4.8 |
| 编译报 `DisplayWindowFromHandlex64` / `CreateTaskpaneView2` 不存在 | Interop DLL 太旧或不是 SW2025 的：用 `-SwApiDir` 指向 SW2025 的 `api\redist` |
| 插件列表里没有 SolidWorks Copilot | 确认 `register.ps1` 输出了 `[OK] 已写入 HKLM...`；RegAsm 要用 64 位（脚本已指定 Framework64）；重启 SW |
| 勾了插件但右侧没图标 | 看 SW 有无弹窗报错；确认 `bin\SwCopilotAddin.bmp` 存在；确认「工具→插件」真的勾上并点了确定 |
| 面板空白 / 只有标题 | 1) 先 `python server.py`；2) 点面板「刷新」；3) 确认 `http://127.0.0.1:8765/ie` 在浏览器能打开 |
| 面板乱码或布局散 | WebBrowser 没走 IE11 模式：确认注册表 `FEATURE_BROWSER_EMULATION\SLDWORKS.exe`=11001，重启 SW；仍不行就点「浏览器打开」 |
| 加载项导致 SW 启动报错 | 管理员跑 `.\unregister.ps1` 回退；加载项自身异常都有 try/catch，正常不影响 SW |
| 卸载 | 管理员 PowerShell 跑 `.\unregister.ps1`，删 `bin` 目录即可 |

---

## 与「Chrome 置顶小窗」怎么取舍

| | 置顶小窗 | 原生 TaskPane |
|---|---|---|
| 安装 | 双击 `start_sidebar.bat` | 编译 + RegAsm（约 5 分钟，按本文） |
| 外观 | 独立窗口，需要 PowerToys 置顶 | 嵌在 SW 右侧，不占桌面、无需置顶 |
| 页面 | `/`（现代版，可复制给 AI） | `/ie`（IE 兼容版） |
| 风险 | 无 | 改注册表 / 需管理员；卸载可回退 |

建议：**两个都留着**。日常用 TaskPane 嵌在 SW 里；想看现代版/复制给 AI 时点 TaskPane 顶部的「浏览器打开」。
