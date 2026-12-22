"""설정 파일(config.json) 읽기/쓰기. 처음 실행하면 자동으로 만들어진다."""
import json
import os
import secrets

from .cards import ROOT

PATH = os.environ.get("OMR_CONFIG") or os.path.join(ROOT, "config.json")

DEFAULTS = {
    "port": 8000,
    "pin": "",                 # 휴대폰 등 다른 기기에서 접속할 때 묻는 번호 (자동 생성)
    "secret": "",              # 로그인 유지용 내부 값 (자동 생성)
    "card": "suneung-korean",          # 사용할 OMR 양식 (cards/ 폴더 이름)
    "num_rounds": 8,
    "gemini_api_key": "",      # 비워 두면 AI 기능 없이 동작
    "gemini_model": "auto",
    "ai_send_name": False,     # True면 이름 칸도 AI로 보냄 (기본: 보내지 않음)
}


def load():
    cfg = dict(DEFAULTS)
    changed = False
    if os.path.isfile(PATH):
        with open(PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    else:
        changed = True
    if not cfg["pin"]:
        cfg["pin"] = f"{secrets.randbelow(10 ** 6):06d}"
        changed = True
    if not cfg["secret"]:
        cfg["secret"] = secrets.token_hex(24)
        changed = True
    if changed:
        save(cfg)
    return cfg


def save(cfg):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
