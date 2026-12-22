"""답지 양식(번호·정답·배점 표)을 찍은 사진에서 인쇄체 숫자를 읽는다. AI를 쓰지 않는다.

흐름: 학생 카드와 같은 방법으로 사진을 반듯하게 펴기 -> 칸마다 숫자 떼어 내기 -> 여러 글꼴의 숫자 견본과 비교
견본과 충분히 닮지 않았거나 두 숫자가 비슷하게 닮았으면 읽지 않고 비워 둔다(선생님에게 묻는다).
"""
import json
import os

import cv2
import numpy as np

from .cards import ROOT
from .reader import Reader

FORM_DIR = os.path.join(ROOT, "forms", "answer-a4")
SIZE = 32        # 견본 한 변
TALL = 24        # 견본 안에서 숫자 높이


def normalize(gray):
    """숫자만 꽉 차게 잘라낸 그림(0~1, 잉크가 1)을 같은 크기의 견본 형태로."""
    h, w = gray.shape
    s = TALL / h
    nw = max(1, int(round(w * s)))
    if nw > SIZE - 2:
        s, nw = (SIZE - 2) / w, SIZE - 2
    nh = max(1, int(round(h * s)))
    small = cv2.resize(gray.astype(np.float32), (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    out = np.zeros((SIZE, SIZE), np.float32)
    y, x = (SIZE - nh) // 2, (SIZE - nw) // 2
    out[y:y + nh, x:x + nw] = small
    out = cv2.GaussianBlur(out, (0, 0), 1.0)
    out -= out.mean()
    return (out / (np.linalg.norm(out) + 1e-6)).ravel()


def glyph_box(binary):
    """글자 조각들을 왼쪽부터 묶은 네모 목록 [(x0, y0, x1, y1)]. 위아래로 겹치는 조각은 한 글자로 본다."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    h, w = binary.shape
    boxes = []
    for x, y, bw, bh, area in stats[1:n]:
        edge = x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1
        if edge and (bw < 0.12 * w or bh < 0.16 * h or bw > 0.8 * w or bh > 0.8 * h):  # 칸 테두리 선이 걸린 것
            continue
        if area < 6:
            continue
        boxes.append([x, y, x + bw, y + bh])
    if not boxes:
        return []
    tall = max(b[3] - b[1] for b in boxes)
    boxes = sorted(b for b in boxes if b[3] - b[1] > 0.2 * tall or b[2] - b[0] > 0.2 * tall)
    out = [boxes[0]]
    for b in boxes[1:]:
        last = out[-1]
        if b[0] <= last[2]:
            out[-1] = [min(last[0], b[0]), min(last[1], b[1]), max(last[2], b[2]), max(last[3], b[3])]
        else:
            out.append(b)
    return out


def form_dirs():
    """등록된 답지 모양들의 폴더. 요즘 쓰는 모양(order가 작은 것)부터."""
    found = []
    base = os.path.join(ROOT, "forms")
    for name in sorted(os.listdir(base)):
        path = os.path.join(base, name, "form.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                found.append((json.load(f).get("order", 9), name))
    return [os.path.join(base, name) for _, name in sorted(found)]


def read_key_photo(readers, img):
    """등록된 답지 모양을 차례로 대 본다. 맞는 모양이 읽은 결과를, 없으면 가장 알맞은 안내를 돌려준다."""
    tried = [r.read_key(img) for r in readers[:1]]
    for r in readers[1:]:
        if tried[-1][0]["ok"]:
            break
        tried.append(r.read_key(img))
    ok = [t for t in tried if t[0]["ok"]]
    if ok:
        return max(ok, key=lambda t: sum(bool(a) for a in t[0]["answers"]))
    return next((t for t in tried if t[0].get("unclear")), tried[0])


class FormReader(Reader):
    def __init__(self, form_dir=FORM_DIR):
        with open(os.path.join(form_dir, "form.json"), encoding="utf-8") as f:
            form = json.load(f)
        form["dir"] = form_dir
        super().__init__(form)
        data = np.load(os.path.join(FORM_DIR, "digits.npz"))
        self.samples, self.labels = data["samples"].astype(np.float32), data["labels"]
        self.sets = data["sets"]  # 같은 글꼴·같은 흐림끼리의 묶음 번호
        self.cell = form["cell"]  # [[정답 칸 너비, 높이], [배점 칸 너비, 높이]]
        self.region = form.get("region", [300, 170, 85, 65])  # 정답 칸에서 번호 칸·제목 줄·배점 칸 끝·아랫줄까지
        self.row = form.get("row", [205, 82])                 # 한 줄에서 번호 칸·배점 칸 끝까지

    def _region(self, pts):  # 문항 번호 칸부터 배점 칸까지, 제목 줄 포함
        left, top, right, bottom = self.region
        return pts[:, 0].min() - left, pts[:, 1].min() - top, pts[:, 0].max() + right, pts[:, 1].max() + bottom

    def _glyph(self, flat, center, size):
        """칸에서 숫자 하나를 떼어 견본 형태로. 빈칸이거나 글자가 하나로 떨어지지 않으면 None."""
        w, h = size
        x0, y0 = int(round(center[0] - w / 2)) + 5, int(round(center[1] - h / 2)) + 5
        ink = np.clip(1.0 - flat[y0:y0 + int(h) - 10, x0:x0 + int(w) - 10], 0, 1)
        peak = float(np.percentile(ink[6:-6, 8:-8], 99.5)) if ink.size else 0.0
        if peak < 0.22:
            return None
        boxes = glyph_box((ink > 0.5 * peak).astype(np.uint8))
        if not boxes:
            return None
        faint = glyph_box((cv2.GaussianBlur(ink, (0, 0), 1.2) > 0.22 * peak).astype(np.uint8))  # 가는 동그라미 선까지
        inner = self._inside_circle(ink / peak, faint) if faint else None
        if inner is not None:  # ①처럼 동그라미 안에 든 숫자
            ink, boxes = inner
        if len(boxes) != 1:
            return None
        gx0, gy0, gx1, gy1 = boxes[0]
        if gy1 - gy0 < 0.12 * h or gx0 <= 1 or gy0 <= 1 or gx1 >= ink.shape[1] - 1 or gy1 >= ink.shape[0] - 1:
            return None
        scale = 1.0 if inner is not None else peak
        return normalize(np.clip((ink[gy0:gy1, gx0:gx1] / scale - 0.15) / 0.7, 0, 1)), self._faint_beside(ink / scale, boxes[0])

    @staticmethod
    def _blown(flat, gray, center, size):
        """이 칸이 너무 밝게 찍혀 바탕이 하얗게 날아가고 글자도 옅어졌는가. 스캔본은 바탕이 희어도 글자가 진하다."""
        x, y, w, h = int(center[0]), int(center[1]), int(size[0] * 0.38), int(size[1] * 0.38)
        box = (slice(max(0, y - h), y + h), slice(max(0, x - w), x + w))
        return bool(gray[box].size) and float((gray[box] >= 252).mean()) > 0.5 and float(np.percentile(1 - flat[box], 99.5)) < 0.75

    @staticmethod
    def _faint_beside(ink, box):
        """숫자 왼쪽에 옅은 획이 더 있는가. 사진이 밝거나 흔들려 가는 획이 흐려지면 4의 세로획만 남아 1로 보인다."""
        x0, y0, x1, y1 = box
        tall = y1 - y0
        soft = cv2.GaussianBlur(ink.astype(np.float32), (0, 0), max(1.2, 0.04 * tall))
        noise = soft[:, np.r_[0:max(1, x0 - tall), min(soft.shape[1] - 1, x1 + tall):soft.shape[1]]]  # 숫자에서 먼 바탕
        line = max(0.07, float(np.median(noise) + 5 * np.median(np.abs(noise - np.median(noise)))))
        side = soft[y0:y1, max(0, x0 - int(0.55 * tall)):max(0, x0 - max(3, int(0.15 * tall)))]
        return bool(side.size) and float((side > line).any(axis=0).sum()) > 0.12 * tall

    @staticmethod
    def _inside_circle(ink, boxes):
        """동그라미로 둘러싸였으면 (동그라미를 지운 그림, 안쪽 글자 네모 목록)."""
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        if not 0.85 < (x1 - x0) / (y1 - y0) < 1.18:
            return None
        yy, xx = np.mgrid[0:ink.shape[0], 0:ink.shape[1]]
        dx, dy = (xx - (x0 + x1 - 1) / 2) / ((x1 - x0) / 2), (yy - (y0 + y1 - 1) / 2) / ((y1 - y0) / 2)
        r, turn = np.hypot(dx, dy), ((np.arctan2(dy, dx) + np.pi) / (2 * np.pi) * 24).astype(int) % 24
        rim = (r > 0.82) & (r < 1.12) & (cv2.GaussianBlur(ink.astype(np.float32), (0, 0), 1.2) > 0.2)
        if len(np.unique(turn[rim])) < 21:
            return None
        inside = np.where(r < 0.78, ink, 0)
        return inside, glyph_box((inside > 0.5 * max(inside.max(), 1e-6)).astype(np.uint8))

    min_sim = 0.90
    min_margin = 0.10
    max_odd = 0.03       # 같은 답지의 다른 숫자들보다 이만큼 넘게 덜 닮았으면 묻는다
    max_grain = 0.02     # 어두운 곳에서 찍어 생긴 잡음

    def _read_cells(self, flat, centers, gray):
        """[(정답, 배점)]. 확실하지 않으면 None."""
        self.trace = []  # 시험용: 칸마다 (문항, 종류, 숫자, 닮은 정도, 2등과의 차이)
        glyphs = {(q, k): g for q in range(self.nq) for k in (0, 1)
                  for g in [self._glyph(flat, centers[q, k], self.cell[k])] if g is not None}
        out = [[None, None] for _ in range(self.nq)]
        if not glyphs:
            return out
        sims = self.samples @ np.array([g for g, _ in glyphs.values()]).T  # 견본 x 칸
        # 답지 한 장은 글꼴과 흐린 정도가 하나다. 전체 칸과 가장 닮은 견본 묶음 몇 개만 남겨 비교한다
        sets = np.unique(self.sets)
        fit = [np.sort(sims[self.sets == v].max(axis=0))[len(glyphs) // 10:].mean() for v in sets]
        use = np.isin(self.sets, sets[np.argsort(fit)[::-1][:3]])
        usual = float(np.median(sims[use].max(axis=0)))  # 이 답지의 숫자들이 보통 닮은 정도
        for i, ((q, k), (_, more)) in enumerate(glyphs.items()):
            best = np.array([sims[use & (self.labels == d), i].max() for d in range(10)])
            digit = int(np.argmax(best))
            allowed = (1, 2, 3, 4, 5) if k == 0 else (2, 3)
            rival = max(best[d] for d in allowed if d != digit)
            # 옆에 옅은 획이 남아 있거나, 사진이 하얗게 날아가 글자까지 옅으면 4의 세로획만 남은 것일 수 있다
            if digit == 1 and (more or self._blown(flat, gray, centers[q, k], self.cell[k])):
                continue
            if digit in allowed and best[digit] >= max(self.min_sim, usual - self.max_odd) and best[digit] - rival >= self.min_margin:
                out[q][k] = digit
            self.trace.append((q, k, digit, float(best[digit]), float(best[digit] - rival)))
        return out

    def _covered(self, gray, shifts):
        """문항마다 인쇄된 번호와 칸 선이 제자리에 있는지 본다. 다른 종이나 손이 덮은 문항 번호(0부터)들을 돌려준다."""
        pmap, out = self._print_map(gray), set()
        half = self.cell[0][1] / 2 + 6
        for q in range(self.nq):
            (ax, ay), (px, _) = self.centers[q]
            dx, dy, val = self._locate(pmap, (ax - self.row[0], ay - half, px + self.row[1], ay + half), 30, 30)
            if val < 0.5 or max(abs(dx - shifts[q][0]), abs(dy - shifts[q][1])) > 12:
                out.add(q)
        return out

    def read_key(self, img):
        """(결과 dict, 펴진 답지 이미지). 결과: ok, error, answers, points, warnings"""
        res, warped = self.read(img)
        if not res["ok"] or res["loose"]:  # 답지가 틀리면 반 전체가 틀리므로, 칸 위치가 조금이라도 불확실하면 다시 찍게 한다
            return {"ok": False, "error": "답지 양식을 사진에서 찾지 못했습니다. 답지 한 장이 화면에 가득 차게, 바로 위에서 다시 찍어 주세요."}, None
        gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
        bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))
        flat = cv2.divide(gray, cv2.GaussianBlur(bg, (0, 0), 20), scale=255).astype(np.float32) / 255
        centers = np.array(res["centers"], np.float32)
        cells = self._read_cells(flat, centers, gray)
        fine = gray.astype(np.float32)
        grain = float(np.median(np.abs(fine[1:] - fine[:-1])) / max(1.0, np.percentile(fine, 90)))
        found, read = len(self.trace), sum(v is not None for c in cells for v in c)
        if grain > self.max_grain or (found >= 20 and read < found * 2 / 3):  # 답지가 틀리면 반 전체가 틀리므로 추측하지 않는다
            return {"ok": False, "unclear": True, "error": ("답지 사진이 너무 어둡습니다. 밝은 곳에서" if grain > self.max_grain else "답지 숫자가 또렷하지 않습니다. 초점을 맞추고 흔들리지 않게")
                    + " 다시 찍어 주세요. 계속 안 되면 '답지 사진 없이 넣기'로 직접 넣을 수 있습니다."}, None
        hidden = self._covered(gray, centers[:, 0] - self.centers[:, 0])
        cells = [[None, None] if q in hidden else c for q, c in enumerate(cells)]
        return {"ok": True, "error": None, "warnings": res["warnings"],
                "answers": [a if a in (1, 2, 3, 4, 5) else 0 for a, _ in cells],
                "points": [p if p in (2, 3) else None for _, p in cells]}, warped
