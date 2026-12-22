"""가상 데이터 넣기 (화면 확인용). 실제 데이터 폴더가 아니라 지정한 폴더에만 쓴다.

실행: python tools/seed_demo.py <폴더>
그 뒤: python run.py --data <폴더> --port 8765
"""
import io
import os
import sys

if len(sys.argv) < 2:
    sys.exit("데이터를 넣을 폴더를 지정하세요.")
target = os.path.abspath(sys.argv[1])
os.makedirs(target, exist_ok=True)
os.environ["OMR_DATA_DIR"] = os.path.join(target, "data")
os.environ["OMR_CONFIG"] = os.path.join(target, "config.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from omr import names  # noqa: E402
from omr.cards import bubble_centers, load_card, name_centers  # noqa: E402
from omr.reader import imread_u  # noqa: E402
from omr.server import create_app  # noqa: E402
from simulate import fill_card, fill_name, photograph  # noqa: E402

NAMES = ["가나다", "라마바", "사아자", "차카타", "파하가", "강산들", "강산돌", "남궁별", "한여름", "한겨울"]  # 지어낸 이름


def demo_structure():
    # 한 번 끈 것이 지문 하나. 같은 갈래가 둘이면 '과학기술 2'처럼 번호가 붙는다
    parts = [("화법과 언어 복합", 3), ("화법", 3), ("언어", 4), ("과학기술", 3), ("과학기술 2", 4), ("가나복합", 6),
             ("독서와 작문 복합", 4), ("작문", 3), ("고전시가", 4), ("고전소설", 4), ("현대시", 3), ("현대소설", 4)]
    passage, qtype = [], []
    for name, n in parts:
        passage += [name] * n
        typed = name in ("고전시가", "고전소설", "현대시", "현대소설")  # 유형은 문학만
        qtype += (["표현법"] + ["내용일치"] * (n - 2) + ["보기문제"]) if typed else [""] * n
    return {"passage": passage, "type": qtype, "titles": {}}


def main():
    app = create_app()
    c = app.test_client()
    L = {"REMOTE_ADDR": "127.0.0.1"}
    rng = np.random.default_rng(42)
    card = load_card("suneung-korean")
    centers = bubble_centers(card)
    blank = imread_u(os.path.join(card["dir"], "blank.png"))
    ids = [c.post("/api/students", json={"name": n, "klass": "1반" if i < 5 else "2반"}, environ_base=L).get_json()["id"] for i, n in enumerate(NAMES)]
    skill = rng.uniform(0.55, 0.95, len(ids))
    for klass, no in [(k, n) for k in ("1반", "2반") for n in (1, 2, 3)]:  # 반마다 시험지가 다르다
        exam_id = c.post("/api/exams", json={"round_no": no, "klass": klass, "exam_date": f"2026-12-{no * 7 - (klass == '2반'):02d}"}, environ_base=L).get_json()["id"]
        key = [int(v) for v in rng.integers(1, 6, 45)]
        threes = set(int(v) for v in rng.choice(45, 10, replace=False))
        points = [3 if q in threes else 2 for q in range(45)]
        c.put(f"/api/exams/{exam_id}", json={"answers": key, "points": points}, environ_base=L)
        if no < 3:  # 3회는 화면에서 직접 드래그해 볼 수 있게 비워 둔다
            c.put(f"/api/exams/{exam_id}", json={"structure": demo_structure()}, environ_base=L)
        hard = rng.uniform(0.0, 0.5, 45)  # 문항별 난도
        trap = [int(rng.choice([x for x in range(1, 6) if x != k])) for k in key]
        for i, sid in enumerate(ids):
            if (i < 5) != (klass == "1반"):
                continue
            if no == 3 and i == 9:
                c.put(f"/api/exams/{exam_id}/absent", json={"student_id": sid, "absent": True}, environ_base=L)
                continue
            truth = []
            for q in range(45):
                right = rng.random() < min(0.98, skill[i] + 0.25 - hard[q] + 0.03 * no)
                pick = key[q] if right else (trap[q] if rng.random() < 0.6 else int(rng.choice([x for x in range(1, 6) if x != key[q]])))
                truth.append(("one", pick, 1))
            pending = no == 3 and i >= 6
            if pending:  # 검수 화면 확인용 특수 마킹
                truth[4] = ("blank", key[4], 1)
                truth[11] = ("multi", key[11], key[11] % 5 + 1)
                truth[20] = ("faint", key[20], 1)
            filled = fill_card(blank, centers, card["bubble"], truth, rng)
            if not (pending and i == 8):  # 한 명은 성명 칸을 안 칠한 경우
                filled = fill_name(filled, name_centers(card), card["name_grid"]["bubble"], names.expected(NAMES[i]), rng)
            photo = photograph(filled, rng, tight=True)
            buf = io.BytesIO(cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())
            sheet = c.post(f"/api/exams/{exam_id}/sheets", data={"file": (buf, "s.jpg")}, environ_base=L).get_json()
            if not pending:
                c.put(f"/api/sheets/{sheet['id']}", json={"student_id": sid, "confirm": True, "checked": list(range(1, 46))}, environ_base=L)
        print(f"{klass} {no}회 완료")
    print("가상 데이터 준비 완료:", target)


if __name__ == "__main__":
    main()
