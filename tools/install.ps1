# 내려받은 프로그램을 설치 폴더에 넣는다. 처음 설치와 새 판으로 바꾸기에 함께 쓴다.
# 기록(data)과 설정(config.json)은 건드리지 않는다.
param(
  [string]$Dir = (Join-Path $env:USERPROFILE '모의고사채점'),
  [switch]$NoShortcut,
  [string]$ShortcutDir = [Environment]::GetFolderPath('Desktop')
)
$ErrorActionPreference = 'Stop'
if ($args.Count) { throw "모르는 옵션입니다: $args" }
$From = Split-Path $PSScriptRoot -Parent
if (-not (Test-Path (Join-Path $From 'run.py'))) { throw "프로그램 파일을 찾지 못했습니다: $From" }
New-Item -ItemType Directory -Force $Dir | Out-Null
$Dir = (Resolve-Path $Dir).Path
if ($From.TrimEnd('\') -ne $Dir.TrimEnd('\')) {
  robocopy $From $Dir /E /XD data .git __pycache__ /XF config.json /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "파일을 복사하지 못했습니다 (robocopy $LASTEXITCODE)" }
}
if (-not $NoShortcut) {
  $lnk = Join-Path $ShortcutDir '모의고사 채점.lnk'
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
  $s.TargetPath = Join-Path $Dir '시작.bat'
  $s.WorkingDirectory = $Dir
  $s.Description = '모의고사 채점 프로그램'
  $s.Save()
  Write-Host "바탕 화면에 '모의고사 채점' 바로가기를 만들었습니다."
}
Write-Host "설치한 곳: $Dir"
exit 0
