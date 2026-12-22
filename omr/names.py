"""성명 마킹(초성·중성·종성 칸)을 학생 명단과 맞춘다.

카드에서 읽은 글자를 그대로 믿지 않고, 명단에 있는 이름 중 어느 것과 맞는지만 따진다.
"""
import re

CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"                  # 19칸 (카드 인쇄 순서 = 유니코드 순서)
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"            # 21칸
JONG_ALL = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"  # 유니코드 받침 순서 (0 = 받침 없음)
# 카드의 받침 21칸. '?'는 인쇄가 작아 아직 확인하지 못한 겹받침 칸 (이름에는 거의 쓰이지 않음)
JONG = "ㄱ?ㄴ?ㄷㄹ????ㅁㅂㅅㅆㅇㅈㅊㅋㅌㅍㅎ"

ROWS = (len(CHO), len(JUNG), len(JONG))
ANY = None  # 비교하지 않는 칸


def expected(name, syllables=4):
    """이름 -> 칸별로 칠해져 있어야 할 줄 번호(1부터, 0 = 빈칸). 한글이 없으면 None."""
    hangul = re.findall("[가-힣]", name)[:syllables]
    if not hangul:
        return None
    out = []
    for ch in hangul:
        code = ord(ch) - 0xAC00
        jong = code % 28
        out += [code // 588 + 1, (code % 588) // 28 + 1]
        if jong == 0:
            out.append(0)
        else:
            row = JONG.find(JONG_ALL[jong])
            out.append(row + 1 if row >= 0 else ANY)
    return out + [0] * (3 * syllables - len(out))


def decode(marks):
    """읽은 칸 -> 화면에 보여줄 글자. 못 읽은 칸은 ?"""
    text = ""
    for i in range(0, len(marks), 3):
        c, v, f = marks[i:i + 3]
        if c == 0 and v == 0 and f == 0:
            continue
        final = " " if f == 0 else (JONG[f - 1] if f > 0 else "?")
        if c > 0 and v > 0 and final != "?":
            text += chr(0xAC00 + (c - 1) * 588 + (v - 1) * 28 + JONG_ALL.index(final))
        else:
            text += "?"
    return text


def match(marks, students):
    """students: [{id, name}]. 돌려주는 값: {level, student_id, read}

    level: exact(명단의 한 명과 모두 일치) / similar(한두 칸만 다르고 다른 후보가 없음)
           / ambiguous(같은 이름이 여러 명) / none(명단에 맞는 이름 없음) / blank(성명 칸을 안 칠함)
           / unread(성명 칸을 읽지 못함)
    """
    if not marks:
        return None
    out = {"level": "none", "student_id": None, "read": decode(marks)}
    if not any(marks):
        out["level"] = "blank"
        return out
    if all(m == -1 for m in marks):
        out["level"] = "unread"
        return out
    ranked = []
    for s in students:
        exp = expected(s["name"], len(marks) // 3)
        if exp:
            ranked.append((sum(1 for e, m in zip(exp, marks) if e is not ANY and e != m), s["id"]))
    if not ranked:
        return out
    ranked.sort()
    best = ranked[0][0]
    tied = [sid for miss, sid in ranked if miss == best]
    runner_up = ranked[1][0] if len(ranked) > 1 else 99
    if best == 0:
        if len(tied) == 1:
            out.update(level="exact", student_id=tied[0])
        else:
            out["level"] = "ambiguous"
    elif best <= 2 and runner_up >= best + 2:
        out.update(level="similar", student_id=tied[0])
    return out
