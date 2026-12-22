"""컴퓨터로 채운 답지 PDF에서 정답과 배점을 읽는다. 글자를 그대로 꺼내므로 AI가 필요 없다.

번호·정답·배점 칸이 옆으로 되풀이되는 표를 기준으로 한다. 확실하지 않은 칸은 채우지 않고 비워 돌려준다.
"""
import io
import math
import re

import pypdf
from pypdf._font import Font
from pypdf._text_extraction._layout_mode._text_state_params import TextStateParams
from pypdf.generic import ContentStream

CIRCLED = {c: str(i) for group in ("①②③④⑤", "❶❷❸❹❺", "⓵⓶⓷⓸⓹") for i, c in enumerate(group, 1)}


class KeyPdfError(Exception):
    pass


def _mul(m, n):
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
            m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]


IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def _chars(page):
    """페이지의 글자를 하나씩 [(글자, 왼쪽 x, 오른쪽 x, 기준선 y, 글자 크기)].

    pypdf가 알려 주는 글자 위치는 저장한 프로그램에 따라 틀려서, PDF 그리기 명령을 직접 따라가며 계산한다.
    """
    out = []

    def run(stream, resources, ctm, depth):
        resources = resources.get_object() if resources is not None else {}
        font_dict = resources["/Font"].get_object() if "/Font" in resources else {}
        xobjects = resources["/XObject"].get_object() if "/XObject" in resources else {}
        fonts, stack = {}, []
        st = {"font": None, "size": 1.0, "Tc": 0.0, "Tw": 0.0, "Tz": 1.0, "TL": 0.0, "Ts": 0.0}
        tm = line = IDENTITY

        def show(value):
            nonlocal tm
            font = st["font"]
            if font is None:
                return
            try:
                info = TextStateParams(value, font, st["size"])
            except Exception:  # 풀 수 없는 글꼴로 쓴 글(지문 등)은 건너뛴다
                return
            for raw in info._decoded_value:
                width = font.space_width if raw == font.space_char else font.get_text_width(raw)
                adv = (width / 1000 * st["size"] + st["Tc"] + (st["Tw"] if raw == " " else 0)) * st["Tz"]
                m = _mul([1, 0, 0, 1, 0, st["Ts"]], _mul(tm, ctm))
                end = _mul([1, 0, 0, 1, width / 1000 * st["size"] * st["Tz"], 0], m)
                out.append((font.character_map.get(raw, raw), m[4], end[4], m[5], abs(st["size"]) * math.hypot(m[2], m[3])))
                tm = _mul([1, 0, 0, 1, adv, 0], tm)

        def newline(tx, ty):
            nonlocal tm, line
            line = _mul([1, 0, 0, 1, tx, ty], line)
            tm = line

        for args, op in ContentStream(stream, page.pdf, "bytes").operations:
            if op == b"q":
                stack.append((ctm, dict(st)))
            elif op == b"Q" and stack:
                ctm, st = stack.pop()
            elif op == b"cm":
                ctm = _mul([float(v) for v in args], ctm)
            elif op == b"BT":
                tm = line = IDENTITY
            elif op == b"Tm":
                tm = line = [float(v) for v in args]
            elif op == b"Td":
                newline(float(args[0]), float(args[1]))
            elif op == b"TD":
                st["TL"] = -float(args[1])
                newline(float(args[0]), float(args[1]))
            elif op == b"T*":
                newline(0, -st["TL"])
            elif op in (b"TL", b"Tc", b"Tw", b"Ts"):
                st[op.decode()] = float(args[0])
            elif op == b"Tz":
                st["Tz"] = float(args[0]) / 100
            elif op == b"Tf":
                name = args[0]
                if name not in fonts:
                    fonts[name] = Font.from_font_resource(font_dict[name].get_object()) if name in font_dict else None
                st["font"], st["size"] = fonts[name], float(args[1])
            elif op == b"Tj":
                show(args[0])
            elif op in (b"'", b'"'):
                newline(0, -st["TL"])
                show(args[-1])
            elif op == b"TJ":
                for part in args[0]:
                    if isinstance(part, (int, float)):
                        tm = _mul([1, 0, 0, 1, -float(part) / 1000 * st["size"] * st["Tz"], 0], tm)
                    else:
                        show(part)
            elif op == b"Do" and args[0] in xobjects and depth < 6:
                x = xobjects[args[0]].get_object()
                if x.get("/Subtype") == "/Form":
                    matrix = [float(v) for v in x.get("/Matrix", IDENTITY)]
                    run(x, x.get("/Resources", resources), _mul(matrix, ctm), depth + 1)

    contents = page.get_contents()
    if contents is not None:
        run(contents, page.get("/Resources"), IDENTITY, 0)
    return out


