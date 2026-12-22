"""답지 사진을 나쁜 촬영 조건에서 읽는 대량 시험.  실행: python tools/test_stress_key.py [조건마다 장수] [--seed n]

읽은 숫자가 틀리면 그 문항은 반 전체 채점이 틀린다. '잘못 읽음'이 0이어야 한다.
"""
import os
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_stress as T  # noqa: E402
from omr.keyform import FormReader  # noqa: E402
from simulate import photograph  # noqa: E402
from test_answer_photo import FONTS, fill, find_font  # noqa: E402


FORM = None


def start(form=None):
    cv2.setNumThreads(1)
    d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "forms", form or "answer-a4")
    T.READER = FormReader(d)
    T.READER.patches = np.load(os.path.join(d, "cells.npz")) if os.path.isfile(os.path.join(d, "cells.npz")) else None


def paste(reader, rng):
    """실제 답지의 글자 조각을 빈 답지에 붙여 새 정답을 만든다. (채운 답지, 정답, 배점)"""
    img = reader.ref.copy()
    truth = [[int(rng.integers(1, 6)), int(rng.choice([2, 2, 2, 3]))] for _ in range(45)]
    for q in rng.choice(45, 2, replace=False):
        truth[q][int(rng.integers(0, 2))] = 0
    for q in range(45):
        for k in (0, 1):
            if truth[q][k]:
                p = reader.patches[f"{'ap'[k]}{truth[q][k]}"]
                x, y = (int(v) for v in reader.centers[q, k] + rng.integers(-5, 6, 2) - (p.shape[1] / 2, p.shape[0] / 2))
                img[y:y + p.shape[0], x:x + p.shape[1]] = np.minimum(img[y:y + p.shape[0], x:x + p.shape[1]], p[:, :, None])
    return img, [t[0] for t in truth], [t[1] for t in truth]


def one(job):
    cond, i, seed = job
    rng = np.random.default_rng([seed, i, zlib.crc32(cond.encode()), 5])
    fonts = [f for f in FONTS if find_font(f)]
    name = fonts[i % len(fonts)]
    circled = i % 5 == 4 and name in ("malgun", "batang", "gulim", "malgunbd", "NanumGothic")
    if T.READER.patches is not None:
        name, (form, answers, points) = "실제 글자", paste(T.READER, rng)
    else:
        form, answers, points = fill(T.READER, rng, find_font(name), int(rng.integers(30, 64)), circled)
    _, before, after, opt = T.SHOT[cond]
    if before:
        form = before(form, rng)
    photo = photograph(form, rng, **{"tight": True, **opt})
    res, _ = T.READER.read_key(after(photo, rng) if after else photo)
    if not res["ok"]:
        return cond, name, 0, 0, None, i
    got = list(zip(res["answers"] + [p or 0 for p in res["points"]], answers + points))
    return cond, name, sum(1 for _, t in got if t), sum(1 for g, t in got if t and not g), [(j, g, t) for j, (g, t) in enumerate(got) if g and g != t], i


def main():
    args = sys.argv[1:]
    n = int(args[0]) if args and args[0].isdigit() else 12
    seed = int(args[args.index("--seed") + 1]) if "--seed" in args else 1
    t0 = time.time()
    only = args[args.index("--only") + 1].split(",") if "--only" in args else T.SHOT
    conds = [c for c in only if c not in ("stain", "ghost")]
    form = args[args.index("--form") + 1] if "--form" in args else None
    with ProcessPoolExecutor(max(1, min(14, (os.cpu_count() or 2) - 2)), initializer=start, initargs=(form,)) as ex:
        rows = list(ex.map(one, [(c, i, seed) for c in conds for i in range(n)], chunksize=3))
    for c in conds:
        r = [x for x in rows if x[0] == c]
        g = [x for x in r if x[4] is not None]
        print(f"{T.SHOT[c][0]:<16} {len(r):>3}장 거부 {len(r) - len(g):>2} · 채운 칸 {sum(x[2] for x in g):>5} · 잘못 읽음 {sum(len(x[4]) for x in g)} · 물어봄 {sum(x[3] for x in g) / max(1, sum(x[2] for x in g)):.1%}")
    bad = [x for x in rows if x[4]]
    for x in bad:
        print("  틀림", x[0], x[5], x[1], x[4][:5])
    print(f"답지 {len(rows)}장 · 잘못 읽음 {sum(len(x[4]) for x in bad)} · {time.time() - t0:.0f}초")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
