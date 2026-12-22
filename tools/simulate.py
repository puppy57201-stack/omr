"""칠한 카드와 '휴대폰으로 찍은 듯한' 사진을 합성한다 (판독 엔진 검증용)."""
import cv2
import numpy as np

KINDS = ["one"] * 38 + ["blank", "multi", "faint", "erased"]


def make_truth(rng, nq=45, special=True):
    """문항별 (종류, 정답 선지, 보조 선지)."""
    truth = []
    for _ in range(nq):
        kind = rng.choice(KINDS) if special else "one"
        c = int(rng.integers(1, 6))
        other = int(rng.choice([x for x in range(1, 6) if x != c]))
        truth.append((str(kind), c, other))
    return truth


def _mark(img, center, bw, bh, rng, value):
    ax = (max(2, int(bw / 2 * rng.uniform(0.85, 1.08))), max(2, int(bh / 2 * rng.uniform(0.85, 1.08))))
    c = (int(center[0] + rng.integers(-2, 3)), int(center[1] + rng.integers(-2, 3)))
    cv2.ellipse(img, c, ax, float(rng.uniform(-8, 8)), 0, 360, (value, value, value), -1, cv2.LINE_AA)


def fill_card(blank, centers, bubble, truth, rng):
    img = blank.copy()
    bw, bh = bubble
    for q, (kind, c, other) in enumerate(truth):
        if kind == "blank":
            continue
        if kind == "faint":      # 흐리게 칠함
            _mark(img, centers[q, c - 1], bw, bh, rng, int(rng.integers(140, 175)))
            continue
        if kind == "erased":     # 다른 칸을 지운 흔적
            layer = img.copy()
            _mark(layer, centers[q, other - 1], bw, bh, rng, int(rng.integers(175, 205)))
            img = cv2.addWeighted(layer, 0.7, img, 0.3, 0)
        _mark(img, centers[q, c - 1], bw, bh, rng, int(rng.integers(20, 60)))
        if kind == "multi":
            _mark(img, centers[q, other - 1], bw, bh, rng, int(rng.integers(20, 60)))
    return cv2.GaussianBlur(img, (0, 0), 0.6)


def fill_name(img, centers, bubble, rows, rng):
    """성명 칸 칠하기. rows: 열마다 줄 번호(1부터, 0 = 빈칸)."""
    img = img.copy()
    for col, r in enumerate(rows):
        if r:
            _mark(img, centers[r - 1, col], bubble[0], bubble[1], rng, int(rng.integers(20, 60)))
    return cv2.GaussianBlur(img, (0, 0), 0.6)


def photograph(card_img, rng, out_size=(2400, 1800), hard=False, tight=False):
    """카드를 책상 위에 놓고 찍은 사진을 흉내 낸다. tight = 카드로 화면을 가득 채워 찍음(여백이 조금 잘리기도 함)."""
    ow, oh = out_size
    ch, cw = card_img.shape[:2]
    # 책상 배경
    base = np.array(rng.choice([[60, 90, 130], [90, 90, 95], [40, 45, 50], [120, 140, 160], [200, 205, 210]]), np.float32)
    low = cv2.resize(rng.normal(0, 1, (oh // 60, ow // 60, 1)).astype(np.float32), (ow, oh), interpolation=cv2.INTER_CUBIC)
    bg = base[None, None, :] + low[:, :, None] * 12 + rng.normal(0, 4, (oh, ow, 3))
    bg = np.clip(bg, 0, 255).astype(np.uint8)

    quarter = int(rng.integers(0, 4))
    if tight:
        quarter = int(rng.choice([0, 2]))
    ang = np.deg2rad(quarter * 90 + (rng.uniform(-1.5, 1.5) if tight else rng.uniform(-10, 10)))
    fit_w = ow if quarter % 2 == 0 else oh
    scale = fit_w * (rng.uniform(0.97, 1.03) if tight else rng.uniform(0.62, 0.86)) / cw
    pts = np.float32([[-cw / 2, -ch / 2], [cw / 2, -ch / 2], [cw / 2, ch / 2], [-cw / 2, ch / 2]]) * scale
    rot = np.float32([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    jitter = 0.012 if tight else 0.06 if hard else 0.035
    dst = pts @ rot.T + rng.uniform(-1, 1, (4, 2)) * jitter * cw * scale
    slide = 0.008 if tight else 0.04
    dst += (ow / 2 + rng.uniform(-slide, slide) * ow, oh / 2 + rng.uniform(-slide, slide) * oh)
    src = np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]])
    M = cv2.getPerspectiveTransform(src, dst.astype(np.float32))
    warped = cv2.warpPerspective(card_img, M, (ow, oh), flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full((ch, cw), 255, np.uint8), M, (ow, oh))
    # 카드 그림자
    shadow = cv2.GaussianBlur(cv2.warpAffine(mask, np.float32([[1, 0, 14], [0, 1, 18]]), (ow, oh)), (0, 0), 12)
    photo = bg.astype(np.float32) * (1 - shadow[:, :, None] / 255.0 * 0.45)
    a = (mask[:, :, None] / 255.0)
    photo = photo * (1 - a) + warped.astype(np.float32) * a

    # 조명 기울기와 그림자 얼룩
    yy, xx = np.mgrid[0:oh, 0:ow].astype(np.float32)
    th = rng.uniform(0, 2 * np.pi)
    grad = (np.cos(th) * (xx / ow - 0.5) + np.sin(th) * (yy / oh - 0.5))
    lo = 0.45 if hard else 0.30
    light = 1.0 - rng.uniform(0.1, lo) * (grad - grad.min()) / (grad.max() - grad.min())
    if rng.random() < (0.9 if hard else 0.5):
        cx, cy, r = rng.uniform(0.2, 0.8) * ow, rng.uniform(0.2, 0.8) * oh, rng.uniform(0.2, 0.45) * ow
        blob = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r)))
        light *= 1.0 - rng.uniform(0.15, 0.35) * blob
    photo *= light[:, :, None] * rng.uniform(0.85, 1.0)
    photo *= np.array([rng.uniform(0.92, 1.0), rng.uniform(0.95, 1.0), 1.0], np.float32)  # 약한 색온도

    photo = cv2.GaussianBlur(photo, (0, 0), rng.uniform(0.4, 2.4 if hard else 1.5))
    photo += rng.normal(0, rng.uniform(2, 6), photo.shape)
    photo = np.clip(photo, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(55 if hard else 70, 92))])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)