def _tokens(page):
    """붙어 있는 글자를 묶은 조각 [(글자, 가운데 x, 가운데 y, 글자 크기)]. 나중에 덧쓴 메모와 입력란도 포함."""
    groups = []
    for ch, x0, x1, y, fs in _chars(page):
        if not ch.strip() or fs <= 0:
            continue
        last = groups[-1] if groups else None
        if last and abs(last[3] - y) < fs * 0.2 and -fs * 0.3 < x0 - last[2] < fs * 0.25:
            last[0] += ch
            last[2] = x1
        else:
            groups.append([ch, x0, x1, y, fs])
    out = [(t, (x0 + x1) / 2, y + fs * 0.35, fs) for t, x0, x1, y, fs in groups]
    for ref in page.get("/Annots") or []:
        a = ref.get_object()
        kind = a.get("/Subtype")
        value = a.get("/Contents") if kind == "/FreeText" else a.get("/V") if kind == "/Widget" else None
        if value is None or "/Rect" not in a:
            continue
        x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
        out.append((str(value).strip().lstrip("/"), (x0 + x1) / 2, (y0 + y1) / 2, 12.0))
    return out


def _number(text):
    t = "".join(CIRCLED.get(ch, ch) for ch in text)
    m = re.fullmatch(r"\(?(\d{1,3})\s*[.)점번]?", t.strip())
    return int(m.group(1)) if m else None


def _runs(nums):
    """세로로 나란하고 번호가 1씩 이어지는 숫자 묶음들. 문항 번호 칸의 후보."""
    cols = []
    for n in sorted(nums, key=lambda v: v[1]):
        if cols and n[1] - cols[-1][-1][1] <= max(3.0, min(n[3], cols[-1][-1][3]) * 0.4):
            cols[-1].append(n)
        else:
            cols.append([n])
    runs = []
    for col in cols:
        col.sort(key=lambda v: -v[2])
        runs.append([col[0]])
        for n in col[1:]:
            if n[0] == runs[-1][-1][0] + 1:
                runs[-1].append(n)
            else:
                runs.append([n])
    return runs


def _question_columns(runs, nq):
    """1번부터 끝 번호까지 빠짐없이 이어지는 번호 칸들. 없으면 None."""
    chosen, need = [], 1
    while need <= nq:
        fits = [r for r in runs if r[0][0] == need and r[-1][0] <= nq]
        if not fits:
            return None
        best = max(fits, key=len)
        chosen.append(best)
        need += len(best)
    return chosen


