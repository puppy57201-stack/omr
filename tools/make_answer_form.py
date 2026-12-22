"""답지 양식의 기준 이미지와 숫자 견본 만들기 (양식이 바뀌었을 때만 다시 실행).

실행: python tools/make_answer_form.py <빈 답지 PDF>      필요: pip install pymupdf pillow
"""
import json
import os
import sys

import cv2
import fitz
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from omr.keyform import FORM_DIR, normalize  # noqa: E402

S = 2400 / 841.89  # 포인트 -> 기준 이미지 픽셀
LEFT, STEP, ANS, PTS, TOP, ROW = 25.5, 159.8, (42.3, 99.9), (99.9, 151.7), 161.7, 40.0
BLURS = (0, 1.2, 2.2, 3.2, 4.4, 5.8)  # 초점이 조금 흐린 사진까지
FONTS = ["malgun", "malgunbd", "NanumGothic", "NanumGothicBold", "NanumMyeongjo", "batang", "gulim", "H2GTRM", "HANDotum", "HANBatang",
         "arial", "arialbd", "times", "timesbd", "calibri", "calibrib", "cambria", "consola", "segoeui", "verdana", "tahoma", "georgia", "cour", "HMKMRHD"]


def find_font(name):
    for d in ("C:/Windows/Fonts", os.path.expanduser("~/AppData/Local/Microsoft/Windows/Fonts")):
        for ext in (".ttf", ".ttc", ".otf", ".TTF", ".TTC"):
            if os.path.isfile(f"{d}/{name}{ext}"):
                return f"{d}/{name}{ext}"
    return None


def digit_image(path, ch, size=64):
    img = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(img).text((size // 2, size // 4), ch, font=ImageFont.truetype(path, size), fill=255)
    a = np.array(img)
    ys, xs = np.nonzero(a > 100)
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32) / 255 if len(ys) else None


def samples(names):
    out, labels, sets, used = [], [], [], []
    for name in names:
        path = find_font(name)
        if not path:
            continue
        used.append(name)
        for d in range(10):
            g = digit_image(path, str(d))
            for b, blur in enumerate(BLURS):
                k = cv2.GaussianBlur(np.pad(g, 10), (0, 0), blur) if blur else g
                ys, xs = np.nonzero(k > 0.5 * k.max())
                k = np.clip((k[ys.min():ys.max() + 1, xs.min():xs.max() + 1] / k.max() - 0.15) / 0.7, 0, 1)
                out.append(normalize(k))
                labels.append(d)
                sets.append(len(used) * len(BLURS) + b)
    return np.array(out, np.float16), np.array(labels, np.int8), np.array(sets, np.int16), used


def main():
    page = fitz.open(sys.argv[1])[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(S, S), alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)[:, :2400, ::-1]
    cv2.imencode(".png", img)[1].tofile(os.path.join(FORM_DIR, "blank.png"))
    blocks = []
    for c in range(5):
        x = LEFT + STEP * c
        blocks.append({"q_start": c * 9 + 1, "q_end": c * 9 + 9, "q_axis": "y",
                       "first": [round((x + sum(ANS) / 2) * S, 1), round((TOP + ROW / 2) * S, 1)],
                       "last": [round((x + sum(PTS) / 2) * S, 1), round((TOP + ROW * 8.5) * S, 1)]})
    form = {"name": "실전 모의고사 빠른 정답 (A4 가로, 45문항)", "ref_image": "blank.png", "width": 2400, "height": img.shape[0],
            "num_questions": 45, "num_choices": 2, "bubble": [40, 40], "blocks": blocks,
            "cell": [[round((ANS[1] - ANS[0]) * S), round(ROW * S)], [round((PTS[1] - PTS[0]) * S), round(ROW * S)]]}
    with open(os.path.join(FORM_DIR, "form.json"), "w", encoding="utf-8") as f:
        json.dump(form, f, ensure_ascii=False, indent=1)
    x, y, sets, used = samples(FONTS)
    np.savez_compressed(os.path.join(FORM_DIR, "digits.npz"), samples=x, labels=y, sets=sets)
    print("기준 이미지", img.shape, "견본", x.shape, "글꼴", used)


if __name__ == "__main__":
    main()
