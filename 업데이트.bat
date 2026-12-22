@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 새 판을 내려받아 이 폴더의 프로그램을 바꾼다. 기록(data)과 설정(config.json)은 그대로 둔다.
set "OMR_DIR=%~dp0"
echo 새 판을 내려받습니다. 프로그램이 켜져 있으면 검은 창을 먼저 닫아 주세요.
echo.
pause
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; try { [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $t=Join-Path $env:TEMP ('omr-'+(Get-Random)); New-Item -ItemType Directory $t | Out-Null; Invoke-WebRequest 'https://github.com/puppy57201-stack/omr/archive/refs/heads/main.zip' -OutFile (Join-Path $t 's.zip') -UseBasicParsing; Expand-Archive (Join-Path $t 's.zip') $t; $src=(Get-ChildItem $t -Directory | Select-Object -First 1).FullName; & (Join-Path $src 'tools\install.ps1') -Dir $env:OMR_DIR.TrimEnd('\') -NoShortcut; Remove-Item $t -Recurse -Force; Set-Location $env:OMR_DIR; try { python -m pip install --disable-pip-version-check -q -r requirements.txt 2>$null | Out-Null } catch {}; Write-Host ''; Write-Host '새 판으로 바꿨습니다. 시작.bat으로 다시 켜 주세요.' } catch { if ($t -and (Test-Path $t)) { Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue }; Write-Host ''; Write-Host '바꾸지 못했습니다. 인터넷 연결을 확인하고, 이 창의 글을 그대로 알려 주세요.'; Write-Host $_ }" & pause & exit /b
