"""채점과 통계. 점수는 저장하지 않고 매번 답안과 정답으로 다시 계산한다(정답을 고치면 자동 재채점)."""
import statistics

from .structure import breakdown

BLANK, MULTI = 0, -1
HIST_LABELS = ["0~9", "10~19", "20~29", "30~39", "40~49", "50~59", "60~69", "70~79", "80~89", "90~100"]


def key_ready(answers):
    return bool(answers) and all(isinstance(a, int) and 1 <= a <= 5 for a in answers)


def valid_answers(values, n):
    return (isinstance(values, list) and len(values) == n
            and all(isinstance(v, int) and v in (-1, 0, 1, 2, 3, 4, 5) for v in values))


def grade(final, answers, points):
    wrong = [i + 1 for i, (f, a) in enumerate(zip(final, answers)) if f != a]
    score = sum(p for f, a, p in zip(final, answers, points) if f == a)
    return score, wrong


def exam_results(answers, points, sheets, students, absent_ids, structure=None):
    """sheets: 확정된 카드 [{id, student_id, final}], students: [{id, name}]"""
    names = {s["id"]: s["name"] for s in students}
    klass = {s["id"]: s.get("klass", "") for s in students}
    nq = len(answers)
    rows = []
    for sh in sheets:
        score, wrong = grade(sh["final"], answers, points)
        rows.append({"sheet_id": sh["id"], "student_id": sh["student_id"],
                     "name": names.get(sh["student_id"], "?"), "klass": klass.get(sh["student_id"], ""), "score": score,
                     "wrong": wrong, "final": sh["final"]})
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    for i, r in enumerate(rows):  # 동점은 같은 등수
        r["rank"] = i + 1 if i == 0 or r["score"] != rows[i - 1]["score"] else rows[i - 1]["rank"]

    scores = [r["score"] for r in rows]
    n = len(scores)
    summary = {"n": n, "total": sum(points)}
    if n:
        summary.update(mean=round(statistics.fmean(scores), 1), max=max(scores), min=min(scores),
                       median=statistics.median(scores),
                       stdev=round(statistics.pstdev(scores), 1) if n > 1 else 0.0)
    hist = [0] * 10
    for s in scores:
        hist[max(0, min(9, int(s) // 10))] += 1

    questions = []
    for q in range(nq):
        dist = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0, "0": 0, "-1": 0}
        for r in rows:
            dist[str(r["final"][q])] += 1
        n_wrong = sum(1 for r in rows if r["final"][q] != answers[q])
        questions.append({"q": q + 1, "answer": answers[q], "points": points[q], "n_wrong": n_wrong,
                          "wrong_rate": round(100 * n_wrong / n, 1) if n else 0.0, "dist": dist})
    top5 = [x for x in sorted(questions, key=lambda x: (-x["n_wrong"], x["q"])) if x["n_wrong"] > 0][:5]

    done = {r["student_id"] for r in rows}
    missing = [{"id": s["id"], "name": s["name"], "klass": klass[s["id"]]} for s in students
               if s["id"] not in done and s["id"] not in absent_ids and s.get("active", 1)]
    absent = [{"id": s["id"], "name": s["name"], "klass": klass[s["id"]]} for s in students if s["id"] in absent_ids]
    return {"rows": rows, "summary": summary, "hist": {"labels": HIST_LABELS, "counts": hist},
            **breakdown(structure, rows), "questions": questions, "top5": top5, "missing": missing, "absent": absent}


def trends(exams, sheets_by_exam, students):
    """exams: [{id, round_no, title, answers, points}] 회차순. 학생별·반 평균 점수 추이."""
    rounds, per_student = [], {s["id"]: [] for s in students}
    means = []
    for ex in exams:
        scores = {}
        if key_ready(ex["answers"]):
            for sh in sheets_by_exam.get(ex["id"], []):
                scores[sh["student_id"]] = grade(sh["final"], ex["answers"], ex["points"])[0]
        rounds.append({"round_no": ex["round_no"], "title": ex["title"]})
        means.append(round(statistics.fmean(scores.values()), 1) if scores else None)
        for sid in per_student:
            per_student[sid].append(scores.get(sid))
    rows = [{"student_id": s["id"], "name": s["name"], "klass": s.get("klass", ""), "scores": per_student[s["id"]]}
            for s in students if s.get("active", 1) or any(v is not None for v in per_student[s["id"]])]
    return {"rounds": rounds, "students": rows, "means": means}
