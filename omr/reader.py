"""영상처리 OMR 판독.

흐름: 사진 -> 카드 위치 찾아 반듯하게 펴기 -> 칸 위치 미세 보정 -> 칸별 진하기 측정 -> 문항별 판정
"""
import os

import cv2
import numpy as np

from .cards import bubble_centers, name_centers
from .names import ROWS as NAME_ROWS

BLANK = 0    # 무응답
MULTI = -1   # 이중 마킹


def imread_u(path, flags=cv2.IMREAD_COLOR):
    """한글 경로에서도 동작하는 imread."""
    data = np.fromfile(path, dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def imwrite_u(path, img, params=None):
    ext = os.path.splitext(path)[1] or ".jpg"
    ok, buf = cv2.imencode(ext, img, params or [])
    if not ok:
        raise IOError("이미지를 저장하지 못했습니다: " + path)
    buf.tofile(path)


def decode_image(data: bytes):
    arr = np.frombuffer(data, dtype=np.uint8)
    if arr.size == 0:
        return None
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def _odd(n):
    n = int(round(n))
    return n if n % 2 == 1 else n + 1


def _order_quad(pts):
    """네 점을 좌상, 우상, 우하, 좌하 순으로 정렬."""
    pts = np.asarray(pts, np.float32).reshape(4, 2)
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]          # 시계 방향(화면 좌표계)
    start = np.argmin(pts.sum(axis=1))  # 좌상 = x+y 최소
    return np.roll(pts, -start, axis=0)


