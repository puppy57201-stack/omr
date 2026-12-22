@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 컴퓨터를 켜면(로그인하면) 채점 프로그램이 저절로 켜지게 한다. 이 폴더를 옮겼으면 다시 실행한다.
set "OMR_DIR=%~dp0"
set "OMR_LNK=모의고사 채점.lnk"
set "OMR_TO=%~1"

rem Windows에는 파이썬이 없어도 python이라는 이름의 빈 껍데기가 있어서, 실제로 실행해 보고 판단한다
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 (
  echo 파이썬이 아직 설치되어 있지 않습니다.
  echo 먼저 "시작.bat"을 실행해서 프로그램이 켜지는지 확인한 뒤, 이 파일을 다시 실행하세요.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "$to = $env:OMR_TO; if (-not $to) { $to = [Environment]::GetFolderPath('Startup') }; $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $to $env:OMR_LNK)); $s.TargetPath = (Join-Path $env:OMR_DIR '시작.bat'); $s.WorkingDirectory = $env:OMR_DIR.TrimEnd('\'); $s.Arguments = '--no-browser'; $s.WindowStyle = 7; $s.Description = '모의고사 채점 프로그램'; $s.Save()"
if errorlevel 1 (
  echo 설정하지 못했습니다. 이 창의 글을 그대로 알려 주세요.
  pause
  exit /b 1
)

echo.
echo 설정했습니다. 이제 컴퓨터를 켜면 채점 프로그램이 저절로 켜집니다.
echo   - 검은 창은 아래 작업 표시줄에 작게 내려가 있습니다. 닫으면 프로그램이 꺼집니다.
echo   - 그만두려면 "자동시작 끄기.bat"을 실행하세요.
echo   - 절전은 따로 꺼 주세요: 설정 - 시스템 - 전원 - 화면 및 절전
echo.
pause
