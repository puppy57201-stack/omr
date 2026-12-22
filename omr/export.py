"""엑셀 내보내기."""
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="E8EEF7")
WRONG = PatternFill("solid", fgColor="FBE3E1")
MARK = {0: "무", -1: "중복"}


def _header(ws, row, values):
    for c, v in enumerate(values, 1):
        cell = ws.cell(row=row, column=c, value=v)
        cell.font = Font(bold=True)
        cell.fill = HEAD
        cell.alignment = Alignment(horizontal="center")


def _title(*parts):
    """시트 이름: 엑셀이 받지 않는 글자를 빼고 28자까지."""
    return re.sub(r"[\[\]:*?/\\]", " ", " ".join(p for p in parts if p)).strip(" '")[:28] or "회차"


def build(trend_list, exam_reports):
    """trend_list: [(반 이름, grading.trends 결과)], exam_reports: [(exam, results, {student_id: final})]"""
    wb = Workbook()
    wb.remove(wb.active)
    for klass, trend in trend_list:  # 반마다 시험지가 달라 점수 추이도 반별 시트로 나눈다
        ws = wb.create_sheet(_title(klass, "점수 추이"))
        _header(ws, 1, ["학생"] + [r["title"] for r in trend["rounds"]] + ["평균"])
        r = 2
        for s in trend["students"]:
            ws.cell(row=r, column=1, value=s["name"])
            vals = [v for v in s["scores"] if v is not None]
            for c, v in enumerate(s["scores"], 2):
                ws.cell(row=r, column=c, value=v)
            ws.cell(row=r, column=len(s["scores"]) + 2, value=round(sum(vals) / len(vals), 1) if vals else None)
            r += 1
        ws.cell(row=r, column=1, value="반 평균").font = Font(bold=True)
        for c, v in enumerate(trend["means"], 2):
            ws.cell(row=r, column=c, value=v)
        ws.column_dimensions["A"].width = 16

    if any(res["passages"] for _, res, _ in exam_reports):
        ws = wb.create_sheet("지문별 오답")
        _header(ws, 1, ["반", "회차", "지문", "제목", "문항", "응시", "틀린 학생", "1개 틀림", "2개 틀림", "3개 이상", "학생 (틀린 수)", "많이 틀린 문항", "오답률(%)"])
        r = 2
        for exam, res, _ in exam_reports:
            for x in sorted(res["passages"], key=lambda x: (-x["weight"], x["spread"][0], -x["n_wrong"])):
                for c, v in enumerate([exam["klass"], exam["title"], x["name"], x["title"], ", ".join(str(q) for q in x["qs"]),
                                       res["summary"]["n"], sum(x["spread"][1:]), *x["spread"][1:],
                                       ", ".join(f"{p['name']} {p['wrong']}" for p in sorted(x["students"], key=lambda p: -p["wrong"]) if p["wrong"]),
                                       ", ".join(f"{m['q']}번 {m['n_wrong']}명" for m in x["missed"][:4]), x["wrong_rate"]], 1):
                    ws.cell(row=r, column=c, value=v)
                r += 1
        for col, width in zip("ABCDEFGHIJKLM", (8, 10, 12, 24, 24, 7, 10, 10, 10, 10, 40, 36, 11)):
            ws.column_dimensions[col].width = width

    for exam, res, finals in exam_reports:
        ws = wb.create_sheet(_title(exam["klass"], exam["title"]))
        nq = len(exam["answers"])
        _header(ws, 1, ["등수", "반", "학생", "점수", "틀린 개수", "틀린 문항"] + [str(q) for q in range(1, nq + 1)])
        ws.cell(row=2, column=3, value="정답").font = Font(bold=True)
        ws.cell(row=3, column=3, value="배점").font = Font(bold=True)
        for q in range(nq):
            ws.cell(row=2, column=7 + q, value=exam["answers"][q])
            ws.cell(row=3, column=7 + q, value=exam["points"][q])
        r = 4
        for row in res["rows"]:
            ws.cell(row=r, column=1, value=row["rank"])
            ws.cell(row=r, column=2, value=row["klass"])
            ws.cell(row=r, column=3, value=row["name"])
            ws.cell(row=r, column=4, value=row["score"])
            ws.cell(row=r, column=5, value=len(row["wrong"]))
            ws.cell(row=r, column=6, value=", ".join(str(q) for q in row["wrong"]))
            final = finals.get(row["student_id"], [])
            for q, v in enumerate(final):
                cell = ws.cell(row=r, column=7 + q, value=MARK.get(v, v))
                if v != exam["answers"][q]:
                    cell.fill = WRONG
            r += 1
        for a in res["absent"]:
            ws.cell(row=r, column=2, value=a["klass"])
            ws.cell(row=r, column=3, value=a["name"])
            ws.cell(row=r, column=4, value="결시")
            r += 1
        r += 1
        ws.cell(row=r, column=3, value="오답률(%)").font = Font(bold=True)
        for q in res["questions"]:
            ws.cell(row=r, column=6 + q["q"], value=q["wrong_rate"])
        for k, label in (("1", "①"), ("2", "②"), ("3", "③"), ("4", "④"), ("5", "⑤"), ("0", "무응답"), ("-1", "중복")):
            r += 1
            ws.cell(row=r, column=3, value=label + " 선택 수")
            for q in res["questions"]:
                ws.cell(row=r, column=6 + q["q"], value=q["dist"][k])
        s = res["summary"]
        if s.get("n"):
            r += 2
            for label, key in (("응시", "n"), ("평균", "mean"), ("최고", "max"), ("최저", "min"), ("표준편차", "stdev")):
                ws.cell(row=r, column=3, value=label)
                ws.cell(row=r, column=4, value=s[key])
                r += 1
        ws.column_dimensions["C"].width = 14
        ws.column_dimensions["F"].width = 30
        for q in range(nq):
            ws.column_dimensions[get_column_letter(7 + q)].width = 4.5
        ws.freeze_panes = "G4"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