class Reader:
    def __init__(self, card):
        self.card = card
        self.W = int(card["width"])
        self.H = int(card["height"])
        self.nq = int(card["num_questions"])
        self.nc = int(card["num_choices"])
        self.bw, self.bh = card["bubble"]
        self.centers = bubble_centers(card)
        self.name_centers = name_centers(card)  # 성명 마킹 칸이 없는 양식이면 None
        p = card.get("params", {})
        self.t_high = float(p.get("t_high", 0.30))
        self.t_low = float(p.get("t_low", 0.12))
        self.roi_scale = float(p.get("roi_scale", 0.72))
        self.t_name = float(p.get("t_name", 0.22))
        self.ink_channel = card.get("ink_channel", "gray")

        ref = imread_u(os.path.join(card["dir"], card.get("ref_image", "blank.png")))
        if ref is None:
            raise IOError("기준 이미지(blank.png)를 읽지 못했습니다.")
        if ref.shape[1] != self.W or ref.shape[0] != self.H:
            ref = cv2.resize(ref, (self.W, self.H), interpolation=cv2.INTER_AREA)
        self.ref = ref
        self.ref_gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
        self.ref_map = self._print_map(self.ref_gray)
        pitch = np.abs(self.centers[0, -1] - self.centers[0, 0]).max() / max(1, self.nc - 1)
        step = np.abs(self.centers[1, 0] - self.centers[0, 0]).max()
        self.reach = (int(1.5 * pitch), int(1.5 * step))  # 한 칸, 한 줄 밀린 자리까지 살펴보는 범위
        self.ref_sharp = self._sharpness(self.ref_gray)
        self.warn_sharp = float(p.get("warn_sharp", 0.006))
        self.warn_match = float(p.get("warn_match", 0.50))
        self.min_match = float(p.get("min_match", 0.35))
        self.max_off = 0.5 * self.bw  # 다시 맞춘 뒤에도 이보다 어긋나 있으면 읽지 않는다

        self.sift = cv2.SIFT_create(nfeatures=5000)
        self.ref_kp, self.ref_des, self.ref_s = self._features(self.ref_gray, 1400)
        self.ref_thumb = self._thumb(self.ref_gray)

    # ---------- 카드 펴기 ----------
    def _features(self, gray, max_side):
        h, w = gray.shape[:2]
        s = min(1.0, max_side / max(h, w))
        small = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
        kp, des = self.sift.detectAndCompute(small, None)
        return kp, des, s

    @staticmethod
    def _thumb(gray, w=240):
        h = max(8, int(round(gray.shape[0] * w / gray.shape[1])))
        t = cv2.resize(gray, (w, h), interpolation=cv2.INTER_AREA)
        t = cv2.GaussianBlur(t, (0, 0), 1.2).astype(np.float32)
        return (t - t.mean()) / (t.std() + 1e-6)

    @staticmethod
    def _sharpness(gray):
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    def _register_features(self, img):
        """인쇄 무늬의 특징점을 기준 이미지와 맞춰 카드를 편다. 회전·원근·배경에 강하다."""
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        kp, des, s = self._features(gray, 1600)
        if des is None or self.ref_des is None or len(kp) < 30:
            return None
        matches = cv2.BFMatcher(cv2.NORM_L2).knnMatch(des, self.ref_des, k=2)
        near = {}  # 기준의 한 점에는 가장 닮은 짝 하나만. 표처럼 닮은 칸이 많으면 한곳으로 몰려 엉뚱하게 맞는다
        for m, n in (p for p in matches if len(p) == 2):
            if m.distance < 0.75 * n.distance and (m.trainIdx not in near or m.distance < near[m.trainIdx].distance):
                near[m.trainIdx] = m
        good = list(near.values())
        src = np.float32([kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst = np.float32([self.ref_kp[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        s_photo = np.diag([s, s, 1.0])
        s_ref_inv = np.diag([1 / self.ref_s, 1 / self.ref_s, 1.0])
        for _ in range(4):  # 카드 모양이 나오지 않으면 그 짝들을 빼고 다시 맞춰 본다
            if len(src) < 20:
                break
            Hm, mask = cv2.findHomography(src, dst, cv2.RANSAC, 3.0, maxIters=5000, confidence=0.999)
            if Hm is None or int(mask.sum()) < 18:
                break
            M = s_ref_inv @ Hm @ s_photo  # 원본 사진 -> 기준 좌표
            if self._plausible(M, img.shape):
                return [(M, int(mask.sum()))]
            keep = mask.ravel() == 0
            src, dst = src[keep], dst[keep]
        return None

    def _plausible(self, M, shape):
        """이 변환이면 카드 네 모서리가 사진에서 알맞은 크기의 볼록 사각형이 되는가."""
        try:
            Minv = np.linalg.inv(M)
        except np.linalg.LinAlgError:
            return False
        corners = np.float32([[0, 0], [self.W, 0], [self.W, self.H], [0, self.H]]).reshape(-1, 1, 2)
        quad = cv2.perspectiveTransform(corners, Minv).reshape(4, 2).astype(np.float32)
        if not np.isfinite(quad).all() or not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
            return False
        return 0.03 < cv2.contourArea(quad) / (shape[0] * shape[1]) < 4

    def _register_contour(self, img):
        """예비 방법: 배경보다 밝은 가장 큰 사각형을 카드로 본다."""
        h, w = img.shape[:2]
        s = min(1.0, 1000 / max(h, w))
        small = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        quads = [np.float32([[0, 0], [w, 0], [w, h], [0, h]])]  # 카드로 가득 채워 찍은 사진
        cnt = max(contours, key=cv2.contourArea) if contours else None
        if cnt is not None and cv2.contourArea(cnt) >= 0.15 * small.shape[0] * small.shape[1]:
            approx = cv2.approxPolyDP(cnt, 0.02 * cv2.arcLength(cnt, True), True)
            quad = approx.reshape(-1, 2) if len(approx) == 4 else cv2.boxPoints(cv2.minAreaRect(cnt))
            quads.append(_order_quad(quad) / s)

        dst = np.float32([[0, 0], [self.W, 0], [self.W, self.H], [0, self.H]])
        found = []
        for quad in quads:
            for turn in (quad, quad[[1, 0, 3, 2]]):  # 뒤의 것은 좌우가 뒤집힌 사진
                for k in range(4):  # 네 방향을 모두 시도해 기준 이미지와 닮은 순서로 고른다
                    M = cv2.getPerspectiveTransform(np.roll(turn, -k, axis=0).astype(np.float32), dst)
                    warped = cv2.warpPerspective(img, M, (self.W, self.H))
                    t = self._thumb(cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY))
                    found.append((float((t * self.ref_thumb).mean()), M))
        found.sort(key=lambda x: -x[0])
        return [(M, 0) for score, M in found[:4] if score >= 0.15]

    # ---------- 칸 위치 미세 보정 ----------
    @staticmethod
    def _print_map(gray):
        """인쇄된 선과 글자만 남긴 그림. 조명 얼룩은 빼고, 진한 사인펜 자국은 눌러 둔다."""
        g = gray.astype(np.float32)
        g = cv2.GaussianBlur(g, (0, 0), 2.0) - cv2.GaussianBlur(g, (0, 0), 14.0)
        return np.clip(g, -14, 14)

    def _locate(self, pmap, box, rx, ry):
        """기준 이미지의 네모(box)가 카드에서 어디에 있는지 ±rx, ±ry 안에서 찾는다. (dx, dy, 일치도)"""
        x0, y0, x1, y1 = [int(v) for v in box]
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(self.W, x1), min(self.H, y1)
        patch = self.ref_map[y0:y1, x0:x1]
        ax0, ay0, ax1, ay1 = x0 - rx, y0 - ry, x1 + rx, y1 + ry
        area = pmap[max(0, ay0):min(self.H, ay1), max(0, ax0):min(self.W, ax1)]
        area = cv2.copyMakeBorder(area, max(0, -ay0), max(0, ay1 - self.H), max(0, -ax0), max(0, ax1 - self.W),
                                  cv2.BORDER_CONSTANT, value=0)
        res = cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED)
        _, val, _, loc = cv2.minMaxLoc(res)
        return float(loc[0] - rx), float(loc[1] - ry), float(val)

    def _region(self, pts):
        # 칸은 일정한 간격으로 반복되므로, 반복되지 않는 문항 번호와 테두리까지 넣어 비교한다
        px = max(self.bw * 2, min(0.6 * np.ptp(pts[:, 0]), 5.5 * self.bw))
        py = self.bh * 3
        return pts[:, 0].min() - px, pts[:, 1].min() - py, pts[:, 0].max() + px, pts[:, 1].max() + py

    def _block_shifts(self, pmap):
        """구역별로 기준 이미지와 겹쳐 보며 남은 어긋남을 잡는다.

        한 칸·한 줄 옆까지 일부러 넓게 찾는다. 가장 잘 맞는 자리가 멀리 있으면 카드가 밀린 것이다."""
        return [self._locate(pmap, self._region(self.centers[b["q_start"] - 1:b["q_end"]].reshape(-1, 2)),
                             self.reach[0], self.reach[1]) for b in self.card["blocks"]]

    def _refine(self, pmap):
        """카드를 조각으로 나눠 각각의 어긋남을 재고, 전체를 다시 맞추는 변환을 구한다."""
        src, dst = [], []
        tw, th = self.W // 6, self.H // 5
        for j in range(9):
            for i in range(11):
                x, y = i * tw // 2, j * th // 2
                if self.ref_map[y:y + th, x:x + tw].std() < 1.5:  # 무늬가 없는 여백
                    continue
                dx, dy, val = self._locate(pmap, (x, y, x + tw, y + th), self.reach[0], self.reach[1])
                if val >= 0.35:
                    src.append((x + tw / 2 + dx, y + th / 2 + dy))
                    dst.append((x + tw / 2, y + th / 2))
        if len(src) < 10:
            return None
        R, mask = cv2.findHomography(np.float32(src).reshape(-1, 1, 2), np.float32(dst).reshape(-1, 1, 2), cv2.RANSAC, 6.0)
        return R if R is not None and int(mask.sum()) >= 10 else None

    # ---------- 진하기 측정 ----------
    def _ink(self, bgr):
        ch = self.ink_channel
        if ch == "r":
            return bgr[:, :, 2]
        if ch == "g":
            return bgr[:, :, 1]
        if ch == "b":
            return bgr[:, :, 0]
        if ch == "max":  # 색 인쇄를 가장 옅게 보는 채널
            return bgr.max(axis=2)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    def _darkness(self, bgr):
        """조명 얼룩을 걷어낸 뒤 0(흰색)~1(검정) 진하기 지도를 만든다."""
        gray = self._ink(bgr)
        k = _odd(max(self.bw, self.bh) * 2.6)
        bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        bg = cv2.GaussianBlur(bg, (0, 0), k / 2)
        flat = cv2.divide(gray, bg, scale=255)
        return 1.0 - flat.astype(np.float32) / 255.0

    def _measure(self, dark, centers, bubble=None):
        bw, bh = bubble or (self.bw, self.bh)
        rw = max(2, int(round(bw * self.roi_scale / 2)))
        rh = max(2, int(round(bh * self.roi_scale / 2)))
        mask = np.zeros((2 * rh + 1, 2 * rw + 1), np.uint8)
        cv2.ellipse(mask, (rw, rh), (rw, rh), 0, 0, 360, 255, -1)
        m = mask > 0
        scores = np.zeros(centers.shape[:2], np.float32)
        for q in range(centers.shape[0]):
            for c in range(centers.shape[1]):
                cx, cy = int(round(centers[q, c, 0])), int(round(centers[q, c, 1]))
                y0, y1, x0, x1 = cy - rh, cy + rh + 1, cx - rw, cx + rw + 1
                if y0 < 0 or x0 < 0 or y1 > self.H or x1 > self.W:
                    continue
                scores[q, c] = float(dark[y0:y1, x0:x1][m].mean())
        return scores

    def _read_name(self, pmap, dark):
        """성명 칸: 열마다 칠해진 줄 번호(1부터). 0 = 빈칸, -1 = 둘 이상 칠함."""
        if self.name_centers is None:
            return None
        dx, dy, val = self._locate(pmap, self._region(self.name_centers.reshape(-1, 2)), self.reach[0], self.reach[1])
        if val < self.min_match or max(abs(dx), abs(dy)) > self.max_off:
            return [-1] * self.name_centers.shape[1]  # 성명 칸 위치가 확실하지 않으면 추측하지 않는다
        scores = self._measure(dark, self.name_centers + (dx, dy), self.card["name_grid"].get("bubble"))
        marks = []
        for col in range(scores.shape[1]):
            v = scores[:NAME_ROWS[col % 3], col]
            v = v - np.median(v)
            order = np.argsort(v)[::-1]
            if v[order[0]] < 0.45 * self.t_name:
                marks.append(0)
            elif v[order[0]] < self.t_name:  # 빈칸이라기엔 진하고 칠했다기엔 옅다. 받침 하나로 다른 학생이 될 수 있으므로 모름으로 둔다
                marks.append(-1)
            elif v[order[1]] >= max(self.t_name, 0.6 * v[order[0]]):
                marks.append(-1)
            else:
                marks.append(int(order[0]) + 1)
        return marks

    def _strike(self, dark, center):
        """칸 바깥 왼쪽과 오른쪽 모두로 뻗은 선의 진하기. X표나 줄로 취소한 칸에서 크다.

        양쪽을 모두 봐야 옆 칸의 X표가 삐져 들어온 것과 구분된다."""
        cx, cy = int(round(center[0])), int(round(center[1]))
        ax, ay = int(round(self.bw * 1.15)), int(round(self.bh * 0.97))
        patch = dark[cy - ay:cy + ay + 1, cx - ax:cx + ax + 1]
        if patch.shape != (2 * ay + 1, 2 * ax + 1):
            return 0.0
        yy, xx = np.mgrid[-ay:ay + 1, -ax:ax + 1]
        ring = (xx / (self.bw * 0.84)) ** 2 + (yy / (self.bh * 0.69)) ** 2 > 1
        return float(min(np.percentile(patch[ring & (xx < 0)], 96), np.percentile(patch[ring & (xx > 0)], 96)))

    def _decide(self, scores, dark, centers, strict=False):
        # 빈 칸의 기본 진하기(인쇄된 테두리·숫자)를 선지별로 추정해 뺀다
        base = np.percentile(scores, 25, axis=0)
        base = np.minimum(base, np.median(base) + 0.05)  # 거의 한 번호로만 칠한 카드에서 칠한 칸을 바탕으로 보지 않게
        s = scores - base[None, :]
        strong = s[s > self.t_high]
        t_high, t_low, full = self.t_high, self.t_low, 0.6
        if strong.size >= 5:  # 이 카드의 '꽉 칠한 칸' 진하기에 맞춰 기준 조정
            full = float(np.median(strong))
            t_high = max(self.t_high * 0.6, 0.55 * full)
            t_low = max(self.t_low * 0.6, 0.25 * full)
        answers, flags = [], {}
        for q in range(self.nq):
            row = s[q]
            order = np.argsort(row)[::-1]
            s1, s2 = float(row[order[0]]), float(row[order[1]])
            if s1 < t_low:
                answers.append(BLANK)
                flags[str(q + 1)] = "blank"
            elif s1 >= t_high and s2 >= t_high:
                struck = [self._strike(dark, centers[q, c]) for c in order[:2]]
                third = float(row[order[2]]) if self.nc > 2 else 0.0
                if third < t_low and max(struck) > 0.4 * full and min(struck) < 0.2 * full:
                    answers.append(int(order[int(np.argmin(struck))]) + 1)  # X표로 취소하고 고친 답으로 제안
                    flags[str(q + 1)] = "cancel"
                else:
                    answers.append(MULTI)
                    flags[str(q + 1)] = "multi"
            elif s1 >= max(t_high, (0.85 if strict else 0.66) * full) and s2 < t_low:  # 이 학생의 다른 답만큼 충분히 칠한 한 칸
                answers.append(int(order[0]) + 1)
                if self._strike(dark, centers[q, order[0]]) > 0.4 * full:  # 칠한 칸 위로 X표나 줄이 지나감
                    flags[str(q + 1)] = "struck"
            else:  # 덜 채웠거나 흐리거나, 지운 흔적 등으로 두 번째 칸이 애매함 -> 선생님에게 묻는다
                answers.append(int(order[0]) + 1)
                flags[str(q + 1)] = "unsure"
        return answers, flags, s

    # ---------- 전체 ----------
    def _flatten(self, img, M):
        warped = cv2.warpPerspective(img, M, (self.W, self.H), flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        pmap = self._print_map(gray)
        shifts = self._block_shifts(pmap)
        return {"M": M, "warped": warped, "gray": gray, "map": pmap, "shifts": shifts,
                "match": min(v for _, _, v in shifts), "off": max(max(abs(dx), abs(dy)) for dx, dy, _ in shifts)}

    def read(self, img):
        """사진(BGR) 한 장을 읽는다. (결과 dict, 펴진 카드 이미지 또는 None)을 돌려준다."""
        result = {"ok": False, "error": None, "warnings": [], "method": None}
        if img is None:
            result["error"] = "이미지를 열 수 없습니다. JPG나 PNG로 다시 올려주세요."
            return result, None
        light = float(np.percentile(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 90))
        if light < 120:  # 어두운 사진은 종이가 밝아지도록 올린다(칸의 진하기는 바탕과의 비율로 재므로 그대로다)
            img = cv2.convertScaleAbs(img, alpha=min(8.0, 200 / max(light, 1.0)))
        best = None
        for method, register in (("feature", self._register_features), ("contour", self._register_contour)):
            for reg in register(img) or []:
                fit = self._flatten(img, reg[0])
                for _ in range(3):  # 어긋남이 남아 있으면 조각별로 재서 다시 편다
                    # 윤곽으로 편 후보는 방향이 틀린 것도 섞여 있으므로, 끝까지 다듬은 뒤에 비교한다
                    if fit["off"] <= 0.25 * self.bw and fit["match"] >= (self.warn_match if method == "feature" else 0.8):
                        break
                    R = self._refine(fit["map"])
                    if R is None:
                        break
                    finer = self._flatten(img, R @ fit["M"])
                    if finer["match"] <= fit["match"] and finer["off"] >= fit["off"]:
                        break
                    fit = finer
                if best is None or fit["match"] > best[0]["match"]:
                    best = (fit, method, reg[1])
            if best and best[0]["match"] >= self.warn_match and best[0]["off"] <= self.max_off:
                break
        # 칸 무늬가 기준과 겹치지 않으면 엉뚱한 자리를 읽게 되므로, 추측하지 않고 거부한다
        if best is None or best[0]["match"] < self.min_match or best[0]["off"] > self.max_off:
            result["error"] = "카드를 정확히 맞추지 못했습니다. 카드로 화면을 가득 채워, 바로 위에서 초점을 맞춰 다시 찍어주세요."
            return result, None
        fit, method, inliers = best
        M, warped, gray, shifts = fit["M"], fit["warped"], fit["gray"], fit["shifts"]

        centers = self.centers.copy()
        for b, (dx, dy, _) in zip(self.card["blocks"], shifts):
            centers[b["q_start"] - 1:b["q_end"]] += (dx, dy)

        dark = self._darkness(warped)
        scores = self._measure(dark, centers)
        sharp = self._sharpness(gray) / (self.ref_sharp + 1e-6)
        loose = fit["match"] < self.warn_match
        # 칸 위치가 불확실하거나 흐린 사진에서는 취소 줄 같은 가는 흔적이 안 보이므로 더 엄격하게 본다
        answers, flags, rel = self._decide(scores, dark, centers, strict=loose or sharp < self.warn_sharp)

        if loose:  # 종이가 휘거나 구겨져 칸 위치가 불확실한 구역은 모두 묻는다
            for b, (_, _, val) in zip(self.card["blocks"], shifts):
                if val < self.warn_match:
                    for q in range(b["q_start"], b["q_end"] + 1):
                        flags.setdefault(str(q), "unsure")

        # 가득 채워 찍으면 종이 여백은 잘려도 된다. 칠하는 칸이 잘렸을 때만 알린다.
        need = [centers.reshape(-1, 2)]
        if self.name_centers is not None:
            need.append(self.name_centers.reshape(-1, 2))
        need = np.concatenate([np.vstack(need) + (dx, dy) for dx in (-self.bw, self.bw) for dy in (-self.bh, self.bh)])
        seen = cv2.perspectiveTransform(need.astype(np.float64).reshape(-1, 1, 2), np.linalg.inv(M)).reshape(-1, 2)
        h, w = img.shape[:2]
        out = (seen.min(axis=1) < 0) | (seen[:, 0] > w) | (seen[:, 1] > h)
        cut = out.reshape(4, -1)[:, :self.nq * self.nc].any(axis=0).reshape(self.nq, self.nc).any(axis=1)
        if cut.sum() > self.nq // 5:
            result["error"] = f"답안 칸이 사진 밖으로 많이 잘렸습니다({int(cut.sum())}문항). 카드 전체가 나오게 다시 찍어 주세요."
            return result, None
        for q in np.flatnonzero(cut):  # 잘린 칸에 칠했을 수도 있으므로 반드시 묻는다
            flags.setdefault(str(q + 1), "unsure")
        if out.any():
            result["warnings"].append("답안 칸이나 성명 칸이 사진 밖으로 잘렸습니다. 다시 찍어 주세요.")
        if sharp < self.warn_sharp:
            result["warnings"].append("사진이 흐립니다. 초점을 맞춰 다시 찍는 것을 권합니다.")
        if loose:
            result["warnings"].append("일부 구역의 칸 위치가 잘 맞지 않습니다.")

        doubt = sum(f not in ("blank", "multi") for f in flags.values())
        if doubt > self.nq // 3 and self.name_centers is not None:
            result["warnings"].append(f"애매한 문항이 {doubt}개입니다. 사진이 어둡거나 흐리면 밝은 곳에서 다시 찍어 보세요.")

        result.update({
            "ok": True,
            "method": method,
            "inliers": inliers,
            "loose": loose,
            "sharpness": round(sharp, 4),
            "answers": answers,
            "flags": flags,
            "name_marks": self._read_name(fit["map"], dark),
            "scores": [[round(float(v), 3) for v in row] for row in rel],
            "centers": [[[round(float(x), 1), round(float(y), 1)] for x, y in row] for row in centers],
        })
        return result, warped

    def crop(self, warped, box_key):
        box = self.card.get(box_key)
        if not box or warped is None:
            return None
        x, y, w, h = [int(v) for v in box]
        return warped[max(0, y):y + h, max(0, x):x + w]
