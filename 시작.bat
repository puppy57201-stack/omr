@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

rem Windows에는 파이썬이 없어도 python이라는 이름의 빈 껍데기가 있어서, 실제로 실행해 보고 판단한다
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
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
