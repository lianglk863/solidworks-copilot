# 注销 SolidWorks Copilot 加载项（管理员 PowerShell）
$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host "[x] 需要管理员权限：右键 PowerShell →「以管理员身份运行」再执行"
  exit 1
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dll  = Join-Path $here "bin\SwCopilotAddin.dll"
$regasm = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\RegAsm.exe"

if (Test-Path $dll) { & $regasm $dll /unregister }

$guid = "{B6D3F1A2-7C4E-4F3B-9A51-2E8D6C0B7F45}"
Remove-Item "HKLM:\SOFTWARE\SolidWorks\AddIns\$guid" -Recurse -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\SolidWorks\AddInsStartup\$guid" -Recurse -ErrorAction SilentlyContinue
$em = "HKCU:\Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION"
if (Test-Path $em) {
  Remove-ItemProperty -Path $em -Name "SLDWORKS.exe" -ErrorAction SilentlyContinue
}
Write-Host "[OK] 已注销。重启 SolidWorks 后加载项不再出现。"
