# 注册 SolidWorks Copilot 加载项（必须以管理员身份运行 PowerShell）
$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host "[x] 需要管理员权限：关闭本窗口，右键 PowerShell →「以管理员身份运行」，再执行："
  Write-Host "    cd `"$((Split-Path -Parent $MyInvocation.MyCommand.Path))`" ; .\register.ps1"
  exit 1
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dll  = Join-Path $here "bin\SwCopilotAddin.dll"
if (-not (Test-Path $dll)) { Write-Host "[x] 还没编译：先运行 .\build.ps1"; exit 1 }
if (-not (Test-Path (Join-Path $here "bin\SwCopilotAddin.bmp"))) {
  Copy-Item (Join-Path $here "SwCopilotAddin.bmp") (Join-Path $here "bin\SwCopilotAddin.bmp") -Force
}

$regasm = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\RegAsm.exe"
Write-Host "[i] RegAsm 注册中..."
& $regasm $dll /codebase
# RegAsm 对未强签名程序集会打印警告（RA0000），返回码仍为 0，属正常

$guid = "{B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45}"
$k1 = "HKLM:\SOFTWARE\SolidWorks\AddIns\$guid"
$k2 = "HKCU:\Software\SolidWorks\AddInsStartup\$guid"
if (Test-Path $k1) {
  Write-Host "[OK] 已写入 $k1"
} else {
  Write-Host "[!] 没看到 $k1：RegAsm 可能没有成功，检查上方输出"
}
if (Test-Path $k2) { Write-Host "[OK] 已写入 $k2（随 SW 启动）" }

Write-Host ""
Write-Host "下一步："
Write-Host "  1) 确认 copilot 面板服务在跑：在 solidworks-copilot 目录执行  python server.py"
Write-Host "  2) 重启 SolidWorks 2025"
Write-Host "  3) 工具 → 插件 → 勾选「SolidWorks Copilot」→ 确定"
Write-Host "  4) 右侧任务窗格点「Copilot 建议卡」标签"
