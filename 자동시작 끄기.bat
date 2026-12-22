@echo off
chcp 65001 >nul
rem 컴퓨터를 켤 때 채점 프로그램이 저절로 켜지던 것을 그만둔다. 기록은 지우지 않는다.
set "OMR_LNK=모의고사 채점.lnk"
set "OMR_TO=%~1"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$to = $env:OMR_TO; if (-not $to) { $to = [Environment]::GetFolderPath('Startup') }; $p = Join-Path $to $env:OMR_LNK; if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p; '껐습니다. 이제 컴퓨터를 켜도 저절로 켜지지 않습니다.' } else { '자동시작이 설정되어 있지 않습니다.' }"
echo 프로그램을 쓰려면 "시작.bat"을 직접 실행하세요. 기록은 그대로 있습니다.
echo.
pause
