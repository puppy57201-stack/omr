"""나쁜 촬영 조건 x 마킹 습관 대량 시험. 여러 프로세스로 나눠 돌린다.

실행: python tools/test_stress.py [조건마다 장수] [--seed n] [--only 조건,조건] [--save 폴더]
가장 중요한 값은 '조용히 틀림'(틀리게 읽고도 묻지 않은 문항)과 '다른 학생'(이름을 다른 학생으로 맞춤)이다. 둘 다 0이어야 한다.
모두 합성한 사진이다. 실제 촬영본의 정확도를 뜻하지 않는다.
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
from omr import names  # noqa: E402
from omr.cards import bubble_centers, load_card  # noqa: E402
from omr.reader import Reader, imwrite_u  # noqa: E402
from simulate import _mark, fill_name, photograph  # noqa: E402
from test_marks import KINDS, draw  # noqa: E402
from test_reader import ROSTER  # noqa: E402


# ---------- 찍은 뒤의 사진을 망가뜨리는 조건 ----------
def jpeg(p, q):
    return cv2.imdecode(cv2.imencode(".jpg", p, [cv2.IMWRITE_JPEG_QUALITY, q])[1], 1)


def glare(p, r):
    """형광등·플래시가 비쳐 하얗게 날아간 자리. 사인펜 자국까지 하얘진다."""
    h, w = p.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    out = p.astype(np.float32)
    for _ in range(int(r.integers(1, 4))):
        a, b, t = r.uniform(.03, .14) * w, r.uniform(.02, .08) * w, r.uniform(0, 3.14)
        dx, dy = xx - r.uniform(.4, .95) * w, yy - r.uniform(.1, .9) * h
        d = ((dx * np.cos(t) + dy * np.sin(t)) / a) ** 2 + ((dy * np.cos(t) - dx * np.sin(t)) / b) ** 2
        k = (r.uniform(.6, 1.1) * np.exp(-d))[..., None]
        out += (255 - out) * np.clip(k, 0, 1)
    return np.clip(out, 0, 255).astype(np.uint8)


def motion(p, r):
    n = int(r.integers(7, 22))
    k = np.zeros((n, n), np.float32)
    t = r.uniform(0, 3.14)
    c = (n - 1) / 2
    cv2.line(k, (int(c - c * np.cos(t)), int(c - c * np.sin(t))), (int(c + c * np.cos(t)), int(c + c * np.sin(t))), 1)
    return cv2.filter2D(p, -1, k / k.sum())


def finger(p, r):
    h, w = p.shape[:2]
    out = p.copy()
    for _ in range(int(r.integers(1, 3))):
        side = int(r.integers(0, 4))
        c = [(r.uniform(.3, 1) * w, 0), (r.uniform(.3, 1) * w, h), (w, r.uniform(0, 1) * h), (0, r.uniform(0, 1) * h)][side]
        col = tuple(int(v) for v in (r.integers(110, 150), r.integers(140, 180), r.integers(195, 230)))
        ax = (int(r.uniform(.04, .07) * w), int(r.uniform(.08, .2) * h))
        cv2.ellipse(out, (int(c[0]), int(c[1])), ax if side < 2 else ax[::-1], 0, 0, 360, col, -1, cv2.LINE_AA)
    return out


def hard_shadow(p, r):
    """폰이나 손 그림자처럼 경계가 또렷한 그늘."""
    h, w = p.shape[:2]
    m = np.zeros((h, w), np.float32)
    for _ in range(int(r.integers(1, 3))):
        c, s = (r.uniform(.2, 1) * w, r.uniform(0, 1) * h), (r.uniform(.2, .6) * w, r.uniform(.2, .7) * h)
        cv2.fillPoly(m, [np.int32(cv2.boxPoints((c, s, float(r.uniform(0, 90)))))], 1)
    m = cv2.GaussianBlur(m, (0, 0), r.uniform(1.5, 8))[..., None]
    return (p * (1 - m * r.uniform(.35, .65))).astype(np.uint8)


def lens(p, r):
    h, w = p.shape[:2]
    K = np.float64([[w, 0, w / 2], [0, w, h / 2], [0, 0, 1]])
    return cv2.undistort(p, K, np.float64([r.uniform(-.16, .16), 0, 0, 0]))


def small(p, r, lo=700, hi=1100):
    w = int(r.integers(lo, hi))
    return jpeg(cv2.resize(p, (w, p.shape[0] * w // p.shape[1]), interpolation=cv2.INTER_AREA), 70)


def crop(p, r):
    h, w = p.shape[:2]
    a, b, c, d = (r.uniform(0, .10) for _ in range(4))
    return p[int(a * h):int(h - b * h), int(c * w):int(w - d * w)].copy()


def crumple(card, r):
    """구겨지거나 말린 카드: 종이가 조금씩 밀리고 굴곡에 그늘이 진다."""
    h, w = card.shape[:2]
    low = lambda n: cv2.resize(r.normal(0, 1, (n, n)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)  # noqa: E731
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = r.uniform(3, 11)
    bow = r.uniform(-22, 22) * np.sin(np.pi * xx / w)
    out = cv2.remap(card, xx + a * low(5), yy + a * low(5) + bow, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    for _ in range(int(r.integers(0, 4))):  # 접힌 줄
        p0, p1 = (int(r.integers(0, w)), 0), (int(r.integers(0, w)), h)
        lay = out.copy()
        cv2.line(lay, p0, p1, (120, 120, 120), int(r.integers(2, 6)), cv2.LINE_AA)
        out = cv2.addWeighted(lay, .5, out, .5, 0)
    return np.clip(out * np.clip(1 + .07 * low(7), .6, 1.1)[..., None], 0, 255).astype(np.uint8)


def stains(card, r):
    """얼룩·낙서·커피 자국·튄 잉크."""
    out = card.copy()
    h, w = card.shape[:2]
    for _ in range(int(r.integers(10, 40))):  # 튄 점
        v = int(r.integers(20, 110))
        cv2.circle(out, (int(r.uniform(.5, 1) * w), int(r.uniform(.1, 1) * h)), int(r.integers(2, 8)), (v, v, v), -1, cv2.LINE_AA)
    lay = out.copy()
    cv2.circle(lay, (int(r.uniform(.5, 1) * w), int(r.uniform(.1, 1) * h)), int(r.uniform(80, 200)), (90, 130, 170), int(r.integers(10, 40)))
    out = cv2.addWeighted(lay, .45, out, .55, 0)
    for _ in range(int(r.integers(0, 3))):  # 펜이 미끄러진 줄
        a = (int(r.uniform(.55, 1) * w), int(r.uniform(.15, 1) * h))
        cv2.line(out, a, (a[0] + int(r.integers(-200, 200)), a[1] + int(r.integers(-120, 120))), (45, 45, 45), int(r.integers(2, 5)), cv2.LINE_AA)
    return out


def ghost(card, r):
    """뒷면에 칠한 자국이 비침(좌우가 뒤집혀 보인다)."""
    m = np.full(card.shape, 255, np.uint8)
    for _ in range(45):
        c = (int(r.uniform(.5, .96) * card.shape[1]), int(r.uniform(.18, .95) * card.shape[0]))
        cv2.ellipse(m, c, (11, 16), 0, 0, 360, (0, 0, 0), -1, cv2.LINE_AA)
    return (card * (1 - r.uniform(.08, .22) * (1 - cv2.GaussianBlur(m, (0, 0), 2.5) / 255.))).astype(np.uint8)


def two(p, r):
    """다른 카드가 한 장 더 걸쳐 찍힘."""
    h, w = p.shape[:2]
    o = cv2.resize(READER.ref, None, fx=.8, fy=.8)
    k = int(r.uniform(.06, .22) * w)
    out = p.copy()
    o = o[:h, :k] if r.random() < .5 else o[:h, -k:]
    out[:o.shape[0], w - o.shape[1]:] = o
    return out


tint = lambda p, m: np.clip(p * np.float32(m), 0, 255).astype(np.uint8)  # noqa: E731
SHOT = {  # 조건: (설명, 카드에 하는 일, 사진에 하는 일, photograph 옵션)
    "plain": ("보통", None, None, {}),
    "desk": ("책상째 멀리서", None, None, dict(tight=False)),
    "tilt": ("비스듬히 + 어두움", None, None, dict(tight=False, hard=True)),
    "dark": ("아주 어두운 방", None, lambda p, r: np.clip(p * r.uniform(.12, .35) + r.normal(0, 4, p.shape), 0, 255).astype(np.uint8), {}),
    "bright": ("너무 밝게 날아감", None, lambda p, r: tint(p, r.uniform(1.35, 1.9)), {}),
    "lowcon": ("뿌옇게(렌즈 얼룩)", None, lambda p, r: cv2.addWeighted(p, r.uniform(.35, .6), np.full_like(p, 190), .5, 0), {}),
    "glare": ("빛 반사", None, glare, {}),
    "shadow": ("또렷한 그림자", None, hard_shadow, {}),
    "motion": ("손 떨림", None, motion, {}),
    "defocus": ("초점 나감", None, lambda p, r: cv2.GaussianBlur(p, (0, 0), r.uniform(2.5, 6)), {}),
    "small": ("작은 사진(700~1100px)", None, small, {}),
    "tiny": ("아주 작은 사진(400~700px)", None, lambda p, r: small(p, r, 400, 700), {}),
    "jpeg": ("심하게 압축", None, lambda p, r: jpeg(jpeg(p, int(r.integers(8, 25))), 30), {}),
    "warm": ("노란 조명", None, lambda p, r: tint(p, (r.uniform(.35, .6), r.uniform(.75, .9), 1.0)), {}),
    "blue": ("푸른 조명", None, lambda p, r: tint(p, (1.0, r.uniform(.8, .95), r.uniform(.45, .7))), {}),
    "gray": ("흑백 사진·스캔", None, lambda p, r: cv2.cvtColor(cv2.cvtColor(p, 6), 8), {}),
    "bw": ("문서 스캔 앱(진한 흑백)", None, lambda p, r: cv2.cvtColor(cv2.adaptiveThreshold(cv2.cvtColor(p, 6), 255, 1, 0, 101, 18), 8), {}),
    "lens": ("렌즈 휘어짐", None, lens, {}),
    "crop": ("가장자리 잘림", None, crop, {}),
    "finger": ("손가락이 가림", None, finger, {}),
    "two": ("다른 카드가 걸침", None, two, {}),
    "crumple": ("구겨지고 말림", crumple, None, {}),
    "stain": ("얼룩·튄 잉크·낙서", stains, None, {}),
    "ghost": ("뒷면 비침", ghost, None, {}),
    "mirror": ("좌우 뒤집힘(셀카)", None, lambda p, r: p[:, ::-1].copy(), {}),
    "worst": ("여러 조건이 겹침", lambda c, r: stains(crumple(c, r), r) if r.random() < .5 else crumple(c, r),
              lambda p, r: [glare, motion, hard_shadow, lambda q, s: small(q, s)][int(r.integers(0, 4))](hard_shadow(p, r), r), dict(hard=True)),
}
# 학생마다 다른 습관: (설명, 종류별 비율). 'one'은 섞지 않고 한 가지로만 칠하는 학생
HABIT = ["mixed", "mixed", "neat", "pencil", "under", "red", "blue", "same", "light"]
READER = None


def start():
    global READER
    cv2.setNumThreads(1)
    READER = Reader(load_card("suneung-korean"))


def make(habit, rng):
    """(칠한 카드, [(종류, 맞는 답)], 명단에서의 이름 번호 또는 None(명단에 없는 학생))"""
    rd = READER
    bw, bh = rd.card["bubble"]
    img, truth = rd.ref.copy(), []
    fav = int(rng.integers(0, 5))
    level = int(rng.integers(120, 170))
    for q in range(rd.nq):
        a, b = (int(v) for v in rng.choice(5, 2, replace=False))
        kind = "normal"
        if habit == "mixed" and rng.random() < .5:
            kind = str(rng.choice(list(KINDS)))
        elif habit in ("pencil", "under"):
            kind = habit
        elif habit == "same" and rng.random() < .85:  # 거의 한 번호로 찍은 학생
            a, b = fav, (fav + 1) % 5
        c = rd.centers[q]
        if habit == "light":
            _mark(img, c[a], bw, bh, rng, level + int(rng.integers(-8, 9)))
        elif habit in ("red", "blue"):
            v = [int(x) for x in ((50, 45, 205) if habit == "red" else (150, 55, 40))]
            spot = c[b] if habit == "red" else c[a]  # 빨간 펜 예비마킹 뒤 다른 칸에 검정으로 최종 답
            cv2.ellipse(img, (int(spot[0]), int(spot[1])), (bw // 2, bh // 2), 0, 0, 360, v, -1 if rng.random() < .5 or habit == "blue" else 2, cv2.LINE_AA)
            if habit == "red":
                _mark(img, c[a], bw, bh, rng, int(rng.integers(20, 60)))
        else:
            draw(img, kind, c[a], c[b], bw, bh, rng)
        truth.append((kind if habit == "mixed" else habit, a + 1 if KINDS[kind][1] == "c" else 0))
    who = int(rng.integers(0, len(ROSTER) + 2))
    name = ROSTER[who] if who < len(ROSTER) else ["김민우", "오세린"][who - len(ROSTER)]  # 뒤의 둘은 명단에 없는 학생
    img = fill_name(img, rd.name_centers, rd.card["name_grid"]["bubble"], names.expected(name), rng)
    return img, truth, who if who < len(ROSTER) else None


def one(job):
    cond, i, seed, save = job
    rng = np.random.default_rng([seed, i, zlib.crc32(cond.encode())])
    habit = HABIT[i % len(HABIT)]
    card, truth, who = make(habit, rng)
    _, before, after, opt = SHOT[cond]
    if before:
        card = before(card, rng)
    photo = photograph(card, rng, **{"tight": True, **opt})
    if after:
        photo = after(photo, rng)
    res, warped = READER.read(photo)
    out = dict(cond=cond, i=i, habit=habit, ok=res["ok"], warn=len(res["warnings"]), n=0, bad=[], asked=0, clean=0, clean_asked=0, name=None)
    if res["ok"]:
        for q, (kind, want) in enumerate(truth):
            got, flag = res["answers"][q], res["flags"].get(str(q + 1))
            out["n"] += 1
            out["asked"] += bool(flag)
            if kind in ("normal", "neat", "red", "blue", "same"):
                out["clean"] += 1
                out["clean_asked"] += bool(flag)
            if got != want and not flag:
                out["bad"].append((q + 1, kind, want, got, res["scores"][q]))
        m = names.match(res["name_marks"], [{"id": k, "name": x} for k, x in enumerate(ROSTER)])
        out["name"] = "ok" if m["student_id"] == who and who is not None else "ask" if m["student_id"] is None else f"{m['level']}:{m['read']}"
    if save and (i == 0 or out["bad"] or (out["name"] or "ok") not in ("ok", "ask")):
        os.makedirs(save, exist_ok=True)
        imwrite_u(os.path.join(save, f"{cond}_{i}.jpg"), photo)
        if warped is not None:
            imwrite_u(os.path.join(save, f"{cond}_{i}_w.jpg"), warped)
    return out


def main():
    args = sys.argv[1:]
    val = lambda k, d: args[args.index(k) + 1] if k in args else d  # noqa: E731
    n = int(args[0]) if args and args[0].isdigit() else 18
    seed, save = int(val("--seed", 1)), val("--save", None)
    conds = val("--only", ",".join(SHOT)).split(",")
    t0 = time.time()
    with ProcessPoolExecutor(max(1, min(14, (os.cpu_count() or 2) - 2)), initializer=start) as ex:
        rows = list(ex.map(one, [(c, i, seed, save) for c in conds for i in range(n)], chunksize=3))
    print(f"{'조건':<14}{'장':>4}{'거부':>5}{'경고':>5}{'문항':>7}{'조용히틀림':>6}{'물어봄':>7}{'멀쩡한칸물어봄':>7}  이름(맞음/물어봄/다른학생)")
    bad = wrong = 0
    for c in conds:
        r = [x for x in rows if x["cond"] == c]
        g = [x for x in r if x["ok"]]
        s = lambda k: sum(x[k] for x in g)  # noqa: E731
        nb = sum(len(x["bad"]) for x in g)
        nm = [x["name"] for x in g]
        other = [x for x in nm if x not in ("ok", "ask")]
        bad += nb
        wrong += len(other)
        print(f"{SHOT[c][0]:<14}{len(r):>4}{len(r) - len(g):>5}{sum(bool(x['warn']) for x in g):>5}{s('n'):>7}{nb:>8}{s('asked') / max(1, s('n')):>9.1%}"
              f"{s('clean_asked') / max(1, s('clean')):>10.1%}     {nm.count('ok')}/{nm.count('ask')}/{len(other)} {other[:3] or ''}")
    print("습관별 물어본 비율: " + " · ".join(
        f"{h} {sum(x['asked'] for x in r) / max(1, sum(x['n'] for x in r)):.1%}" for h in dict.fromkeys(HABIT)
        for r in [[x for x in rows if x["habit"] == h]]))
    for x in rows:
        for b in x["bad"][:4]:
            print(f"  틀림 {x['cond']}#{x['i']} {x['habit']} 경고{x['warn']} Q{b[0]} {b[1]}: {b[2]}->{b[3]} {b[4]}" + (f" 외 {len(x['bad']) - 4}" if b is x["bad"][3 if len(x['bad']) > 3 else 0] and len(x["bad"]) > 4 else ""))
    print(f"사진 {len(rows)}장 · 읽은 문항 {sum(x['n'] for x in rows)}개 · 조용히 틀림 {bad} · 다른 학생 {wrong} · {time.time() - t0:.0f}초")
    return 1 if bad or wrong else 0


if __name__ == "__main__":
    sys.exit(main())
