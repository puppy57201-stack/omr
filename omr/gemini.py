"""제미나이(선택 기능): OMR 교차 확인과 인쇄된 답지 읽기.

키가 없으면 아무것도 호출하지 않는다. 외부로 보내는 것은 잘라낸 이미지와 지시문뿐이다.
"""
import base64
import json
import re
import urllib.error
import urllib.request

API = "https://generativelanguage.googleapis.com/v1beta"
_picked = {}


class GeminiError(Exception):
    pass


def _request(method, path, key, body=None, timeout=90):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e)["error"]["message"]
        except Exception:
            msg = e.reason
        if e.code == 429:
            raise GeminiError("무료 한도를 넘었습니다. 잠시 뒤 다시 시도하세요. (" + str(msg)[:120] + ")")
        if e.code in (400, 401, 403):
            raise GeminiError("키 또는 요청이 거부되었습니다: " + str(msg)[:160])
        raise GeminiError(f"제미나이 오류 {e.code}: {str(msg)[:160]}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise GeminiError("제미나이에 연결하지 못했습니다: " + str(getattr(e, "reason", e))[:120])


def list_models(key):
    """generateContent를 지원하는 모델 이름 목록."""
    data = _request("GET", "/models?pageSize=200", key, timeout=30)
    out = []
    for m in data.get("models", []):
        if "generateContent" in m.get("supportedGenerationMethods", []):
            out.append(m["name"].split("/", 1)[-1])
    return out


def pick_model(key, configured="auto"):
    """'auto'면 사용 가능한 Flash 계열 중 최신 버전을 고른다."""
    if configured and configured != "auto":
        return configured
    if key in _picked:
        return _picked[key]
    best = None
    for name in list_models(key):
        m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-preview)?", name)
        if not m:
            continue
        rank = (float(m.group(1)), 0 if m.group(2) else 1)
        if best is None or rank > best[0]:
            best = (rank, name)
    if best is None:
        raise GeminiError("사용할 수 있는 Flash 모델을 찾지 못했습니다. 설정에서 모델 이름을 직접 지정하세요.")
    _picked[key] = best[1]
    return best[1]


def _generate_json(key, model, jpeg_bytes, prompt):
    body = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg_bytes).decode("ascii")}},
            {"text": prompt},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    data = _request("POST", f"/models/{model}:generateContent", key, body)
    try:
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        return json.loads(text)
    except Exception:
        raise GeminiError("제미나이 응답을 해석하지 못했습니다.")


OMR_PROMPT = (
    "This is a cropped photo of a multiple-choice OMR answer sheet. It has questions numbered 1 to {nq}, "
    "each with {nc} bubbles for choices 1 to {nc}. For every question, report which bubbles are filled in "
    "with dark pen. An empty printed bubble is not a mark. Return JSON only: "
    '{{"answers":[{{"q":1,"marked":[3]}}, ...]}} with one entry per question from 1 to {nq}, '
    '"marked" being a list of the filled choice numbers (empty list if none, several if several).'
)

KEY_PROMPT = (
    "This image is the answer key of a Korean mock exam with {nq} five-choice questions. "
    "Extract the correct answer for every question number from 1 to {nq} (circled digits ①②③④⑤ mean 1-5), "
    "and the points (배점) of each question if the image shows them. The sheet is usually a table whose columns "
    "번호 (question number), 정답 (answer) and 배점 (points, 2 or 3) repeat in several side-by-side blocks, and the "
    "entries may be handwritten. Do not mix up the three columns. Return JSON only: "
    '{{"items":[{{"q":1,"answer":3,"points":2}}, ...]}}. Use null for anything you cannot read; do not guess.'
)


def read_omr(key, model, jpeg_bytes, nq, nc):
    """문항별 답: 1~5, 무응답 0, 이중 마킹 -1, 못 읽음 None."""
    data = _generate_json(key, model, jpeg_bytes, OMR_PROMPT.format(nq=nq, nc=nc))
    out = [None] * nq
    for item in data.get("answers", []) if isinstance(data, dict) else []:
        try:
            q = int(item["q"])
            marked = [int(v) for v in item.get("marked", []) if 1 <= int(v) <= nc]
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= q <= nq:
            out[q - 1] = 0 if not marked else (marked[0] if len(set(marked)) == 1 else -1)
    return out


def read_answer_key(key, model, jpeg_bytes, nq):
    """(정답 목록, 배점 목록). 못 읽은 칸은 0 / None."""
    data = _generate_json(key, model, jpeg_bytes, KEY_PROMPT.format(nq=nq))
    answers, points = [0] * nq, [None] * nq
    for item in data.get("items", []) if isinstance(data, dict) else []:
        try:
            q = int(item["q"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 1 <= q <= nq:
            continue
        a, p = item.get("answer"), item.get("points")
        if isinstance(a, int) and 1 <= a <= 5:
            answers[q - 1] = a
        if isinstance(p, int) and 1 <= p <= 10:
            points[q - 1] = p
    return answers, points
