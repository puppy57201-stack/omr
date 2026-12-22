"""샘플 OMR 양식 만들기 (실물 시판 카드가 오기 전, 판독 엔진 검증용).

cards/sample/blank.png 와 cards/sample/card.json 을 만든다.
실행: python tools/make_sample_card.py
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "cards", "sample")

W, H = 1800, 1100
PAPER = (250, 250, 247)
PINK = (236, 120, 150)
BLACK = (25, 25, 25)
BW, BH = 22, 34           # 칸 크기
CHOICE_PITCH = 58
ROW_PITCH = 45
TOP = 150
BLOCKS = [(1, 20, 560), (21, 40, 1000), (41, 45, 1440)]  # (시작 문항, 끝 문항, 1번 선지 x)


def font(size, bold=False):
    for name in (["malgunbd.ttf"] if bold else []) + ["malgun.ttf", "arial.ttf"]:
        try:
            return ImageFont.truetype(os.path.join("C:/Windows/Fonts", name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_card():
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, W - 13, H - 13], outline=PINK, width=3)
    d.text((40, 30), "모의고사 답안지", font=font(44, True), fill=PINK)
    d.text((40, 90), "국어 영역  ·  45문항 5지선다  ·  샘플 양식", font=font(22), fill=PINK)

    # 성명 칸
    d.rectangle([40, 150, 440, 250], outline=PINK, width=3)
    d.rectangle([40, 150, 130, 250], outline=PINK, width=3)
    d.text((58, 182), "성 명", font=font(24, True), fill=PINK)
    name_box = [134, 154, 302, 92]

    # 수험번호(장식) - 실물 카드처럼 인쇄 무늬가 있도록
    d.rectangle([40, 280, 440, 760], outline=PINK, width=3)
    d.text((58, 292), "수험번호", font=font(24, True), fill=PINK)
    for col in range(6):
        x = 80 + col * 60
        d.rectangle([x - 24, 335, x + 24, 375], outline=PINK, width=2)
        for row in range(10):
            y = 405 + row * 35
            d.ellipse([x - 10, y - 14, x + 10, y + 14], outline=PINK, width=2)
            d.text((x, y), str(row), font=font(15), fill=PINK, anchor="mm")
    d.multiline_text((46, 790), "※ 컴퓨터용 사인펜으로 칠하세요.\n※ 한 문항에 하나만 표기하세요.\n※ 수정테이프 사용 가능.",
                     font=font(20), fill=PINK, spacing=10)

    # 답안 칸
    blocks = []
    for q0, q1, x0 in BLOCKS:
        n = q1 - q0 + 1
        d.rectangle([x0 - 95, TOP - 60, x0 + 4 * CHOICE_PITCH + 40, TOP + (n - 1) * ROW_PITCH + 32], outline=PINK, width=3)
        d.text((x0 - 62, TOP - 38), "문항", font=font(18, True), fill=PINK, anchor="mm")
        d.text((x0 + 2 * CHOICE_PITCH, TOP - 38), "답    란", font=font(18, True), fill=PINK, anchor="mm")
        for i in range(n):
            y = TOP + i * ROW_PITCH
            d.text((x0 - 62, y), str(q0 + i), font=font(24, True), fill=BLACK, anchor="mm")
            if i % 5 == 4 and i != n - 1:
                d.line([x0 - 95, y + ROW_PITCH / 2, x0 + 4 * CHOICE_PITCH + 40, y + ROW_PITCH / 2], fill=PINK, width=2)
            for c in range(5):
                x = x0 + c * CHOICE_PITCH
                d.ellipse([x - BW / 2, y - BH / 2, x + BW / 2, y + BH / 2], outline=PINK, width=2)
                d.text((x, y), str(c + 1), font=font(17), fill=PINK, anchor="mm")
        blocks.append({"q_start": q0, "q_end": q1, "q_axis": "y",
                       "first": [x0, TOP], "last": [x0 + 4 * CHOICE_PITCH, TOP + (n - 1) * ROW_PITCH]})

    # 가장자리 타이밍 마크
    for i in range(20):
        y = TOP + i * ROW_PITCH
        d.rectangle([W - 60, y - 7, W - 30, y + 7], fill=BLACK)
    for x in range(520, 1700, 58):
        d.rectangle([x - 6, H - 58, x + 6, H - 32], fill=BLACK)
    d.text((1440 - 95, 420), "확인란", font=font(22, True), fill=PINK)
    d.rectangle([1440 - 95, 460, 1440 + 4 * CHOICE_PITCH + 40, 700], outline=PINK, width=3)
    d.multiline_text((1440 - 80, 480), "감독관 확인\n\n(서명 또는 날인)", font=font(20), fill=PINK, spacing=8)

    card = {
        "name": "샘플 양식 (검증용)",
        "ref_image": "blank.png",
        "width": W, "height": H,
        "num_questions": 45, "num_choices": 5,
        "bubble": [BW, BH],
        "blocks": blocks,
        "name_box": name_box,
        "ink_channel": "r",
        "params": {"t_high": 0.30, "t_low": 0.12, "roi_scale": 0.72},
    }
    return img, card


def main():
    os.makedirs(OUT, exist_ok=True)
    img, card = draw_card()
    img.save(os.path.join(OUT, "blank.png"))
    with open(os.path.join(OUT, "card.json"), "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=2)
    print("저장:", OUT)


if __name__ == "__main__":
    sys.exit(main())
