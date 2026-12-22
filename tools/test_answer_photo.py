"""답지 사진 읽기 시험: 양식에 인쇄체로 정답을 채우고 찍은 사진을 흉내 내어 읽는다.

실행: python tools/test_answer_photo.py [장수] [--hard] [--held] [--seed n] [--save 폴더]
      --held: 시험하는 글꼴을 숫자 견본에서 빼고 읽는다(처음 보는 글꼴 흉내)     필요: pip install pillow
"""
import os
import sys
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from omr.keyform import FormReader  # noqa: E402
from simulate import photograph  # noqa: E402

FONTS = ["malgun", "NanumGothic", "batang", "gulim", "arial", "times", "calibri", "segoeui", "verdana", "cambria", "malgunbd", "tahoma"]


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def find_font(name):
    for d in ("C:/Windows/Fonts", os.path.expanduser("~/AppData/Local/Microsoft/Windows/Fonts")):
        for ext in (".ttf", ".ttc"):
            if os.path.isfile(f"{d}/{name}{ext}"):
                return f"{d}/{name}{ext}"


def fill(reader, rng, font, size, circled):
    """(채운 답지, 정답, 배점). 정답·배점 칸 몇 개는 비워 둔다(0)."""
    img = Image.fromarray(cv2.cvtColor(reader.ref, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img)
    f = ImageFont.truetype(font, size)
    truth = [[int(rng.integers(1, 6)), int(rng.choice([2, 2, 2, 3]))] for _ in range(45)]
    for q in rng.choice(45, 2, replace=False):
        truth[q][int(rng.integers(0, 2))] = 0
    left = rng.random() < 0.4  # 칸 왼쪽에 붙여 쓴 경우
    for q in range(45):
        for k in (0, 1):
            if truth[q][k]:
                text = "①②③④⑤"[truth[q][k] - 1] if circled and k == 0 else str(truth[q][k])
                x, y = reader.centers[q, k]
                dx = -reader.cell[k][0] * 0.28 if left else 0
                draw.text((x + dx + rng.uniform(-5, 5), y + rng.uniform(-8, 8)), text, font=f, fill=(25, 25, 25), anchor="mm")
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR), [t[0] for t in truth], [t[1] for t in truth]


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 24
    hard, save = "--hard" in sys.argv, arg("--save", None)
    rng = np.random.default_rng(int(arg("--seed", 1)))
    reader = FormReader()
    full = reader.samples, reader.labels, reader.sets
    from make_answer_form import BLURS
    per_font = 10 * len(BLURS)  # 견본은 make_answer_form.FONTS 순서로 글꼴마다 이만큼
    fonts = [x for x in FONTS if find_font(x)]
    from make_answer_form import FONTS as SAMPLE_FONTS
    order = [x for x in SAMPLE_FONTS if find_font(x)]
    total = wrong = asked = blank_ok = blank = rejected = 0
    stats = []
    t0 = time.time()
    for i in range(n):
        name = fonts[i % len(fonts)]
        if "--held" in sys.argv:
            base = name[:-2] if name.endswith("bd") else name
            keep = np.repeat([not x.startswith(base) for x in order], per_font)
            reader.samples, reader.labels, reader.sets = (v[keep] for v in full)
        size, circled = int(rng.integers(30, 64)), i % 4 == 3 and name in ("malgun", "batang", "gulim", "malgunbd", "NanumGothic")
        form, answers, points = fill(reader, rng, find_font(name), size, circled)
        photo = photograph(form, rng, hard=hard, tight=i % 2 == 0)
        if save:
            os.makedirs(save, exist_ok=True)
            cv2.imwrite(os.path.join(save, f"a{i:02d}.jpg"), photo)
        res, _ = reader.read_key(photo)
        if not res["ok"]:
            rejected += 1
            print(f"{i:2d} {name:12s} {size}px 거부")
            continue
        for q, k, d, sim, margin in reader.trace:
            stats.append((d == (answers, points)[k][q], sim, margin, name))
        got = list(zip(res["answers"] + [p or 0 for p in res["points"]], answers + points))
        w = [j for j, (g, t) in enumerate(got) if g and g != t]
        a = sum(1 for g, t in got if t and not g)
        blank += sum(1 for _, t in got if not t); blank_ok += sum(1 for g, t in got if not t and not g)
        total += sum(1 for _, t in got if t); wrong += len(w); asked += a
        if w or a:
            print(f"{i:2d} {name:12s} {size}px{' ①' if circled else ''} 물어봄 {a}", "잘못 읽음 " + str([(j % 45 + 1, '배점' if j >= 45 else '정답', *got[j]) for j in w]) if w else "")
    print(f"답지 {n}장, 거부 {rejected} · 채운 칸 {total}개 중 잘못 읽음 {wrong}, 물어봄 {asked} · 빈칸 {blank_ok}/{blank} 빈칸으로 읽음 · {(time.time() - t0) / n:.1f}초/장")
    if '--stats' in sys.argv:
        bad = sorted((x for x in stats if not x[0]), key=lambda x: -x[2])
        print('1등 숫자가 틀린 칸', len(bad), '/', len(stats), [(round(a, 2), round(b, 3), c) for _, a, b, c in bad[:12]])
        ok = np.array([x[2] for x in stats if x[0]])
        print('맞은 칸의 차이 분포(1,5,10,50%)', np.percentile(ok, [1, 5, 10, 50]).round(3), '닮은 정도', np.percentile([x[1] for x in stats if x[0]], [1, 5, 50]).round(3))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
