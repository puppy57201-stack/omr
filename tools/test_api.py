"""서버 API 전체 흐름 테스트 (임시 폴더에서 실행, 실제 데이터는 건드리지 않음).

실행: python tools/test_api.py
"""
import io
import time
import os
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="omr_test_")
os.environ["OMR_DATA_DIR"] = os.path.join(tmp, "data")
os.environ["OMR_CONFIG"] = os.path.join(tmp, "config.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import openpyxl  # noqa: E402

from omr import db, names as nm  # noqa: E402
from omr.cards import bubble_centers, load_card, name_centers  # noqa: E402
from omr.reader import imread_u  # noqa: E402
from omr.server import create_app  # noqa: E402
from simulate import fill_card, fill_name, photograph  # noqa: E402


def jpg(img):
    return io.BytesIO(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())


def main():
    app = create_app()
    c = app.test_client()
    L = {"REMOTE_ADDR": "127.0.0.1"}
    rng = np.random.default_rng(7)
    card = load_card("suneung-korean")
    centers = bubble_centers(card)
    blank = imread_u(os.path.join(card["dir"], "blank.png"))

    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
        print("  통과:", msg)

    # 접속 보호
    r = c.get("/api/state", environ_base={"REMOTE_ADDR": "192.168.0.50"})
    check(r.status_code == 401, "다른 기기는 번호 없이 접근 불가")
    pin = c.get("/api/state", environ_base=L).get_json()["access"]["pin"]
    phone = app.test_client()
    P = {"REMOTE_ADDR": "192.168.0.50"}
    check(phone.post("/api/login", json={"pin": "0"}, environ_base=P).status_code == 403, "틀린 번호 거부")
    check(phone.post("/api/login", json={"pin": pin}, environ_base=P).status_code == 200, "맞는 번호 통과")
    check(phone.get("/api/state", environ_base=P).status_code == 200, "로그인 후 휴대폰 접근 가능")
    check(phone.put("/api/settings", json={"pin": "1111"}, environ_base=P).status_code == 403, "휴대폰에서는 설정 변경 불가")

    # 다른 기기와 맞추기: 기록이 바뀌면 번호가 늘고, 누가 바꿨는지 가려서 알려 준다
    live = lambda cl, q="": c.get("/api/live" + q, environ_base=L, headers={"X-Client": cl}).get_json()  # noqa: E731
    r0 = live("pc")["rev"]
    check(c.get("/api/live", environ_base={"REMOTE_ADDR": "192.168.0.51"}).status_code == 401, "변경 알림도 번호 없이는 접근 불가")
    c.get("/api/state", environ_base=L)
    check(live("pc")["rev"] == r0, "읽기만 해서는 변경 번호가 늘지 않음")
    sid0 = c.post("/api/students", json={"name": "임시"}, environ_base=L, headers={"X-Client": "pc"}).get_json()["id"]
    check(live("pc", f"?since={r0}") == {"rev": r0 + 1, "boot": live("pc")["boot"], "others": False}, "내가 바꾼 것은 나에게 '다른 기기 변경'으로 오지 않음")
    check(live("phone", f"?since={r0}")["others"] is True, "다른 기기에는 변경으로 알려 줌")
    check(c.post("/api/students", json={"name": ""}, environ_base=L).status_code == 400 and live("pc")["rev"] == r0 + 1, "실패한 요청은 변경으로 치지 않음")
    c.delete(f"/api/students/{sid0}", environ_base=L, headers={"X-Client": "phone"})
    check(live("pc", f"?since={r0 + 1}")["others"] is True and live("pc", "?since=99999")["others"] is True, "다른 기기의 변경과 프로그램 재시작을 알아챔")
    t0 = time.time()
    check(live("pc", f"?since={r0 + 2}&wait=0.6")["others"] is False and 0.5 < time.time() - t0 < 3, "바뀐 것이 없으면 기다렸다가 '변경 없음'으로 답함")
    check(c.get("/api/state", environ_base=L).headers.get("X-Rev") == str(r0 + 2), "응답에 기록 번호를 실어 보냄")

    # 학생, 회차, 정답
    names = ["가은", "나연", "다현", "라희"]
    ids = [c.post("/api/students", json={"name": n}, environ_base=L).get_json()["id"] for n in names]
    exam_id = c.post("/api/exams", json={"round_no": 1}, environ_base=L).get_json()["id"]
    key = [int(v) for v in rng.integers(1, 6, 45)]
    points = [3 if q % 5 == 4 else 2 for q in range(45)]  # 3점 9개 -> 총점 99
    check(c.get(f"/api/exams/{exam_id}/results", environ_base=L).get_json()["ready"] is False, "정답 입력 전에는 결과 없음")
    check(c.put(f"/api/exams/{exam_id}", json={"answers": key, "points": points}, environ_base=L).status_code == 200, "정답 저장")

    # 정답 OMR 사진으로 답지 읽기
    key_photo = photograph(fill_card(blank, centers, card["bubble"], [("one", a, 1) for a in key], rng), rng)
    # 컴퓨터로 채운 답지 PDF (5, 21, 45번 칸은 일부러 비워 둔 파일)
    def pdf(name, mode="key"):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples", name), "rb") as f:
            return c.post(f"/api/exams/{exam_id}/key-photo?mode={mode}", data={"file": (io.BytesIO(f.read()), name)}, environ_base=L)
    r = pdf("answer_filled_part.pdf").get_json()
    check("".join(map(str, r["answers"])) == "324105135152114412150151251554121523425153520" and r["check"] == [5, 21, 45], "답지 PDF 정답 읽기, 빈 칸은 확인 요청")
    check([i + 1 for i, v in enumerate(r["points"]) if v == 3] == [4, 7, 13, 24, 36, 37, 38, 41, 44], "답지 PDF 배점 읽기")
    check(pdf("answer_blank.pdf").status_code == 422, "빈 답지 양식은 거절")
    r = pdf("answer_photo.jpg").get_json()
    check("".join(map(str, r["answers"])) == "511512424135341442455151142132324354232425025" and r["check"] == [35, 43], "답지 사진 정답 읽기(AI 없이), 빈 칸은 확인 요청")
    check([i + 1 for i, v in enumerate(r["points"]) if v == 3] == [3, 16, 22, 25, 28, 34, 41, 44] and r["preview"].startswith("data:image"), "답지 사진 배점 읽기")
    r = c.post(f"/api/exams/{exam_id}/key-photo?mode=key", data={"file": (jpg(key_photo), "omr.jpg")}, environ_base=L)
    check(r.status_code == 422, "답지가 아닌 OMR 카드 사진은 거절")

    r = c.post(f"/api/exams/{exam_id}/key-photo?mode=omr", data={"file": (jpg(key_photo), "key.jpg")}, environ_base=L)
    check(r.get_json()["answers"] == key, "정답 OMR 사진 판독이 정답과 일치")

    # 학생 카드: 0번 학생 만점, 1번 3문항 오답, 2번 무응답 1 + 이중마킹 1, 3번 결시
    truths = [[("one", a, 1) for a in key] for _ in range(3)]
    for q in (2, 9, 30):  # 2점,3점,2점 문항
        truths[1][q] = ("one", key[q] % 5 + 1, 1)
    truths[2][0] = ("blank", key[0], 1)
    truths[2][4] = ("multi", key[4], key[4] % 5 + 1)
    sheet_ids = []
    for i, t in enumerate(truths):
        filled = fill_card(blank, centers, card["bubble"], t, rng)
        if i < 2:  # 세 번째 학생은 성명 칸을 칠하지 않음
            filled = fill_name(filled, name_centers(card), card["name_grid"]["bubble"], nm.expected(names[i]), rng)
        photo = photograph(filled, rng, tight=True)
        r = c.post(f"/api/exams/{exam_id}/sheets", data={"file": (jpg(photo), "s.jpg")}, environ_base=P and L)
        check(r.status_code == 200, "카드 업로드·판독")
        sheet_ids.append(r.get_json()["id"])
        m = r.get_json()["name_match"]
        if i < 2:
            check(m["level"] == "exact" and m["student_id"] == ids[i], f"성명 마킹으로 학생 자동 인식 ({m['read']})")
        else:
            check(m["level"] == "blank" and m["student_id"] is None, "성명 마킹이 없으면 자동 지정하지 않음")
    d = c.get(f"/api/sheets/{sheet_ids[2]}", environ_base=L).get_json()
    check(d["flags"].get("1") == "blank" and d["flags"].get("5") == "multi", "무응답·이중 마킹에 주의 표시")
    check(c.get(f"/img/{sheet_ids[0]}/warp", environ_base=L).status_code == 200, "펴진 카드 이미지 제공")
    check(c.get(f"/img/{sheet_ids[0]}/name", environ_base=L).status_code == 200, "이름 칸 이미지 제공")

    check(c.put(f"/api/sheets/{sheet_ids[0]}", json={"confirm": True}, environ_base=L).status_code == 400, "학생 미선택 시 확정 불가")
    r = c.put(f"/api/sheets/{sheet_ids[2]}", json={"student_id": ids[2], "confirm": True, "checked": [1]}, environ_base=L)
    check(r.status_code == 400 and r.get_json()["unchecked"] == [5], "애매한 문항에 답하지 않으면 확정 불가")
    for sid, stu in zip(sheet_ids, ids):
        check(c.put(f"/api/sheets/{sid}", json={"student_id": stu, "confirm": True, "checked": [1, 5]}, environ_base=L).status_code == 200, "확정")
    c.put(f"/api/exams/{exam_id}/absent", json={"student_id": ids[3], "absent": True}, environ_base=L)

    res = c.get(f"/api/exams/{exam_id}/results", environ_base=L).get_json()
    by = {r["name"]: r for r in res["rows"]}
    total = sum(points)
    check(by["가은"]["score"] == total and by["가은"]["wrong"] == [], f"만점자 {total}점")
    check(by["나연"]["score"] == total - (2 + 3 + 2) and by["나연"]["wrong"] == [3, 10, 31], "오답 3개 점수·번호")
    check(by["다현"]["wrong"] == [1, 5] and by["다현"]["score"] == total - 2 - 3, "무응답·이중 마킹은 오답 처리")
    check(res["summary"]["n"] == 3 and [a["name"] for a in res["absent"]] == ["라희"], "결시는 통계에서 제외")
    check(sum(res["hist"]["counts"]) == 3, "점수 분포 합계")
    check([t["q"] for t in res["top5"]] == [1, 3, 5, 10, 31], "오답률 상위 문항")
    q5 = res["questions"][4]
    check(q5["dist"]["-1"] == 1 and q5["dist"][str(key[4])] == 2, "선지별 선택 분포")

    # 지문·유형 구성
    blank45 = [""] * 45
    check(c.put(f"/api/exams/{exam_id}", json={"structure": {"passage": ["화법"], "type": blank45}}, environ_base=L).status_code == 400, "잘못된 지문 구성 거부")
    passage = ["화법"] * 3 + ["작문"] * 4 + ["인문"] * 5 + ["인문 2"] * 2 + ["과학기술"] * 3 + [""] * 11 + ["고전시가"] * 5 + [""] * 12
    qtype = list(blank45)
    qtype[7], qtype[9], qtype[30] = "표현법", "보기문제", "보기문제"
    c.put(f"/api/exams/{exam_id}", json={"structure": {"passage": passage, "type": qtype, "titles": {"고전시가": "관동별곡", "없는 지문": "x"}}}, environ_base=L)
    res = c.get(f"/api/exams/{exam_id}/results", environ_base=L).get_json()
    ps = {p["name"]: p for p in res["passages"]}
    # 오답: 나연 3, 10, 31번 / 다현 1, 5번 (3명 응시)
    check(ps["화법"]["n_wrong"] == 2 and ps["화법"]["wrong_rate"] == 22.2, "지문별 오답률 (화법 9개 답 중 2개 오답)")
    check(ps["고전시가"]["qs"] == [29, 30, 31, 32, 33] and ps["고전시가"]["title"] == "관동별곡" and ps["고전시가"]["n_wrong"] == 1, "지문 문항 번호와 제목")
    from omr.structure import breakdown
    st4 = {"passage": ["인문"] * 4 + ["현대시"] * 4, "type": [""] * 8, "titles": {}}
    fake = [{"student_id": i, "name": str(i), "wrong": w} for i, w in enumerate([[1, 2, 3, 4, 5, 6], [5, 7], [7, 8], [1], [], []])]
    a, b = breakdown(st4, fake)["passages"]
    check(a["spread"] == [4, 1, 0, 1] and a["weight"] == 3, "한 학생이 다 틀려도 두 문항까지만 셈")
    check(b["spread"] == [3, 0, 3, 0] and b["missed"][0] == {"q": 5, "n_wrong": 2}, "지문마다 틀린 개수별 학생 수")
    each = [{"student_id": i, "name": str(i), "wrong": [i % 4 + 1] + ([5, 6, 7, 8] if i == 0 else [])} for i in range(6)]
    a, b = breakdown(st4, each)["passages"]
    check(a["spread"] == [0, 6, 0, 0] and a["weight"] > b["weight"], "모두 한 문항씩 틀린 지문이 한 명만 다 틀린 지문보다 위")
    rep = c.get(f"/api/students/{ids[1]}/report", environ_base=L).get_json()
    mine = {a["name"]: a for a in rep["areas"]}
    check(mine["인문"]["mine_asked"] == 7 and mine["인문"]["mine_wrong"] == 1 and mine["과학기술"]["mine_wrong"] == 0
          and mine["고전시가"]["mine_wrong"] == 1 and "고전문학" not in mine and "groups" not in rep, "학생 누적: 갈래를 하나씩 따로")
    tg = {(a["type"], a["area"]): a for a in rep["type_areas"]}
    check(tg["보기문제", "고전시가"]["mine_wrong"] == 1, "학생 누적: 유형을 갈래로 나눔")
    from omr.structure import cumulative
    two_rounds = [(st4, [{"student_id": 1, "wrong": [1, 2, 5]}, {"student_id": 2, "wrong": [3]}]), (None, []), (st4, [{"student_id": 1, "wrong": [6]}])]
    flow = {x["name"]: x["mine_rounds"] for x in cumulative(two_rounds, 1)["areas"]}
    check(flow == {"인문": [[2, 4], [0, 0], [0, 4]], "현대시": [[1, 4], [0, 0], [1, 4]]}, "학생 회차별 갈래 흐름")
    total_of = cumulative(two_rounds)["areas"][0]
    check(total_of["rates"] == [37.5, None, 0.0] and total_of["total"] == 25.0, "반 오답률 = 틀린 수의 합 / (문항 수 x 응시 학생 수)")
    st_talk = {"passage": ["화법", "인문", "현대시 2", ""], "type": ["표현법", "보기문제", "내용일치", "보기문제"], "titles": {}}
    got = cumulative([(st_talk, [{"student_id": 1, "wrong": [1, 3, 4]}])], 1)
    check([x["name"] for x in got["types"]] == ["내용일치"] and len(got["type_areas"]) == 1, "유형은 문학 문항만 셈")
    from omr.structure import clean
    check(clean(st_talk, 4)["type"] == ["", "", "내용일치", ""], "문학이 아닌 문항의 유형은 저장하지 않음")
    sci = {"passage": ["과학기술"] * 2 + ["과학기술 2"] * 2 + ["독서 기타"], "type": ["내용일치"] * 5, "titles": {}}
    rows1 = [{"student_id": 1, "name": "a", "wrong": [1, 3, 5]}]
    got = {x["name"]: x["mine_rounds"] for x in cumulative([(sci, rows1), (st4, rows1)], 1)["areas"]}
    check(got["과학기술"] == [[2, 4], [0, 0]] and got["독서 기타"] == [[1, 1], [0, 0]] and "과학기술 2" not in got, "독서 구성이 회차마다 달라도 갈래별로 합침")
    check([x["name"] for x in breakdown(sci, rows1)["passages"]] == ["과학기술", "과학기술 2", "독서 기타"], "한 회차에서는 과학 지문 두 개를 따로 봄")

    # 중복 확정 방지와 교체
    photo = photograph(fill_card(blank, centers, card["bubble"], truths[0], rng), rng)
    dup = c.post(f"/api/exams/{exam_id}/sheets", data={"file": (jpg(photo), "s.jpg")}, environ_base=L).get_json()["id"]
    r = c.put(f"/api/sheets/{dup}", json={"student_id": ids[1], "confirm": True}, environ_base=L)
    check(r.status_code == 409 and r.get_json()["conflict"], "같은 학생 중복 확정 시 확인 요청")
    check(c.put(f"/api/sheets/{dup}", json={"student_id": ids[1], "confirm": True, "replace": True}, environ_base=L).status_code == 200, "교체 확정")
    res = c.get(f"/api/exams/{exam_id}/results", environ_base=L).get_json()
    check({r["name"]: r["score"] for r in res["rows"]}["나연"] == total, "교체 후 점수 반영")

    # 정답 정정 -> 자동 재채점
    key2 = list(key)
    key2[0] = key[0] % 5 + 1
    c.put(f"/api/exams/{exam_id}", json={"answers": key2}, environ_base=L)
    res = c.get(f"/api/exams/{exam_id}/results", environ_base=L).get_json()
    check({r["name"]: r["score"] for r in res["rows"]}["가은"] == total - points[0], "정답 정정 시 자동 재채점")

    # 추이, 성적표, 엑셀
    tr = c.get("/api/trends", environ_base=L).get_json()
    check(len(tr["rounds"]) == 1 and len(tr["students"]) == 4 and tr["means"][0] is not None, "추이 데이터")
    rep = c.get(f"/api/students/{ids[0]}/report", environ_base=L).get_json()
    check(rep["rounds"][0]["score"] == total - points[0], "학생 성적표 데이터")
    # 반 나누기: 0·1번은 1반, 2·3번은 2반. 반마다 시험지와 답지가 다르다
    for i, sid in enumerate(ids):
        c.put(f"/api/students/{sid}", json={"klass": "1반" if i < 2 else "2반"}, environ_base=L)
    get = lambda url: c.get(url, environ_base=L).get_json()
    c.put(f"/api/exams/{exam_id}", json={"klass": "1반"}, environ_base=L)
    check(c.post("/api/exams", json={"round_no": 1, "klass": "1반"}, environ_base=L).status_code == 400, "같은 반 같은 회차는 하나만")
    two = c.post("/api/exams", json={"round_no": 1, "klass": "2반"}, environ_base=L).get_json()["id"]
    other = [k % 5 + 1 for k in key]  # 2반 정답은 모든 문항이 1반과 다르다
    c.put(f"/api/exams/{two}", json={"answers": other, "points": points}, environ_base=L)
    photo = lambda ans, i: photograph(fill_name(fill_card(blank, centers, card["bubble"], [("one", a, 1) for a in ans], rng),
                                                name_centers(card), card["name_grid"]["bubble"], nm.expected(names[i]), rng), rng, tight=True)
    up = c.post(f"/api/exams/{two}/sheets", data={"file": (jpg(photo(other, 3)), "s.jpg")}, environ_base=L).get_json()
    check(up["name_match"]["student_id"] == ids[3], "2반 카드는 2반 명단에서 이름 찾기")
    stray = c.post(f"/api/exams/{two}/sheets", data={"file": (jpg(photo(key, 1)), "s.jpg")}, environ_base=L).get_json()
    check(stray["name_match"]["level"] != "exact", "1반 학생 카드를 2반에 올리면 자동으로 맞추지 않음")
    c.delete(f"/api/sheets/{stray['id']}", environ_base=L)
    c.put(f"/api/sheets/{up['id']}", json={"student_id": ids[3], "confirm": True, "checked": list(range(1, 46))}, environ_base=L)
    r1, r2 = get(f"/api/exams/{exam_id}/results"), get(f"/api/exams/{two}/results")
    check([x["score"] for x in r2["rows"]] == [total] and r2["summary"]["n"] == 1, "2반은 2반 정답으로 채점")
    check([x["id"] for x in r2["missing"]] == [ids[2]] and not r2["absent"], "2반 미제출은 2반 학생만")
    check({x["student_id"] for x in r1["rows"]} == set(ids[:3]) and not r1["missing"], "반을 옮긴 학생의 예전 기록은 남음")
    from urllib.parse import quote
    t2 = get("/api/trends?klass=" + quote("2반"))
    check(len(t2["rounds"]) == 1 and {x["student_id"] for x in t2["students"]} == set(ids[2:]) and t2["means"] == [float(total)], "추이는 반별로 따로")
    rep = get(f"/api/students/{ids[3]}/report")
    check([x["score"] for x in rep["rounds"]] == [None, total] and rep["rounds"][0]["absent"], "성적표: 자기 반 회차와 예전 기록")
    check(len(get(f"/api/students/{ids[0]}/report")["rounds"]) == 1, "성적표에 다른 반 회차는 안 나옴")
    dup = c.post("/api/students", json={"name": "가은", "klass": "2반"}, environ_base=L)
    check(dup.status_code == 200, "다른 반에는 같은 이름 등록 가능")
    c.delete(f"/api/students/{dup.get_json()['id']}", environ_base=L)
    check(c.put("/api/klass", json={"old": "2반", "new": "1반"}, environ_base=L).status_code == 400, "이미 있는 반 이름으로는 못 바꿈")
    c.put("/api/klass", json={"old": "2반", "new": "토요/심화"}, environ_base=L)
    check({e["klass"] for e in get("/api/state")["exams"]} == {"1반", "토요/심화"}, "반 이름을 바꾸면 회차도 따라감")
    x = c.get("/api/export.xlsx", environ_base=L)
    sheets = openpyxl.load_workbook(io.BytesIO(x.data)).sheetnames
    check({"1반 점수 추이", "토요 심화 점수 추이", "1반 1회", "토요 심화 1회"} <= set(sheets), "엑셀 내보내기: 반별 시트")
    c.delete(f"/api/exams/{two}", environ_base=L)

    # 예전 데이터 파일(반 구분이 없던 회차 표) 옮기기
    con = db.connect()
    with con:
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute("UPDATE exams SET klass=''")
        before = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("exams", "sheets", "absences")]
    con.execute("PRAGMA foreign_keys=OFF")
    cols = "id,round_no,title,exam_date,answers,points,created_at,structure"
    con.executescript(f"CREATE TABLE old_e(id INTEGER PRIMARY KEY, round_no INTEGER NOT NULL UNIQUE, title TEXT, exam_date TEXT, answers TEXT NOT NULL,"
                      f" points TEXT NOT NULL, created_at TEXT, structure TEXT); INSERT INTO old_e({cols}) SELECT {cols} FROM exams; DROP TABLE exams;"
                      f" ALTER TABLE old_e RENAME TO exams;")
    con.close()
    db.init()
    con = db.connect()
    check([con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("exams", "sheets", "absences")] == before and before[1] == 3
          and not con.execute("PRAGMA foreign_key_check").fetchall(), "예전 파일을 열어도 카드와 결시 기록 유지")
    con.close()

    # 삭제
    check(c.delete(f"/api/students/{ids[0]}", environ_base=L).get_json().get("hidden"), "기록 있는 학생은 숨김 처리")
    check(c.delete(f"/api/exams/{exam_id}", environ_base=L).get_json()["removed_sheets"] == 3, "회차 삭제 시 카드도 삭제")
    check(os.listdir(os.path.join(tmp, "data", "images")) == [], "이미지 파일 정리")
    print("모든 API 테스트 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
