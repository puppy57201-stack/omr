# 모의고사 OMR 채점 프로그램

국어 모의고사(45문항 5지선다) OMR 카드 사진을 올리면 채점하고, 회차·반·학생별로 보여 주는 프로그램입니다.
학원 컴퓨터 한 대에서 켜 두고, 같은 와이파이의 휴대폰으로 사진을 찍어 올립니다. 쓰는 법은 [사용법.md](사용법.md)에 있습니다.

학생 기록, 접속 번호, 키는 여기에 없습니다. 설치한 컴퓨터 안에만 생깁니다.

## 새 컴퓨터에 설치하기 (Claude가 할 일)

선생님은 개발자가 아닙니다. **한국어로, 쉬운 말로, 짧게** 안내합니다. 아래를 순서대로 합니다.

- git은 필요 없습니다. `git clone` 하지 말고 아래대로 합니다.
- 명령 묶음은 **묶음 하나를 한 번에** 실행합니다. 따로따로 실행하면 변수(`$t`)와 PATH가 이어지지 않습니다.
- Claude 앱의 일반 채팅 탭에서는 설치할 수 없습니다. **Code 탭**에서 합니다.

1. 파이썬이 있는지 봅니다. `where python`이나 `python --version`은 믿지 않습니다. Windows에는 파이썬이 없어도 이름만 `python`인 빈 껍데기(Microsoft Store 별칭)가 있기 때문입니다. 아래가 `3.9` 이상을 찍어야 있는 것입니다.

   ```powershell
   $env:Path = [Environment]::GetEnvironmentVariable('Path','User') + ';' + [Environment]::GetEnvironmentVariable('Path','Machine'); python -c "import sys; print(sys.version)"
   ```
   없으면 선생님에게 설치해도 되는지(약관 동의 포함) 묻고 설치합니다.

   ```powershell
   winget install -e --id Python.Python.3.12 --source winget --scope user --accept-package-agreements --accept-source-agreements
   ```
   winget이 없거나 실패하면 선생님이 https://www.python.org/downloads/ 에서 직접 설치합니다("Add python.exe to PATH" 체크).
   설치 뒤 위의 확인 명령을 다시 실행합니다. 그래도 안 잡히면 Claude 앱을 껐다 켭니다.
2. 프로그램을 내려받아 설치합니다. 사용자 폴더 아래 `모의고사채점`에 설치되고 바탕 화면에 **모의고사 채점** 바로가기가 생깁니다. 마지막에 `True`가 나와야 합니다.

   ```powershell
   [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
   $t = Join-Path $env:TEMP "omr-setup"; Remove-Item $t -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory $t | Out-Null
   Invoke-WebRequest "https://github.com/puppy57201-stack/omr/archive/refs/heads/main.zip" -OutFile "$t\s.zip" -UseBasicParsing
   Expand-Archive "$t\s.zip" $t
   powershell -NoProfile -ExecutionPolicy Bypass -File "$t\omr-main\tools\install.ps1"
   Test-Path (Join-Path $env:USERPROFILE "모의고사채점\run.py")
   ```
3. 구성 요소를 설치하고 기능 시험을 돌립니다. 건너뛰지 않습니다. 시험은 임시 폴더에서 돌고 기록을 만들지 않습니다.

   ```powershell
   $env:Path = [Environment]::GetEnvironmentVariable('Path','User') + ';' + [Environment]::GetEnvironmentVariable('Path','Machine'); cd "$env:USERPROFILE\모의고사채점"; python -m pip install --disable-pip-version-check -r requirements.txt; $env:PYTHONIOENCODING = "utf-8"; python tools/test_api.py
   ```
   마지막 줄에 `모든 API 테스트 통과`가 나와야 합니다.
4. 선생님에게 바탕 화면의 **모의고사 채점**을 더블클릭하게 합니다. 방화벽 창이 뜨면 "개인 네트워크"와 "공용 네트워크"를 모두 체크하고 "허용"을 누릅니다(관리자 암호를 물으면 선생님이 넣습니다). 검은 창에 `이 PC에서 보기` 주소, `휴대폰에서 접속` 주소(하나 이상), 접속 번호(PIN)가 나옵니다.
5. 선생님 폰을 같은 와이파이에 연결하고 `휴대폰에서 접속` 주소를 열어 보게 합니다. 폰에는 아무것도 깔지 않습니다. 주소가 여러 개면 `192.168.`로 시작하는 것부터 해 봅니다.
   안 열리면 순서대로 봅니다: ① 폰이 컴퓨터와 같은 공유기에 붙었는지(손님용 와이파이는 기기끼리 막힘) ② 방화벽 창에서 "허용"을 눌렀는지. "취소"를 눌렀다면 다시 묻지 않으므로 Windows 보안 → 방화벽 → "방화벽에서 앱 허용"에서 python을 찾아 "개인"과 "공용"을 체크합니다 ③ 그래도 안 되면 학원 공유기가 기기끼리 연결을 막는 것일 수 있습니다. 방화벽을 통째로 끄지는 않습니다.
6. 잘 되면 설치 폴더의 `자동시작 켜기.bat`을 더블클릭하게 하고(컴퓨터를 켜면 저절로 켜짐), 절전을 끄게 합니다(Windows 11: 설정 → 시스템 → 전원 → 화면 및 절전, Windows 10: 설정 → 시스템 → 전원 및 절전).
7. 설치 폴더의 `CLAUDE.md`를 읽습니다. 선생님이 정한 규칙과 아직 확인하지 못한 것이 적혀 있습니다. 프로그램을 고치거나 질문에 답하기 전에 꼭 읽습니다.
   선생님에게는 "다음부터 Claude를 켤 때 `모의고사채점` 폴더를 고르면 이어서 도와드릴 수 있다"고 알려 줍니다.

## 새 판으로 바꾸기

설치 폴더의 `업데이트.bat`을 더블클릭합니다. 프로그램 파일만 바뀌고 기록(`data/`)과 설정(`config.json`)은 그대로입니다.

## 폴더

- `omr/` 프로그램, `omr/web/` 화면
- `cards/` OMR 카드 양식, `forms/` 답지 양식
- `tools/` 시험과 양식 만드는 도구
