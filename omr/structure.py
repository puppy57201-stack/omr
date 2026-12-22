"""시험지 구성: 문항마다 어느 지문에 속하는지, 어떤 유형인지. 지문별·유형별 오답률을 낸다.

구성은 {"passage": [문항별 지문 이름], "type": [문항별 유형 이름], "titles": {지문 이름: 작품·글 제목}} 이다.
입력하지 않은 문항은 빈 문자열이고, 그 문항은 집계에서 빠진다.
"""
import re

# 유형을 나누는 지문(문학)의 앞글자. 화면의 web/structure.js passageKind(lit)와 같아야 한다.
LITERATURE = ("고전", "현대", "문학", "수필", "극", "갈래")
MAX_LEN = 20


def area(passage):
    """회차를 넘어 묶을 갈래. '인문 2' -> '인문'"""
    return re.sub(r"\s*\d+$", "", passage)


def typed(passage, qtype):
    """집계에 쓸 유형. 문학 지문만 유형을 센다."""
    return qtype if passage.startswith(LITERATURE) else ""


def clean(value, nq):
    """화면에서 받은 구성을 검사해 저장할 형태로 만든다. 형식이 틀리면 None."""
    if not isinstance(value, dict):
        return None
    out = {}
    for key in ("passage", "type"):
        items = value.get(key)
        if not (isinstance(items, list) and len(items) == nq and all(isinstance(v, str) for v in items)):
            return None
        out[key] = [v.strip()[:MAX_LEN] for v in items]
    out["type"] = [typed(p, t) for p, t in zip(out["passage"], out["type"])]
    titles = value.get("titles") or {}
    if not isinstance(titles, dict):
        return None
    used = set(out["passage"])
    out["titles"] = {str(k): str(v).strip()[:60] for k, v in titles.items() if k in used and str(v).strip()}
    return out


def _groups(labels):
    """이름별 문항 번호(1부터). 시험지에 나온 순서대로."""
    out = {}
    for i, name in enumerate(labels):
        if name:
            out.setdefault(name, []).append(i + 1)
    return out


def _rate(wrong, asked):
    return round(100 * wrong / asked, 1) if asked else None


CAP = 2  # 순서를 정할 때 한 학생은 지문마다 이만큼까지만 센다


def breakdown(structure, rows):
    """한 회차에서 어느 지문을 많이 틀렸는지. rows: 채점 결과 [{student_id, name, wrong}]

    평균 오답률은 한 학생이 지문을 통째로 틀리면 크게 올라간다. 그래서 학생을 틀린 개수(0·1·2·3개 이상)로
    나눠 세고(spread), 순서는 한 학생을 CAP 문항까지만 쳐서 정한다(weight). 모두 한 문항씩 틀린 지문도 위로 온다.
    """
    if not structure:
        return {"passages": []}
    wrongs = [(r, set(r["wrong"])) for r in rows]
    out = []
    for name, qs in _groups(structure["passage"]).items():
        per = [{"student_id": r["student_id"], "name": r["name"], "wrong": len(w.intersection(qs))} for r, w in wrongs]
        n_wrong = sum(p["wrong"] for p in per)
        missed = [{"q": q, "n_wrong": sum(q in w for _, w in wrongs)} for q in qs]
        out.append({"name": name, "title": structure["titles"].get(name, ""), "qs": qs, "n_wrong": n_wrong,
                    "asked": len(qs) * len(per), "wrong_rate": _rate(n_wrong, len(qs) * len(per)), "students": per,
                    "spread": [sum(min(p["wrong"], 3) == k for p in per) for k in range(4)],
                    "weight": sum(min(p["wrong"], CAP) for p in per),
                    "missed": sorted((m for m in missed if m["n_wrong"]), key=lambda m: (-m["n_wrong"], m["q"]))})
    return {"passages": out}


def cumulative(rounds, student_id=None):
    """여러 회차를 합친 갈래별·유형별 오답률.

    rounds: [(구성, rows)]. 이름마다 회차별 반 오답률(rates), 전체 반 오답률(total),
    반 오답률은 학생들이 틀린 수의 합 / (문항 수 x 응시한 학생 수)이다.
    학생을 지정하면 그 학생의 오답률(mine)과 틀린 수/푼 수를 준다.
    mine_rounds는 그 학생의 회차별 [틀린 수, 푼 수].
    """
    def tally(label):
        acc = {}
        for i, (structure, rows) in enumerate(rounds):
            if not structure:
                continue
            labels = [label(p, t) for p, t in zip(structure["passage"], structure["type"])]
            for name, qs in _groups(labels).items():
                item = acc.setdefault(name, {"by_round": [[0, 0] for _ in rounds], "mine": [0, 0],
                                             "mine_rounds": [[0, 0] for _ in rounds]})
                for r in rows:
                    miss = len(set(r["wrong"]).intersection(qs))
                    for cell in [item["by_round"][i]] + ([item["mine"], item["mine_rounds"][i]] if r["student_id"] == student_id else []):
                        cell[0] += miss
                        cell[1] += len(qs)
        return [{"name": name, "rates": [_rate(*v) for v in item["by_round"]],
                 "total": _rate(sum(v[0] for v in item["by_round"]), sum(v[1] for v in item["by_round"])),
                 "mine": _rate(*item["mine"]), "mine_wrong": item["mine"][0], "mine_asked": item["mine"][1],
                 "mine_rounds": item["mine_rounds"]}
                for name, item in acc.items() if any(v[1] for v in item["by_round"])]

    return {"areas": tally(lambda p, t: area(p)),
            "types": tally(lambda p, t: typed(p, t)),
            # 유형을 갈래로 다시 나눈 것 (예: 고전시가의 보기문제)
            "type_areas": [dict(x, type=x["name"].split("\t")[0], area=x["name"].split("\t")[1])
                           for x in tally(lambda p, t: f"{t}\t{area(p)}" if typed(p, t) else "")]}
