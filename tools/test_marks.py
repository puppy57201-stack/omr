"""마킹 습관별 판독 시험: 덜 채움, 화이트(수정테이프), X표, 체크, 점, 줄, 삐져나옴, 연필 등.

실행: python tools/test_marks.py [장수] [--hard] [--seed 숫자] [--save 폴더]
종류마다 '맞게 읽음 / 확인 표시 / 표시 없이 틀림'을 센다. 마지막 항목이 0이어야 한다.
"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from omr.cards import bubble_centers, load_card  # noqa: E402
from omr.reader import Reader, imwrite_u  # noqa: E402
from simulate import _mark, photograph  # noqa: E402

KINDS = {  # 이름: (설명, 맞는 답이 'c'(칠한 답) 또는 0(무응답))
    "normal": ("꽉 채움", "c"), "under": ("작게 덜 채움", "c"), "half": ("반쪽만 채움", "c"), "dot": ("점만 찍음", "c"),
    "over": ("크게 삐져나옴", "c"), "pencil": ("연필·흐린 펜", "c"), "check": ("체크(V) 표시", "c"),
    "x_only": ("X표로 답 표시", "c"), "line": ("줄 하나 그음", "c"),
    "white": ("화이트로 지우고 다른 답", "c"), "white_thin": ("화이트가 덜 덮임 + 다른 답", "c"),
    "white_refill": ("화이트 위에 다시 칠함", "c"), "white_only": ("화이트로 지우고 안 칠함", 0),
    "x_cancel": ("X표로 취소하고 다른 답", "c"), "line_cancel": ("두 줄로 취소하고 다른 답", "c"),
    "x_blank": ("X표로 취소하고 안 칠함", 0), "line_blank": ("두 줄로 취소하고 안 칠함", 0),
}


def draw(img, kind, p, q, bw, bh, rng):
    """p = 최종 답 칸, q = 고치기 전 칸 (중심 좌표)."""
    ink = lambda: int(rng.integers(20, 60))  # noqa: E731
    th = lambda: int(rng.integers(3, 6))  # noqa: E731
    pt = lambda o, x, y: (int(o[0] + x * bw + rng.integers(-2, 3)), int(o[1] + y * bh + rng.integers(-2, 3)))  # noqa: E731

    def stroke(o, pts, t=None):
        v = ink()
        cv2.polylines(img, [np.int32([pt(o, *a) for a in pts])], False, (v, v, v), t or th(), cv2.LINE_AA)

    def white(o, cover=1.0, alpha=1.0):
        w, h = bw * rng.uniform(1.15, 1.6) * cover, bh * rng.uniform(1.05, 1.25) * cover
        layer = img.copy()
        v = int(rng.integers(238, 254))
        box = cv2.boxPoints(((float(o[0] + rng.uniform(-2, 2)), float(o[1] + rng.uniform(-3, 3))), (float(w), float(h)), float(rng.uniform(-8, 8))))
        cv2.fillPoly(layer, [np.int32(box)], (v - 3, v, v), cv2.LINE_AA)
        img[:] = cv2.addWeighted(layer, alpha, img, 1 - alpha, 0)

    if kind in ("white", "white_thin", "white_only", "x_cancel", "line_cancel", "x_blank", "line_blank"):
        _mark(img, q, bw, bh, rng, ink())
    if kind in ("white", "white_only"):
        white(q)
    elif kind == "white_thin":
        white(q, rng.uniform(0.75, 0.95), rng.uniform(0.75, 0.95))
    elif kind == "white_refill":
        _mark(img, p, bw, bh, rng, ink())
        white(p)
    elif kind in ("x_cancel", "x_blank"):
        r = rng.uniform(0.9, 1.2)
        stroke(q, [(-r, -r * .8), (r, r * .8)]); stroke(q, [(r, -r * .8), (-r, r * .8)])
    elif kind in ("line_cancel", "line_blank"):
        for dy in (-0.15, 0.2):
            stroke(q, [(-1.1, dy), (1.1, dy)])

    if kind in ("white_only", "x_blank", "line_blank"):
        return
    if kind == "under":
        _mark(img, p, bw * rng.uniform(.55, .75), bh * rng.uniform(.5, .75), rng, ink())
    elif kind == "half":
        v, side = ink(), int(rng.integers(0, 4)) * 90
        c = (int(p[0]), int(p[1]))
        axes = (int(bw / 2), int(bh / 2))
        cv2.ellipse(img, c, axes, 0, side, side + 180, (v, v, v), -1, cv2.LINE_AA)
    elif kind == "dot":
        _mark(img, p, bw * .4, bh * .28, rng, ink())
    elif kind == "over":
        _mark(img, p, bw * rng.uniform(1.25, 1.6), bh * rng.uniform(1.15, 1.35), rng, ink())
    elif kind == "pencil":
        _mark(img, p, bw, bh, rng, int(rng.integers(95, 150)))
    elif kind == "check":
        stroke(p, [(-.5, 0), (-.05, .4), (.8, -.7)])
    elif kind == "x_only":
        stroke(p, [(-.5, -.45), (.5, .45)]); stroke(p, [(.5, -.45), (-.5, .45)])
    elif kind == "line":
        stroke(p, [[(-.6, .3), (.6, -.3)], [(0, -.5), (0, .5)], [(-.7, 0), (.7, 0)]][int(rng.integers(0, 3))])
    else:
        _mark(img, p, bw, bh, rng, ink())


def main():
    args = sys.argv[1:]
    n = next((int(a) for a in args if a.isdigit()), 30)
    save = args[args.index("--save") + 1] if "--save" in args else None
    card = load_card("suneung-korean")
    rd = Reader(card)
    centers = bubble_centers(card)
    bw, bh = card["bubble"]
    rng = np.random.default_rng(int(args[args.index("--seed") + 1]) if "--seed" in args else 777)
    names = list(KINDS)
    stat = {k: dict(n=0, right=0, flagged=0, silent=0, s1=[], s2=[]) for k in names}
    for i in range(n):
        img, truth = rd.ref.copy(), []
        for q in range(rd.nq):  # 절반은 정상 마킹, 나머지는 종류를 돌려 가며
            kind = "normal" if q % 2 else names[1 + (q // 2 + i * 23) % (len(names) - 1)]
            a, b = (int(v) for v in rng.choice(5, 2, replace=False))
            draw(img, kind, centers[q, a], centers[q, b], bw, bh, rng)
            truth.append((kind, a + 1))
        photo = photograph(cv2.GaussianBlur(img, (0, 0), 0.6), rng, tight=True, hard="--hard" in args)
        res, warped = rd.read(photo)
        if save and i < 3:
            os.makedirs(save, exist_ok=True)
            imwrite_u(os.path.join(save, f"marks_{i}.jpg"), warped if warped is not None else photo)
        if not res["ok"]:
            print(f"[{i}] 거부: {res['error']}")
            continue
        for q, (kind, a) in enumerate(truth):
            want = a if KINDS[kind][1] == "c" else 0
            got, flag, st = res["answers"][q], res["flags"].get(str(q + 1)), stat[kind]
            row = sorted(res["scores"][q], reverse=True)
            st["n"] += 1
            st["right"] += got == want
            st["flagged"] += bool(flag)
            st["silent"] += got != want and not flag
            st["s1"].append(row[0]); st["s2"].append(row[1])
            if got != want and not flag:
                print(f"[{i}] 표시 없이 틀림 Q{q + 1} {kind}: {want} -> {got} {res['scores'][q]}")
    print(f"{'종류':<22}{'문항':>5}{'맞게 읽음':>8}{'확인 표시':>8}{'표시없이틀림':>8}   1등/2등 진하기(중앙값, 최소/최대)")
    for k in names:
        s = stat[k]
        if s["n"]:
            print(f"{KINDS[k][0]:<22}{s['n']:>5}{s['right'] / s['n']:>10.0%}{s['flagged'] / s['n']:>10.0%}{s['silent']:>8}"
                  f"      {np.median(s['s1']):.2f} (최소 {min(s['s1']):.2f}) / {np.median(s['s2']):.2f} (최대 {max(s['s2']):.2f})")
    return 1 if any(s["silent"] for s in stat.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
