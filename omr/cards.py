"""OMR 카드 양식(칸 위치 정보) 불러오기.

양식 하나는 cards/<id>/ 폴더에 들어 있다.
  card.json  - 칸 위치, 크기, 판독 설정
  blank.png  - 빈 카드를 반듯하게 편 기준 이미지 (card.json의 width x height 크기)
"""
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS_DIR = os.path.join(ROOT, "cards")


def list_cards():
    out = []
    if not os.path.isdir(CARDS_DIR):
        return out
    for name in sorted(os.listdir(CARDS_DIR)):
        path = os.path.join(CARDS_DIR, name, "card.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                card = json.load(f)
            out.append({"id": name, "name": card.get("name", name)})
    return out


def load_card(card_id):
    d = os.path.join(CARDS_DIR, card_id)
    with open(os.path.join(d, "card.json"), encoding="utf-8") as f:
        card = json.load(f)
    card["id"] = card_id
    card["dir"] = d
    return card


def bubble_centers(card):
    """모든 칸의 중심 좌표. shape = (문항 수, 선지 수, 2), 기준 이미지 픽셀 단위."""
    nq = card["num_questions"]
    nc = card["num_choices"]
    out = np.zeros((nq, nc, 2), np.float32)
    for b in card["blocks"]:
        n = b["q_end"] - b["q_start"] + 1
        x0, y0 = b["first"]   # 첫 문항 1번 선지 중심
        x1, y1 = b["last"]    # 마지막 문항 마지막 선지 중심
        q_axis = b.get("q_axis", "y")  # 문항이 늘어선 방향
        for i in range(n):
            t = i / (n - 1) if n > 1 else 0.0
            for c in range(nc):
                u = c / (nc - 1) if nc > 1 else 0.0
                if q_axis == "y":
                    x, y = x0 + (x1 - x0) * u, y0 + (y1 - y0) * t
                else:
                    x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * u
                out[b["q_start"] - 1 + i, c] = (x, y)
    return out


def name_centers(card):
    """성명 마킹 칸의 중심 좌표. shape = (21줄, 글자 수 x 3열, 2). 없는 양식이면 None."""
    g = card.get("name_grid")
    if not g:
        return None
    cols = g["syllables"] * 3
    xs = np.linspace(g["first"][0], g["last"][0], cols)
    ys = np.linspace(g["first"][1], g["last"][1], 21)
    return np.stack(np.meshgrid(xs, ys), axis=2).astype(np.float32)