def _read_page(page, nq):
    tokens = _tokens(page)
    nums = sorted({(v, round(x, 1), round(y, 1), fs) for t, x, y, fs in tokens for v in [_number(t)] if v is not None})
    if len(nums) < nq:
        return None
    qcols = _question_columns(_runs(nums), nq)
    if not qcols:
        return None
    qset = {v for c in qcols for v in c}
    # 제목 칸: '정답'이 표의 단 수만큼 나란히 있는 줄 (문서 제목에 있는 '정답'과 구분)
    labels = [(k, x, y) for t, x, y, _ in tokens for k in [re.sub(r"\s", "", t)] if k in ("정답", "배점")]
    heads = None
    for _, _, y in labels:
        row = {k: [lx for lk, lx, ly in labels if lk == k and abs(ly - y) < 6] for k in ("정답", "배점")}
        if len(row["정답"]) == len(qcols) and len(row["배점"]) in (0, len(qcols)):
            heads = row
    if heads is None:
        raise KeyPdfError("답지에서 '정답'과 '배점' 제목 칸을 찾지 못했습니다. 번호·정답·배점 표로 된 답지인지 확인하세요.")
    cells = {}
    for v in nums:
        if v in qset:
            continue
        left = [c for c in qcols if c[0][1] < v[1]]
        if not left:
            continue
        col = max(left, key=lambda c: c[0][1])
        row = min(col, key=lambda q: abs(q[2] - v[2]))
        ys = [q[2] for q in col]
        pitch = (ys[0] - ys[-1]) / (len(ys) - 1) if len(ys) > 1 else 40.0
        if abs(row[2] - v[2]) > pitch * 0.45:
            continue
        kind = min(((abs(x - v[1]), k) for k in heads for x in heads[k]))[1]
        cells.setdefault((row[0], kind), []).append(v[0])

    def pick(kind, allowed):
        got = [cells.get((q, kind), []) for q in range(1, nq + 1)]
        return [g[0] if len(g) == 1 and g[0] in allowed else None for g in got]
    return [a or 0 for a in pick("정답", (1, 2, 3, 4, 5))], pick("배점", (2, 3))


def scanned_page(data):
    """글자 없이 스캔한 그림만 든 PDF면 첫 쪽의 그림 파일 내용, 아니면 None."""
    try:
        page = pypdf.PdfReader(io.BytesIO(data)).pages[0]
        if _tokens(page):
            return None
        images = [im.data for im in page.images]
        return max(images, key=len) if images else None
    except Exception:
        return None


def read_key_pdf(data, nq):
    """(정답 목록, 배점 목록). 비었거나 확실하지 않은 칸은 0 / None."""
    try:
        pages = list(pypdf.PdfReader(io.BytesIO(data)).pages)[:80]  # 교사용처럼 답지가 뒤쪽에 있는 파일도 있다
    except Exception:
        raise KeyPdfError("PDF를 열지 못했습니다. 암호가 걸려 있거나 손상된 파일일 수 있습니다.")
    has_text, broken, best, problem = False, 0, None, None
    for page in pages:
        try:
            found = _read_page(page, nq)
            has_text = has_text or bool(found) or bool(_tokens(page))
        except KeyPdfError as e:  # 번호 줄은 있는데 답지 표가 아닌 쪽. 다른 쪽에 답지가 있을 수 있다
            problem, has_text = problem or e, True
            continue
        except Exception:  # 이 쪽만 읽지 못한 것이므로 다음 쪽을 본다
            broken += 1
            continue
        if found:
            filled = sum(bool(a) for a in found[0]) + sum(p is not None for p in found[1])
            if best is None or filled > best[0]:
                best = (filled, found)
            if filled == 2 * nq:
                break
    if best:
        if not any(best[1][0]):
            raise KeyPdfError("답지의 정답 칸이 비어 있습니다. 정답을 채운 PDF를 올려 주세요.")
        return best[1]
    if problem:
        raise problem
    if broken and broken == len(pages):
        raise KeyPdfError("PDF의 글자를 읽지 못했습니다. 답지 쪽을 사진으로 찍어 올려 주세요.")
    if not has_text:
        raise KeyPdfError("글자가 없는 PDF입니다(스캔이나 사진으로 만든 파일). 컴퓨터에서 바로 저장한 PDF를 올려 주세요.")
    raise KeyPdfError(f"PDF에서 1번부터 {nq}번까지의 번호 칸을 찾지 못했습니다. 답지 파일이 맞는지 확인하세요.")
