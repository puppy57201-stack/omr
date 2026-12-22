@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where python >nul 2>nul
if errorlevel 1 (
  echo 파이썬이 설치되어 있지 않습니다.
  echo https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행하세요.
  echo 설치할 때 "Add python.exe to PATH" 를 꼭 체크하세요.
  pause
  exit /b 1
)

python -c "import flask, cv2, numpy, openpyxl, pypdf" >nul 2>nul
if errorlevel 1 (
  echo 처음 실행이라 필요한 구성 요소를 설치합니다. 1~2분 걸립니다...
  python -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo 설치에 실패했습니다. 인터넷 연결을 확인하고 다시 실행하세요.
    pause
    exit /b 1
  )
)

python run.py %*
pause
