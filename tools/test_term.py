"""한 학기 흉내: 두 반 x 여러 회차의 답지·카드 사진을 동시에 올리고 확정한 뒤, 모든 점수와 통계를 따로 계산한 값과 비교한다.
엉뚱한 파일을 올려도 멈추지 않는지도 본다.  실행: python tools/test_term.py [회차 수]   (임시 폴더에서 실행, 실제 데이터는 건드리지 않음)
"""
import io
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

tmp = tempfile.mkdtemp(prefix="omr_term_")
os.environ["OMR_DATA_DIR"], os.environ["OMR_CONFIG"] = os.path.join(tmp, "data"), os.path.join(tmp, "config.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import test_stress as T  # noqa: E402
from omr import names as nm  # noqa: E402
from omr.keyform import FormReader  # noqa: E402
from omr.server import create_app  # noqa: E402
from simulate import fill_name, photograph  # noqa: E402
from test_answer_photo import fill, find_font  # noqa: E402

KLASS = {"1반": ["김민수", "김민서", "이서연", "이서현", "박지훈", "박지후", "최하은", "남궁민"],
         "2반": ["정우진", "황보서연", "강유나", "김민수", "윤도현", "서지안", "한예린", "오세훈"]}  # 김민수는 두 반에 한 명씩
PASSAGES = [("화법", 3), ("작문", 4), ("언어", 5), ("인문", 5), ("경제", 4), ("과학기술", 5), ("고전시가", 5), ("고전소설", 4), ("현대시", 5), ("현대소설", 5)]
L = {"REMOTE_ADDR": "127.0.0.1"}
fails = []


def check(ok, msg, quiet=False):
    if not ok:
        fails.append(msg)
    if not ok or not quiet:
        print("  통과:" if ok else "  실패:", msg)


def enc(img, ext=".jpg", q=88):
    return cv2.imencode(ext, img, [cv2.IMWRITE_JPEG_QUALITY, q] if ext == ".jpg" else [])[1].tobytes()


def main():
    n_round = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    rng, app = np.random.default_rng(2026), create_app()
    T.start()
    form = FormReader()
    call = lambda m, u, **k: getattr(app.test_client(), m)(u, environ_base=L, **k)  # noqa: E731
    send = lambda u, data, name="a.jpg": call("post", u, data={"file": (io.BytesIO(data), name)})  # noqa: E731
    ids = {(k, n): call("post", "/api/students", json={"name": n, "klass": k}).get_json()["id"] for k, v in KLASS.items() for n in v}
    passage = [p for p, c in PASSAGES for _ in range(c)]

    print("엉뚱한 파일")
    ex = call("post", "/api/exams", json={"round_no": 99, "klass": "1반"}).get_json()["id"]
    card, _, _ = T.make("neat", rng)
    good = photograph(card, rng, tight=True)
    jpg = enc(good)
    heic = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + bytes(400)
    white, black = np.full((1800, 2400, 3), 250, np.uint8), np.zeros((1800, 2400, 3), np.uint8)
    noise = rng.integers(0, 255, (1200, 1600, 3), np.uint8)
    key_form = photograph(form.ref, rng, tight=True)
    odd = {"빈 파일": b"", "글자 파일": "안녕하세요".encode(), "아이폰 HEIC": heic, "깨진 JPG": jpg[:400], "끝이 잘린 JPG": jpg[:-300], "가짜 PDF": b"%PDF-1.4 x",
           "흰 종이": enc(white), "까만 사진": enc(black), "지직거리는 사진": enc(noise), "1x1 그림": enc(white[:1, :1], ".png"),
           "아주 길쭉한 그림": enc(white[:12]), "절반만 찍힌 카드": enc(good[:, :1000]), "나머지 절반": enc(good[:, 1400:])}
    for kind, data in odd.items():
        for url in (f"/api/exams/{ex}/sheets", f"/api/exams/{ex}/key-photo?mode=key", f"/api/exams/{ex}/key-photo?mode=omr"):
            r = send(url, data)
            check(400 <= r.status_code < 500 and (r.get_json() or {}).get("error"), f"{kind} -> {url.rsplit('/', 1)[1]} {r.status_code}", quiet=True)
    check(send(f"/api/exams/{ex}/sheets", enc(key_form)).status_code == 422, "카드 자리에 답지 사진을 올리면 거절")
    check(send(f"/api/exams/{ex}/key-photo?mode=key", jpg).status_code == 422, "답지 자리에 카드 사진을 올리면 거절")
    check(send(f"/api/exams/{ex}/key-photo?mode=key", enc(key_form)).status_code == 422, "정답을 안 채운 빈 답지는 거절")
    check(not call("get", f"/api/exams/{ex}/sheets").get_json(), "거절한 사진은 카드로 남지 않음")
    ref = send(f"/api/exams/{ex}/sheets", jpg).get_json()
    big = cv2.resize(good, (8000, 6000), interpolation=cv2.INTER_CUBIC)
    rgba = cv2.cvtColor(good, cv2.COLOR_BGR2BGRA)
    exif = jpg[:2] + b"\xff\xe1\x00\x22Exif\x00\x00MM\x00\x2a\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00\x00\x00\x00\x00" + jpg[2:]
    first = call("get", f"/api/sheets/{ref['id']}").get_json()["auto"]
    for kind, data in {"4800만 화소": enc(big, q=80), "PNG": enc(good, ".png"), "투명 PNG": enc(rgba, ".png"), "흑백 JPG": enc(cv2.cvtColor(good, 6)),
                       "WEBP": enc(good, ".webp"), "회전 정보가 든 폰 사진": exif}.items():
        t = time.time()
        r = send(f"/api/exams/{ex}/sheets", data)
        got = call("get", f"/api/sheets/{r.get_json()['id']}").get_json() if r.status_code == 200 else None
        check(got and all(a == b or str(q + 1) in got["flags"] for q, (a, b) in enumerate(zip(got["auto"], first))), f"{kind} 읽기 같음 ({time.time() - t:.1f}초)")
    check(send(f"/api/exams/{ex}/sheets", b"\xff\xd8" + bytes(41 * 1024 * 1024)).status_code == 413, "40MB 넘는 파일은 거절")
    call("delete", f"/api/exams/{ex}")

    print(f"두 반 x {n_round}회")
    book, asked, total, names_ok, names_no = {}, 0, 0, 0, 0
    for rno in range(1, n_round + 1):
        for k, members in KLASS.items():
            ex = call("post", "/api/exams", json={"round_no": rno, "klass": k}).get_json()["id"]
            img, answers, points = fill(form, rng, find_font(["malgun", "gulim", "arial"][rno % 3]), 46, False)
            for again in range(4):  # 거절되면 선생님이 다시 찍는다
                r = send(f"/api/exams/{ex}/key-photo?mode=key", enc(photograph(img, rng, tight=True))).get_json()
                if "answers" in r:
                    break
                print(f"  {k} {rno}회 답지 다시 찍기: {r['error']}")
            a, p = r["answers"], r["points"]
            check(all(x in (0, y) for x, y in zip(a, answers)) and all(x in (None, y) for x, y in zip(p, points)), f"{k} {rno}회 답지: 틀린 숫자 없음(물어봄 {len(r['check'])})", quiet=True)
            answers = [x or int(rng.integers(1, 6)) for x in answers]  # 비어 있던 칸은 선생님이 채움
            points = [x or 2 for x in points]
            types = [str(rng.choice(["표현법", "내용일치", "보기문제"])) if q >= 26 else "" for q in range(45)]
            call("put", f"/api/exams/{ex}", json={"answers": answers, "points": points, "structure": {"passage": passage, "type": types, "titles": {}}})
            away = members[int(rng.integers(0, len(members)))] if rno % 2 else None
            jobs = []
            for i, name in enumerate(members):
                if name == away:
                    call("put", f"/api/exams/{ex}/absent", json={"student_id": ids[k, name], "absent": True})
                    continue
                # 실력에 따라 정답 또는 다른 답. 무응답·중복도 섞는다
                final, img = [], T.READER.ref.copy()
                for q in range(45):
                    u = rng.random()
                    c = answers[q] if u < .45 + .07 * i else int(rng.integers(1, 6))
                    if u > .985:
                        final.append(0)
                        continue
                    T._mark(img, T.READER.centers[q, c - 1], 19, 29, rng, int(rng.integers(20, 60)))
                    if u > .97:
                        T._mark(img, T.READER.centers[q, c % 5], 19, 29, rng, 40)
                        c = -1
                    final.append(c)
                img = fill_name(img, T.READER.name_centers, T.READER.card["name_grid"]["bubble"], nm.expected(name), rng)
                jobs.append((name, final, enc(photograph(img, rng, tight=True))))
            order = [jobs[j] for j in rng.permutation(len(jobs))]
            with ThreadPoolExecutor(4) as pool:  # 폰 여러 대가 한꺼번에 올림
                sheets = list(pool.map(lambda j: send(f"/api/exams/{ex}/sheets", j[2]), order))
            for (name, final, _), r in zip(order, sheets):
                r = r.get_json()
                d = call("get", f"/api/sheets/{r['id']}").get_json()
                wrong = [q + 1 for q in range(45) if d["auto"][q] != final[q] and str(q + 1) not in d["flags"]]
                check(not wrong, f"{k} {rno}회 {name} 조용히 틀린 문항 {wrong}", quiet=True)
                sid = r["name_match"]["student_id"]
                check(sid in (None, ids[k, name]), f"{k} {rno}회 {name} 이름이 다른 학생으로 감", quiet=True)
                names_ok, names_no = names_ok + (sid is not None), names_no + (sid is None)
                asked, total = asked + len(d["flags"]), total + 45
                mine = [final[q] if str(q + 1) in d["flags"] else d["auto"][q] for q in range(45)]  # 물어본 것만 선생님이 답함
                c = call("put", f"/api/sheets/{r['id']}", json={"student_id": ids[k, name], "final": mine, "confirm": True, "checked": [int(q) for q in d["flags"]]})
                check(c.status_code == 200, f"{name} 확정", quiet=True)
                book.setdefault((k, rno), {})[name] = final
            book[k, rno, "key"] = (ex, answers, points, types, away)
    print(f"  카드 {names_ok + names_no}장 · 이름 자동 {names_ok} · 물어본 문항 {asked}/{total}")

    print("따로 계산한 값과 비교")
    for k, members in KLASS.items():
        acc = {n: {} for n in members}  # 학생 -> 갈래·유형 -> [틀림, 문항]
        for rno in range(1, n_round + 1):
            ex, answers, points, types, away = book[k, rno, "key"]
            res = call("get", f"/api/exams/{ex}/results").get_json()
            mine = book[k, rno]
            score = {n: sum(p for f, a, p in zip(x, answers, points) if f == a) for n, x in mine.items()}
            check({r["name"]: r["score"] for r in res["rows"]} == score, f"{k} {rno}회 점수", quiet=True)
            check({r["name"]: r["rank"] for r in res["rows"]} == {n: 1 + sum(v > s for v in score.values()) for n, s in score.items()}, f"{k} {rno}회 등수", quiet=True)
            check(abs(res["summary"]["mean"] - sum(score.values()) / len(score)) < .0501, f"{k} {rno}회 평균", quiet=True)
            check([a["name"] for a in res["absent"]] == ([away] if away else []) and not res["missing"], f"{k} {rno}회 결시·미제출", quiet=True)
            miss = [sum(x[q] != answers[q] for x in mine.values()) for q in range(45)]
            check([x["n_wrong"] for x in res["questions"]] == miss, f"{k} {rno}회 문항별 오답", quiet=True)
            check([x["q"] for x in res["top5"]] == [q + 1 for q in sorted((q for q in range(45) if miss[q]), key=lambda q: (-miss[q], q))[:5]], f"{k} {rno}회 TOP 5", quiet=True)
            for n, x in mine.items():
                for q in range(45):
                    for tag in ((passage[q],) + ((types[q],) if q >= 26 else ())):
                        c = acc[n].setdefault(tag, [0, 0])
                        c[0] += x[q] != answers[q]
                        c[1] += 1
        for n in members:
            rep = call("get", f"/api/students/{ids[k, n]}/report").get_json()
            got = {x["name"]: [x["mine_wrong"], x["mine_asked"]] for x in rep["areas"] + rep["types"] if x["mine_asked"]}
            check(got == acc[n], f"{k} {n} 갈래·유형 누적", quiet=True)
            check(all((r["score"] is None) == (n == book[k, r["round_no"], "key"][4]) for r in rep["rounds"]), f"{k} {n} 회차별 기록", quiet=True)
    check(call("get", "/api/export.xlsx").status_code == 200, "엑셀 저장")
    print("실패", len(fails), "건" if fails else "없음")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
