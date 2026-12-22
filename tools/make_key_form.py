"""정답이 채워진 답지 PDF로 '사진으로 읽을 답지 모양'을 등록한다. 답지 모양이 바뀌었을 때 한 번만 실행한다.

실행: python tools/make_key_form.py <채운 답지 PDF> <양식 폴더 이름> ["화면에 보일 이름"]      필요: pip install pymupdf
번호·정답·배점 표로 된 답지면 된다. 정답과 배점 글자를 지운 그림(blank.png)과 칸 위치(form.json),
시험용 글자 조각(cells.npz)을 forms/<양식 폴더 이름>/ 에 만든다. 회차마다 바뀌는 머리말과 표 아래 글은 지운다.
"""
import io
import json
import os
import sys

import cv2
import fitz
import numpy as np
import pypdf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from omr import keypdf  # noqa: E402
from omr.cards import ROOT  # noqa: E402

W = 2400


def main():
    path, form_id = sys.argv[1], sys.argv[2]
    data = open(path, "rb").read()
    answers, points = keypdf.read_key_pdf(data, 45)
    assert all(answers) and all(points), "정답과 배점이 모두 채워진 답지여야 합니다."
    page = pypdf.PdfReader(io.BytesIO(data)).pages[0]
    pw, ph = float(page.mediabox[2]), float(page.mediabox[3])
    S = W / pw
    tokens = keypdf._tokens(page)
    px = lambda x, y: (x * S, (ph - y) * S)  # noqa: E731  PDF 좌표 -> 그림 좌표
    marks = sorted((t for t in tokens if len(t[0]) == 1 and t[0] in keypdf.CIRCLED), key=lambda t: t[1])
    assert len(marks) == 45, f"동그라미 정답 {len(marks)}개"
    cols = []
    for t in marks:  # 가로 위치가 같은 것끼리 한 단
        if cols and abs(cols[-1][0][1] - t[1]) < 5:
            cols[-1].append(t)
        else:
            cols.append([t])
    order = [t for c in cols for t in sorted(c, key=lambda t: -t[2])]
    assert [int(keypdf.CIRCLED[t[0]]) for t in order] == answers, "칸 순서가 읽은 정답과 다릅니다."
    nums = [t for t in tokens if t[0].isdigit()]
    near = lambda t, lo, hi: min((n for n in nums if lo < n[1] - t[1] < hi and abs(n[2] - t[2]) < 4), key=lambda n: abs(n[2] - t[2]))  # noqa: E731
    pts, qno = [near(t, 15, 110) for t in order], [near(t, -110, -15) for t in order]
    assert [int(t[0]) for t in pts] == points and [int(t[0]) for t in qno] == list(range(1, 46))
    head = next(t for t in tokens if t[0].replace(" ", "") == "정답" and abs(t[1] - order[0][1]) < 20)
    title = max((t for t in tokens if t[2] > head[2] + 10 and t[3] > 14), key=lambda t: t[3])  # '빠른 정답' 같은 큰 제목

    pix = fitz.open(stream=data, filetype="pdf")[0].get_pixmap(matrix=fitz.Matrix(S, S), alpha=False)
    full = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)[:, :W, ::-1].copy()
    gray = cv2.cvtColor(full, cv2.COLOR_BGR2GRAY)

    def ink(t, half=34):  # 글자의 실제 잉크 네모 (x0, y0, x1, y1)
        cx, cy = (int(v) for v in px(t[1], t[2]))
        ys, xs = np.nonzero(gray[cy - half:cy + half, cx - half:cx + half] < 140)
        return cx - half + xs.min(), cy - half + ys.min(), cx - half + xs.max() + 1, cy - half + ys.max() + 1

    a_box, p_box = [ink(t) for t in order], [ink(t) for t in pts]
    step = float(np.median(np.diff([(b[1] + b[3]) / 2 for b in a_box[:len(cols[0])]])))
    blocks, q, rows_y = [], 0, []
    for c in cols:
        n = len(c)
        ax = float(np.mean([(b[0] + b[2]) / 2 for b in a_box[q:q + n]]))
        bx = float(np.mean([(b[0] + b[2]) / 2 for b in p_box[q:q + n]]))
        y0, y1 = (a_box[q][1] + a_box[q][3]) / 2, (a_box[q + n - 1][1] + a_box[q + n - 1][3]) / 2
        blocks.append({"q_start": q + 1, "q_end": q + n, "q_axis": "y", "first": [round(ax, 1), round(y0, 1)], "last": [round(bx, 1), round(y1, 1)]})
        q += n
    pitch = blocks[0]["last"][0] - blocks[0]["first"][0]
    cw, ch = int(pitch * 0.8), int(step - 8)
    to_num = blocks[0]["first"][0] - px(qno[0][1], 0)[0]
    to_head = blocks[0]["first"][1] - px(0, head[2])[1]

    # 시험용 조각: 숫자마다 실제 글자 그림 하나씩 (정답 1~5, 배점 2·3)
    cut = lambda b: gray[int((b[1] + b[3]) / 2 - ch / 2):int((b[1] + b[3]) / 2 + ch / 2), int((b[0] + b[2]) / 2 - cw / 2):int((b[0] + b[2]) / 2 + cw / 2)].copy()  # noqa: E731
    cells = {f"a{d}": cut(a_box[answers.index(d)]) for d in range(1, 6)}
    cells.update({f"p{d}": cut(p_box[points.index(d)]) for d in (2, 3)})

    blank = full.copy()
    for b in a_box + p_box:  # 정답과 배점 글자 지우기
        blank[b[1] - 8:b[3] + 8, b[0] - 8:b[2] + 8] = blank[b[1] - 10, b[0] - 10]
    blank[:int(px(0, title[2] + title[3])[1])] = 255  # 회차·수준이 적힌 머리말
    blank[int(max(b["last"][1] for b in blocks) + step * 0.75):] = 255  # 표 아래 글

    out = os.path.join(ROOT, "forms", form_id)
    os.makedirs(out, exist_ok=True)
    cv2.imencode(".png", blank)[1].tofile(os.path.join(out, "blank.png"))
    np.savez_compressed(os.path.join(out, "cells.npz"), **cells)
    form = {"name": sys.argv[3] if len(sys.argv) > 3 else form_id, "order": 1, "ref_image": "blank.png", "width": W, "height": blank.shape[0],
            "num_questions": 45, "num_choices": 2, "bubble": [40, 40], "blocks": blocks, "cell": [[cw, ch], [cw, ch]],
            # 한 단의 영역: 첫 정답 칸에서 번호 칸·제목 줄·배점 칸·맨 아랫줄까지의 거리
            "region": [round(to_num + 70), round(to_head + 50), round(cw * 0.55), round(step * 0.6)],
            "row": [round(to_num + 55), round(cw * 0.55)]}
    with open(os.path.join(out, "form.json"), "w", encoding="utf-8") as f:
        json.dump(form, f, ensure_ascii=False, indent=1)
    print("만듦:", out, blank.shape, "칸", form["cell"], "줄 간격", round(step, 1), "영역", form["region"], form["row"])
    print("단", [(b["q_start"], b["q_end"], b["first"], b["last"]) for b in blocks])


if __name__ == "__main__":
    main()
