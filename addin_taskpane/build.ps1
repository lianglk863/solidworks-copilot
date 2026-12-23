# 编译 SwCopilotAddin.cs -> bin\SwCopilotAddin.dll（不需要 Visual Studio，用 .NET Framework 自带 csc.exe）
# 用法：右键 PowerShell「使用 PowerShell 运行」，或：  powershell -ExecutionPolicy Bypass -File .\build.ps1
# 可选：.\build.ps1 -SwApiDir "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist"
param([string]$SwApiDir = "")
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src  = Join-Path $here "SwCopilotAddin.cs"
$bmp  = Join-Path $here "SwCopilotAddin.bmp"

function Find-SwApi([string]$hint) {
  $cands = @()
  if ($hint -ne "") { $cands += $hint }
  $cands += @(
    "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist",
    "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist\x64",
    "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist\"
  )
  foreach ($c in $cands) {
    if ($c -eq "") { continue }
    $a = Join-Path $c "SolidWorks.Interop.sldworks.dll"
    $b = Join-Path $c "SolidWorks.Interop.swpublished.dll"
    if ((Test-Path $a) -and (Test-Path $b)) { return $c }
  }
  foreach ($root in @("C:\Program Files\SOLIDWORKS Corp", "C:\Program Files (x86)\SOLIDWORKS Corp")) {
    if (Test-Path $root) {
      $f = Get-ChildItem $root -Recurse -Filter "SolidWorks.Interop.sldworks.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
      if ($f) { return $f.DirectoryName }
    }
  }
  return $null
}

$api = Find-SwApi $SwApiDir
if (-not $api) {
  Write-Host "[x] 没找到 SolidWorks Interop 目录（需要 SolidWorks.Interop.sldworks.dll / swpublished.dll）"
  Write-Host "    请从 SolidWorks 安装目录的 api\redist 找，或手动指定：.\build.ps1 -SwApiDir <目录>"
  exit 1
}
Write-Host "[i] Interop 目录: $api"

$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
  Write-Host "[x] 找不到 csc.exe：请确认已安装 .NET Framework 4.8（Win10/11 自带）"
  exit 1
}

$out = Join-Path $here "bin"
New-Item -ItemType Directory -Force -Path $out | Out-Null
if (-not (Test-Path $bmp)) { Write-Host "[x] 缺少 SwCopilotAddin.bmp（16x16 任务窗格图标）"; exit 1 }

$cscArgs = @(
  "/nologo",
  "/target:library",
  "/platform:x64",
  "/optimize+",
  "/out:`"$out\SwCopilotAddin.dll`"",
  "/r:System.dll",
  "/r:System.Windows.Forms.dll",
  "/r:System.Drawing.dll",
  "/link:`"$api\SolidWorks.Interop.sldworks.dll`"",
  "/link:`"$api\SolidWorks.Interop.swpublished.dll`"",
  "`"$src`""
)

Write-Host "[i] 编译中..."
& $csc @cscArgs
if ($LASTEXITCODE -ne 0) { Write-Host "[x] 编译失败：把上面的红字发给我"; exit 1 }

Copy-Item $bmp (Join-Path $out "SwCopilotAddin.bmp") -Force
Write-Host "[OK] $out\SwCopilotAddin.dll"
Write-Host "下一步：右键 PowerShell「以管理员身份运行」，执行 .\register.ps1"
