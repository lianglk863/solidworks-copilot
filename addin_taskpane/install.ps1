# 一键安装：编译 -> 注册 -> 校验（右键「使用 PowerShell 运行」即可，会自动申请管理员权限）
# 用法：
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -SwApiDir "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist"
#   加 -NoStart 则不自动拉起 server.py（你自己另外开窗口跑）
param(
  [string]$SwApiDir = "",
  [switch]$NoStart
)
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path

# ---------- 1. 提权 ----------
$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host "[i] 需要管理员权限，正在弹出授权窗口..."
  $args2 = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"")
  if ($SwApiDir -ne "") { $args2 += @("-SwApiDir", "`"$SwApiDir`"") }
  if ($NoStart) { $args2 += "-NoStart" }
  try {
    Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $args2 | Out-Null
  } catch {
    Write-Host "[x] 提权被取消：请右键 PowerShell -> 以管理员身份运行，再执行 .\install.ps1"
  }
  exit
}

# ---------- 2. 环境预检 ----------
Write-Host "========== 1/4 环境预检 =========="
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
  Write-Host "[x] 找不到 .NET Framework 4.x csc.exe：$csc"
  exit 1
}
Write-Host "[OK] csc.exe 存在"

# SolidWorks 装在哪（只用于提示；Interop 由 build.ps1 自己找）
$swExe = @(
  "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($swExe) { Write-Host "[OK] 找到 SolidWorks：$swExe" }
else { Write-Host "[!] 默认路径没找到 SLDWORKS.exe（装在别处不影响编译，但后面重启要自己找）" }

# ---------- 3. 编译 ----------
Write-Host ""
Write-Host "========== 2/4 编译 =========="
if ($SwApiDir -ne "") {
  & (Join-Path $here "build.ps1") -SwApiDir $SwApiDir
} else {
  & (Join-Path $here "build.ps1")
}
if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $here "bin\SwCopilotAddin.dll"))) {
  Write-Host "[x] 编译失败：看上面第一条红字。最常见是 Interop 路径，用 -SwApiDir 指定 api\redist 目录。"
  exit 1
}

# ---------- 4. 注册 ----------
Write-Host ""
Write-Host "========== 3/4 注册 =========="
& (Join-Path $here "register.ps1")

# ---------- 5. 校验 ----------
Write-Host ""
Write-Host "========== 4/4 校验 =========="
$dll = Join-Path $here "bin\SwCopilotAddin.dll"
$bmp = Join-Path $here "bin\SwCopilotAddin.bmp"
$guid = "{B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45}"

if (Test-Path $dll) { Write-Host "[OK] DLL: $dll" } else { Write-Host "[x] 缺少 $dll" }
if (Test-Path $bmp) { Write-Host "[OK] 图标: $bmp" } else { Write-Host "[x] 缺少 $bmp" }
if (Test-Path "HKLM:\SOFTWARE\SolidWorks\AddIns\$guid") {
  $v = Get-ItemProperty "HKLM:\SOFTWARE\SolidWorks\AddIns\$guid"
  Write-Host "[OK] HKLM 插件项: Title=$($v.Title)"
} else { Write-Host "[x] 注册表缺 HKLM:\SOFTWARE\SolidWorks\AddIns\$guid —— RegAsm 失败，请把上面红字发我" }
if (Test-Path "HKCU:\Software\SolidWorks\AddInsStartup\$guid") {
  Write-Host "[OK] HKCU 启动项: 随 SW 自动加载"
} else { Write-Host "[x] 注册表缺 HKCU:\Software\SolidWorks\AddInsStartup\$guid" }
if (Test-Path "HKLM:\SOFTWARE\Classes\CLSID\$guid\InprocServer32") {
  Write-Host "[OK] COM 类已注册（CLSID\InprocServer32）"
} else { Write-Host "[!] 没看到 CLSID 项：RegAsm /codebase 可能没成功" }

# ---------- 6. 起服务 ----------
Write-Host ""
$portUp = $false
try {
  $r = Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/state" -UseBasicParsing -TimeoutSec 2
  if ($r.StatusCode -eq 200) { $portUp = $true }
} catch { }
if ($portUp) {
  Write-Host "[OK] 面板服务已在 127.0.0.1:8765 运行"
} elseif ($NoStart) {
  Write-Host "[i] 面板服务未启动（-NoStart 已指定），稍后自己执行：python server.py"
} else {
  $srvRoot = Split-Path -Parent $here
  if (Test-Path (Join-Path $srvRoot "server.py")) {
    Write-Host "[i] 启动面板服务（新窗口）..."
    try {
      Start-Process -FilePath "python" -ArgumentList "server.py" -WorkingDirectory $srvRoot | Out-Null
      Start-Sleep -Seconds 2
      try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/state" -UseBasicParsing -TimeoutSec 2
        Write-Host "[OK] 服务已就绪: http://127.0.0.1:8765"
      } catch {
        Write-Host "[!] 服务没起来：手动执行  cd `"$srvRoot`" 然后  python server.py"
      }
    } catch {
      Write-Host "[!] 启动 python 失败（可能没装 python 或没进 PATH）。手动执行：cd `"$srvRoot`" && python server.py"
    }
  } else {
    Write-Host "[!] 没找到 $(Join-Path $srvRoot 'server.py')"
  }
}

Write-Host ""
Write-Host "========== 接下来（手动） =========="
Write-Host "  1) 关掉正在运行的 SolidWorks 2025（彻底退出，不是只关文档）"
Write-Host "  2) 重新打开 SolidWorks 2025"
Write-Host "  3) 工具 -> 插件 -> 找到「SolidWorks Copilot」勾选 -> 确定"
Write-Host "  4) 右侧任务窗格出现「Copilot 建议卡」标签，点开"
Write-Host ""
Read-Host "按回车关闭"
