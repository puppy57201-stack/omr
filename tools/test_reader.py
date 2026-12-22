"""합성 사진으로 판독 엔진 정확도 측정.

실행: python tools/test_reader.py [장수] [--card 양식] [--hard] [--tight] [--save 폴더]
'조용한 오독'(틀리게 읽고도 주의 표시가 없는 문항)이 0이어야 한다.
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from omr import names  # noqa: E402
from omr.cards import bubble_centers, load_card  # noqa: E402
from omr.reader import MULTI, Reader, imwrite_u  # noqa: E402
from simulate import fill_card, fill_name, make_truth, photograph  # noqa: E402

# 무작위로 지은 가상 이름. 일부러 한 글자만 다른 이름을 섞었다.
ROSTER = ["김민수", "김민서", "김민지", "이서연", "이서현", "박지훈", "박지후", "최하은", "남궁민", "정우진", "황보서연", "강유나"]


def main():
    args = sys.argv[1:]
    hard, tight = "--hard" in args, "--tight" in args
    save = args[args.index("--save") + 1] if "--save" in args else None
    nums = [a for a in args if a.isdigit()]
    n = int(nums[0]) if nums else 40
    card = load_card(args[args.index("--card") + 1] if "--card" in args else "suneung-korean")
    reader = Reader(card)
    centers = bubble_centers(card)
    rng = np.random.default_rng(20261210)
    if save:
        os.makedirs(save, exist_ok=True)

    total = dict(sheets=0, failed=0, q=0, silent_wrong=0, normal=0, normal_flagged=0,
                 special=0, special_ok=0, contour=0, name_ok=0, name_wrong=0, warned=0)
    roster = [{"id": i, "name": x} for i, x in enumerate(ROSTER)]
    t0 = time.time()
    for i in range(n):
        truth = make_truth(rng)
        filled = fill_card(reader.ref, centers, card["bubble"], truth, rng)
        who = i % len(ROSTER)
        if reader.name_centers is not None:
            filled = fill_name(filled, reader.name_centers, card["name_grid"]["bubble"], names.expected(ROSTER[who]), rng)
        photo = photograph(filled, rng, hard=hard, tight=tight)
        if save and i < 6:
            imwrite_u(os.path.join(save, f"photo_{i:02d}.jpg"), photo)
        res, warped = reader.read(photo)
        total["sheets"] += 1
        if not res["ok"]:
            total["failed"] += 1
            print(f"[{i}] 실패: {res['error']}")
            continue
        if save and i < 6:
            imwrite_u(os.path.join(save, f"warped_{i:02d}.jpg"), warped)
        total["contour"] += res["method"] == "contour"
        total["warned"] += bool(res["warnings"])
        if res["warnings"]:
            print(f"[{i}] 경고: {res['warnings']}")
        if reader.name_centers is not None:
            m = names.match(res["name_marks"], roster)
            total["name_ok"] += m["student_id"] == who
            total["name_wrong"] += m["student_id"] not in (who, None)
            if m["student_id"] != who:
                print(f"[{i}] 이름 {ROSTER[who]} -> {m}")
        for q, (kind, c, other) in enumerate(truth):
            got = res["answers"][q]
            flag = res["flags"].get(str(q + 1))
            want = {"blank": 0, "multi": MULTI}.get(kind, c)
            total["q"] += 1
            if got != want and not flag:
                total["silent_wrong"] += 1
                print(f"[{i}] 조용한 오독 Q{q + 1}: {kind} 정답 {want} 판독 {got} 점수 {res['scores'][q]}")
            if kind == "one":
                total["normal"] += 1
                total["normal_flagged"] += bool(flag)
                if flag:
                    print(f"[{i}] 정상 마킹인데 주의 표시 Q{q + 1}: {flag} 판독 {got}/{want} 점수 {res['scores'][q]}")
            else:
                total["special"] += 1
                total["special_ok"] += (got == want)
    dt = time.time() - t0
    print("-" * 60)
    print(f"사진 {total['sheets']}장 ({'가득 채운 ' if tight else ''}{'어려운 조건' if hard else '보통 조건'}), 장당 {dt / max(1, n):.2f}초")
    print(f"카드 찾기 실패: {total['failed']}장, 윤곽 방식으로 대체: {total['contour']}장, 경고 {total['warned']}장")
    if reader.name_centers is not None:
        print(f"이름 자동 인식: {total['name_ok']}장 맞음, 다른 학생으로 잘못 인식 {total['name_wrong']}장")
    print(f"문항 {total['q']}개 중 조용한 오독: {total['silent_wrong']}개")
    print(f"정상 마킹 {total['normal']}개 중 불필요한 주의 표시: {total['normal_flagged']}개")
    print(f"특수 마킹(무응답·이중·흐림·지운 흔적) {total['special']}개 중 값까지 맞춘 것: {total['special_ok']}개")
    return 1 if (total["silent_wrong"] or total["failed"] or total["name_wrong"]) else 0


if __name__ == "__main__":
    sys.exit(main())
