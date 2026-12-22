"""웹 서버: 화면과 API."""
import base64
import collections
import hmac
import io
import os
import queue
import socket
import threading
import time
from urllib.parse import urlsplit

import cv2
from flask import Flask, g, jsonify, redirect, request, send_file, session

from . import config as cfgmod
from . import db, export, gemini, grading, keypdf, names, structure
from .keyform import FormReader, form_dirs, read_key_photo
from .cards import list_cards, load_card
from .reader import Reader, decode_image, imread_u, imwrite_u

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
LOCAL = ("127.0.0.1", "::1")


def lan_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if not info[4][0].startswith("127."):
                ips.add(info[4][0])
    except (OSError, UnicodeError):
        pass
    try:  # 컴퓨터 이름으로 못 찾을 때: 바깥으로 나가는 길에 쓰는 주소 (실제로 보내지는 않는다)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            if not s.getsockname()[0].startswith(("127.", "0.")):
                ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ips)


def create_app():
    cfg = cfgmod.load()
    db.init()
    app = Flask(__name__, static_folder=WEB, static_url_path="/static")
    app.secret_key = cfg["secret"]
    app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
    app.config["JSON_AS_ASCII"] = False
    st = {"reader": None, "form": None, "lock": threading.Lock(), "fails": {}, "ai_queue": queue.Queue()}
    # 다른 기기의 화면이 바로 따라오게 하는 변경 알림. rev는 기록이 바뀔 때마다 1씩 늘고, boot는 프로그램을 켤 때마다 바뀐다.
    live = {"rev": 0, "boot": f"{time.time():.3f}", "log": collections.deque(maxlen=300), "cond": threading.Condition()}

    def touch(who=""):
        with live["cond"]:
            live["rev"] += 1
            live["log"].append((live["rev"], who))
            live["cond"].notify_all()

    # ---------- 공통 ----------
    def err(msg, code=400, **extra):
        return jsonify(error=msg, **extra), code

    def is_local():
        return request.remote_addr in LOCAL

    def reader():
        with st["lock"]:
            if st["reader"] is None:
                st["reader"] = Reader(load_card(cfg["card"]))
            return st["reader"]

    def card_info():
        c = reader().card
        return {"id": c["id"], "name": c.get("name", c["id"]), "width": c["width"], "height": c["height"],
                "bubble": c["bubble"], "num_questions": c["num_questions"], "num_choices": c["num_choices"]}

    def ai_enabled():
        return bool(cfg.get("gemini_api_key"))

    def exam_dict(row):
        d = dict(row)
        d["answers"] = db.loads(row["answers"], [])
        d["points"] = db.loads(row["points"], [])
        d["structure"] = db.loads(row["structure"])
        d["key_ready"] = grading.key_ready(d["answers"])
        return d

    def get_exam(con, exam_id):
        row = con.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        return exam_dict(row) if row else None

    def students(con, only_active=False, klass=None):
        """klass를 주면 그 반 학생만."""
        sql = "SELECT * FROM students" + (" WHERE active=1" if only_active else "") + " ORDER BY klass, name"
        return [dict(r) for r in con.execute(sql) if not klass or r["klass"] == klass]

    def roster(con, exam):
        """이 회차를 보는 학생: 회차의 반 학생과, 반을 옮겼어도 이 회차에 기록이 있는 학생. 반 없는 회차는 전체."""
        seen = {r[0] for r in con.execute("SELECT student_id FROM sheets WHERE exam_id=? AND status='confirmed' "
                                          "UNION SELECT student_id FROM absences WHERE exam_id=?", (exam["id"],) * 2)}
        return [s for s in students(con) if not exam["klass"] or s["klass"] == exam["klass"] or s["id"] in seen]

    def klass_exams(con, klass, sid=None):
        """반의 회차들(반마다 시험지가 다르다). sid를 주면 그 학생의 기록이 있는 다른 반 회차도 넣는다."""
        return [exam_dict(r) for r in con.execute(
            "SELECT * FROM exams WHERE klass=? OR id IN (SELECT exam_id FROM sheets WHERE student_id=? AND status='confirmed') "
            "OR id IN (SELECT exam_id FROM absences WHERE student_id=?) ORDER BY round_no, klass", (klass, sid, sid))]

    def confirmed_sheets(con, exam_id):
        rows = con.execute("SELECT id, student_id, final_answers FROM sheets WHERE exam_id=? AND status='confirmed' "
                           "AND student_id IS NOT NULL", (exam_id,))
        return [{"id": r["id"], "student_id": r["student_id"], "final": db.loads(r["final_answers"])} for r in rows]

    def merged_flags(auto, ai, flags):
        out = dict(flags or {})
        if ai:
            for i, (a, b) in enumerate(zip(auto, ai)):
                if b is not None and a != b:
                    out.setdefault(str(i + 1), "ai_diff")
        return out

    def sheet_summary(r, roster):
        info = db.loads(r["info"], {})
        auto, ai = db.loads(r["auto_answers"], []), db.loads(r["ai_answers"])
        return {"id": r["id"], "exam_id": r["exam_id"], "student_id": r["student_id"], "status": r["status"],
                "n_flags": len(merged_flags(auto, ai, db.loads(r["flags"], {}))),
                "warnings": info.get("warnings", []), "ai_status": info.get("ai_status", "off"),
                # 명단은 나중에 바뀔 수 있으므로 저장하지 않고 볼 때마다 맞춰 본다
                "name_match": names.match(info.get("name_marks"), roster), "created_at": r["created_at"]}

    # ---------- 접속 보호 (다른 기기는 PIN 필요) ----------
    def pin_token():
        return hmac.new(cfg["secret"].encode(), cfg["pin"].encode(), "sha256").hexdigest()

    @app.before_request
    def guard():
        g.rev = live["rev"]  # 이 요청이 읽기 시작할 때의 번호. 읽는 사이 바뀐 것을 놓치지 않게 낮은 쪽으로 알려 준다
        # 다른 웹사이트가 브라우저를 거쳐 이 프로그램에 접근하는 것을 막는다
        origin = request.headers.get("Origin")
        if (origin and urlsplit(origin).netloc != request.host) or (
                is_local() and urlsplit("//" + request.host).hostname not in ("localhost", "127.0.0.1", "::1")):
            return err("허용되지 않은 접근입니다.", 403)
        if is_local() or request.path in ("/login", "/api/login") or request.path.startswith("/static/"):
            return None
        if hmac.compare_digest(session.get("t", ""), pin_token()):
            return None
        if request.path.startswith(("/api/", "/img/")):
            return err("접속 번호를 먼저 입력하세요.", 401)
        return redirect("/login")

    @app.after_request
    def note_change(resp):
        path = request.path
        if path.startswith("/api/"):
            quiet = path in ("/api/login", "/api/gemini/test") or path.endswith("/key-photo")  # 기록을 바꾸지 않는 요청
            if request.method in ("POST", "PUT", "DELETE") and resp.status_code < 400 and not quiet:
                touch(request.headers.get("X-Client", ""))
            resp.headers["X-Rev"] = str(g.get("rev", live["rev"]))
            resp.headers["Cache-Control"] = "no-store"
        elif path == "/" or path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"  # 새 판으로 바꾼 뒤 옛 화면 파일이 남지 않게 매번 확인
        return resp

    @app.get("/api/live")
    def live_wait():
        """기록이 바뀔 때까지(최대 wait초) 기다렸다가 알려 준다. others: 이 기기 말고 다른 곳에서 바꾼 것이 있는가."""
        since = request.args.get("since", type=int)
        wait = min(25.0, max(0.0, request.args.get("wait", 0.0, type=float)))
        me = request.headers.get("X-Client", "")
        end = time.monotonic() + wait
        with live["cond"]:
            while since is not None and since == live["rev"]:
                left = end - time.monotonic()
                if left <= 0:
                    break
                live["cond"].wait(left)
            rev, log = live["rev"], list(live["log"])
        if since is None or since == rev:
            others = False
        elif since > rev or (log and since < log[0][0] - 1):  # 프로그램이 다시 켜졌거나 너무 오래 전
            others = True
        else:
            others = any(n > since and who != me for n, who in log)
        return jsonify(rev=rev, boot=live["boot"], others=others)

    @app.get("/login")
    def login_page():
        return send_file(os.path.join(WEB, "login.html"))

    @app.post("/api/login")
    def login():
        ip, now = request.remote_addr, time.time()
        recent = [t for t in st["fails"].get(ip, []) if now - t < 300]
        if len(recent) >= 5:
            return err("여러 번 틀렸습니다. 5분 뒤 다시 시도하세요.", 429)
        pin = str((request.get_json(silent=True) or {}).get("pin", ""))
        if hmac.compare_digest(pin.encode(), cfg["pin"].encode()):
            session.permanent = True
            session["t"] = pin_token()
            st["fails"].pop(ip, None)
            return jsonify(ok=True)
        st["fails"][ip] = recent + [now]
        return err("접속 번호가 맞지 않습니다.", 403)

    @app.get("/")
    def index():
        return send_file(os.path.join(WEB, "index.html"))

    # ---------- 전체 상태 ----------
    @app.get("/api/state")
    def state():
        con = db.connect()
        try:
            exams = []
            for r in con.execute("SELECT * FROM exams ORDER BY klass, round_no"):
                e = exam_dict(r)
                c = con.execute("SELECT SUM(status='confirmed') AS c, SUM(status='pending') AS p FROM sheets "
                                "WHERE exam_id=?", (e["id"],)).fetchone()
                e["confirmed"], e["pending"] = c["c"] or 0, c["p"] or 0
                e["absent"] = [x["student_id"] for x in
                               con.execute("SELECT student_id FROM absences WHERE exam_id=?", (e["id"],))]
                exams.append(e)
            out = {"students": students(con), "exams": exams, "card": card_info(),
                   "num_rounds": cfg["num_rounds"], "ai": ai_enabled(), "local": is_local()}
            if is_local():
                out["access"] = {"pin": cfg["pin"], "urls": [f"http://{ip}:{cfg['port']}" for ip in lan_ips()]}
            return jsonify(out)
        finally:
            con.close()

    # ---------- 학생 ----------
    @app.post("/api/students")
    def add_student():
        body = request.get_json(silent=True) or {}
        name, klass = str(body.get("name", "")).strip(), str(body.get("klass") or "").strip()[:20]
        if not name:
            return err("이름을 입력하세요.")
        con = db.connect()
        try:
            if con.execute("SELECT 1 FROM students WHERE name=? AND klass=? AND active=1", (name, klass)).fetchone():
                return err("같은 반에 같은 이름의 학생이 이미 있습니다. 구분되게 입력하세요. (예: 김민수A)")
            with con:
                cur = con.execute("INSERT INTO students(name,klass) VALUES(?,?)", (name, klass))
            return jsonify(id=cur.lastrowid, name=name, klass=klass, active=1)
        finally:
            con.close()

    @app.put("/api/students/<int:sid>")
    def edit_student(sid):
        body = request.get_json(silent=True) or {}
        con = db.connect()
        try:
            with con:
                if "name" in body and str(body["name"]).strip():
                    con.execute("UPDATE students SET name=? WHERE id=?", (str(body["name"]).strip(), sid))
                if "klass" in body:
                    con.execute("UPDATE students SET klass=? WHERE id=?", (str(body["klass"] or "").strip()[:20], sid))
                if "active" in body:
                    con.execute("UPDATE students SET active=? WHERE id=?", (1 if body["active"] else 0, sid))
            return jsonify(ok=True)
        finally:
            con.close()

    @app.delete("/api/students/<int:sid>")
    def del_student(sid):
        con = db.connect()
        try:
            with con:
                if con.execute("SELECT 1 FROM sheets WHERE student_id=?", (sid,)).fetchone():
                    con.execute("UPDATE students SET active=0 WHERE id=?", (sid,))  # 기록이 있으면 숨기기만
                    return jsonify(ok=True, hidden=True)
                con.execute("DELETE FROM absences WHERE student_id=?", (sid,))
                con.execute("DELETE FROM students WHERE id=?", (sid,))
            return jsonify(ok=True)
        finally:
            con.close()

    @app.put("/api/klass")
    def rename_klass():
        """반 이름 바꾸기: 그 반 학생과 회차를 함께 옮긴다."""
        body = request.get_json(silent=True) or {}
        old, new = str(body.get("old") or ""), str(body.get("new") or "").strip()[:20]
        if not old or not new:
            return err("반 이름을 입력하세요.")
        con = db.connect()
        try:
            if con.execute("SELECT 1 FROM students WHERE klass=? UNION SELECT 1 FROM exams WHERE klass=?", (new, new)).fetchone():
                return err(f"{new}은(는) 이미 있는 반 이름입니다.")
            with con:
                con.execute("UPDATE students SET klass=? WHERE klass=?", (new, old))
                con.execute("UPDATE exams SET klass=? WHERE klass=?", (new, old))
            return jsonify(ok=True)
        finally:
            con.close()

    # ---------- 회차 (반마다 따로) ----------
    @app.post("/api/exams")
    def add_exam():
        body = request.get_json(silent=True) or {}
        try:
            no = int(body.get("round_no"))
        except (TypeError, ValueError):
            return err("회차 번호가 필요합니다.")
        klass = str(body.get("klass") or "").strip()[:20]
        nq = reader().nq
        con = db.connect()
        try:
            if con.execute("SELECT 1 FROM exams WHERE round_no=? AND klass=?", (no, klass)).fetchone():
                return err(f"{klass} {no}회는".strip() + " 이미 있습니다.")
            with con:
                cur = con.execute("INSERT INTO exams(round_no,title,exam_date,answers,points,created_at,klass) VALUES(?,?,?,?,?,?,?)",
                                  (no, str(body.get("title") or f"{no}회"), str(body.get("exam_date") or ""),
                                   db.dumps([0] * nq), db.dumps([2] * nq), db.now(), klass))
            return jsonify(id=cur.lastrowid)
        finally:
            con.close()

    @app.put("/api/exams/<int:exam_id>")
    def edit_exam(exam_id):
        body = request.get_json(silent=True) or {}
        con = db.connect()
        try:
            exam = get_exam(con, exam_id)
            if not exam:
                return err("회차를 찾을 수 없습니다.", 404)
            nq = len(exam["answers"])
            sets, args = [], []
            if "title" in body:
                sets.append("title=?"); args.append(str(body["title"]).strip() or exam["title"])
            if "exam_date" in body:
                sets.append("exam_date=?"); args.append(str(body["exam_date"]))
            if "klass" in body:
                klass = str(body["klass"] or "").strip()[:20]
                if con.execute("SELECT 1 FROM exams WHERE round_no=? AND klass=? AND id<>?", (exam["round_no"], klass, exam_id)).fetchone():
                    return err(f"{klass or '반 미지정'}에는 이미 {exam['round_no']}회가 있습니다.")
                sets.append("klass=?"); args.append(klass)
            if "answers" in body:
                a = body["answers"]
                if not (isinstance(a, list) and len(a) == nq and all(isinstance(v, int) and 0 <= v <= 5 for v in a)):
                    return err("정답 형식이 올바르지 않습니다.")
                sets.append("answers=?"); args.append(db.dumps(a))
            if "points" in body:
                p = body["points"]
                if not (isinstance(p, list) and len(p) == nq and all(isinstance(v, int) and 0 <= v <= 20 for v in p)):
                    return err("배점 형식이 올바르지 않습니다.")
                sets.append("points=?"); args.append(db.dumps(p))
            if "structure" in body:
                st_value = structure.clean(body["structure"], nq)
                if st_value is None:
                    return err("지문·유형 형식이 올바르지 않습니다.")
                sets.append("structure=?"); args.append(db.dumps(st_value))
            if sets:
                with con:
                    con.execute(f"UPDATE exams SET {','.join(sets)} WHERE id=?", args + [exam_id])
            return jsonify(ok=True)
        finally:
            con.close()

    @app.delete("/api/exams/<int:exam_id>")
    def del_exam(exam_id):
        con = db.connect()
        try:
            ids = [r["id"] for r in con.execute("SELECT id FROM sheets WHERE exam_id=?", (exam_id,))]
            with con:
                con.execute("DELETE FROM exams WHERE id=?", (exam_id,))
            for sid in ids:
                db.remove_images(sid)
            return jsonify(ok=True, removed_sheets=len(ids))
        finally:
            con.close()

    @app.put("/api/exams/<int:exam_id>/absent")
    def set_absent(exam_id):
        body = request.get_json(silent=True) or {}
        sid, absent = body.get("student_id"), bool(body.get("absent"))
        con = db.connect()
        try:
            with con:
                if absent:
                    if con.execute("SELECT 1 FROM sheets WHERE exam_id=? AND student_id=? AND status='confirmed'",
                                   (exam_id, sid)).fetchone():
                        return err("이미 확정된 카드가 있는 학생입니다.", 409)
                    con.execute("INSERT OR IGNORE INTO absences(exam_id,student_id) VALUES(?,?)", (exam_id, sid))
                else:
                    con.execute("DELETE FROM absences WHERE exam_id=? AND student_id=?", (exam_id, sid))
            return jsonify(ok=True)
        finally:
            con.close()

    # ---------- 답지 사진 읽기 (제안만 돌려주고 저장은 화면에서 확인 후) ----------
    @app.post("/api/exams/<int:exam_id>/key-photo")
    def key_photo(exam_id):
        f = request.files.get("file")
        if not f:
            return err("사진 파일이 없습니다.")
        data = f.read()
        mode = request.args.get("mode", "omr")
        rd = reader()
        scan = keypdf.scanned_page(data) if data[:5] == b"%PDF-" else None
        if scan:
            data, mode = scan, "key"
        if data[:5] == b"%PDF-":
            try:
                answers, points = keypdf.read_key_pdf(data, rd.nq)
            except keypdf.KeyPdfError as e:
                return err(str(e), 422)
            unread = [i + 1 for i, (a, p) in enumerate(zip(answers, points)) if not a or (p is None and any(points))]
            return jsonify(answers=answers, points=points, check=unread, source="pdf")
        if mode == "key":  # 답지 양식 사진: 영상처리로 읽는다
            img = decode_image(data)
            if img is None:
                return err("이미지를 열 수 없습니다. JPG나 PNG로 다시 올려 주세요.")
            with st["lock"]:
                if st["form"] is None:
                    st["form"] = [FormReader(d) for d in form_dirs()]
                res, sheet = read_key_photo(st["form"], img)
            if res["ok"]:
                answers, points = res["answers"], res["points"]
                if not any(answers):
                    return err("답지의 정답 칸에서 숫자를 읽지 못했습니다. 정답을 채운 답지인지, 사진이 흐리지 않은지 확인하세요.", 422)
                unread = [i + 1 for i, (a, p) in enumerate(zip(answers, points)) if not a or (p is None and any(points))]
                small = cv2.resize(sheet, (1200, sheet.shape[0] * 1200 // sheet.shape[1]), interpolation=cv2.INTER_AREA)
                preview = base64.b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()).decode("ascii")
                return jsonify(answers=answers, points=points, check=unread, warnings=res["warnings"], source="photo",
                               preview="data:image/jpeg;base64," + preview)
            if not ai_enabled() or res.get("unclear"):  # 흐린 답지를 AI가 짐작해서 읽게 하지 않는다
                return err(res["error"], 422)
            # 다른 모양의 답지면, 키가 있을 때만 AI로 읽어 본다
            scale = min(1.0, 2000 / max(img.shape[:2]))
            if scale < 1:
                img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
            try:
                model = gemini.pick_model(cfg["gemini_api_key"], cfg["gemini_model"])
                answers, points = gemini.read_answer_key(cfg["gemini_api_key"], model, buf.tobytes(), rd.nq)
            except gemini.GeminiError as e:
                return err(str(e), 502)
            if not any(answers):
                return err("답지에서 정답을 찾지 못했습니다. 정답이 적힌 답지인지 확인하고 다시 찍어 주세요.", 422)
            # 배점 칸이 있는 답지라면 못 읽은 배점도 묻는다(말없이 2점으로 두지 않는다)
            points = [p if p in (2, 3) else None for p in points]
            unread = [i + 1 for i, (a, p) in enumerate(zip(answers, points)) if not a or (p is None and any(points))]
            return jsonify(answers=answers, points=points, check=unread, source="ai")
        with st["lock"]:
            res, _ = rd.read(decode_image(data))
        if not res["ok"]:
            return err(res["error"], 422)
        # 애매한 문항은 비워서 돌려주고 선생님이 직접 채우게 한다
        answers = [a if a > 0 and str(i + 1) not in res["flags"] else 0 for i, a in enumerate(res["answers"])]
        return jsonify(answers=answers, points=None, check=sorted(int(k) for k in res["flags"]),
                       warnings=res["warnings"], source="omr")

    # ---------- 학생 카드 ----------
    def ai_crop(rd, warped):
        """AI로 보낼 영역: 답안 칸만. 이름 칸은 기본적으로 가린다."""
        img = warped.copy()
        nb = rd.card.get("name_box")
        if nb and not cfg.get("ai_send_name"):
            x, y, w, h = [int(v) for v in nb]
            img[y:y + h, x:x + w] = 255
        box = rd.card.get("ai_box")
        if box:
            x0, y0, w, h = [int(v) for v in box]
            return img[y0:y0 + h, x0:x0 + w]
        pts = rd.centers.reshape(-1, 2)
        bw, bh = rd.bw, rd.bh
        x0 = int(max(0, pts[:, 0].min() - bw * 5)); x1 = int(min(rd.W, pts[:, 0].max() + bw * 2))
        y0 = int(max(0, pts[:, 1].min() - bh * 2)); y1 = int(min(rd.H, pts[:, 1].max() + bh * 2))
        return img[y0:y1, x0:x1]

    def ai_worker():
        while True:
            sheet_id = st["ai_queue"].get()
            status, answers, message = "error", None, ""
            try:
                rd = reader()
                warped = imread_u(db.image_path(sheet_id, "warp"))
                ok, buf = cv2.imencode(".jpg", ai_crop(rd, warped), [cv2.IMWRITE_JPEG_QUALITY, 90])
                model = gemini.pick_model(cfg["gemini_api_key"], cfg["gemini_model"])
                answers = gemini.read_omr(cfg["gemini_api_key"], model, buf.tobytes(), rd.nq, rd.nc)
                status = "done"
            except gemini.GeminiError as e:
                message = str(e)
            except Exception as e:  # 파일이 지워진 경우 등
                message = "교차 확인 중 오류: " + str(e)[:120]
            con = db.connect()
            try:
                row = con.execute("SELECT info FROM sheets WHERE id=?", (sheet_id,)).fetchone()
                if row:
                    info = db.loads(row["info"], {})
                    info["ai_status"], info["ai_error"] = status, message
                    with con:
                        con.execute("UPDATE sheets SET ai_answers=?, info=? WHERE id=?",
                                    (db.dumps(answers) if answers else None, db.dumps(info), sheet_id))
                    touch()
            finally:
                con.close()
            time.sleep(1.0)  # 무료 한도(분당 요청 수)를 넘지 않게 천천히

    if ai_enabled():  # 교차 확인이 끝나기 전에 프로그램을 껐던 카드를 이어서 한다
        con = db.connect()
        for r in con.execute("SELECT id, info FROM sheets WHERE status='pending'"):
            if db.loads(r["info"], {}).get("ai_status") == "pending":
                st["ai_queue"].put(r["id"])
        con.close()
    threading.Thread(target=ai_worker, daemon=True).start()

    @app.post("/api/exams/<int:exam_id>/sheets")
    def upload_sheet(exam_id):
        f = request.files.get("file")
        if not f:
            return err("사진 파일이 없습니다.")
        data = f.read()
        con = db.connect()
        try:
            exam = get_exam(con, exam_id)
            if not exam:
                return err("회차를 찾을 수 없습니다.", 404)
            rd = reader()
            img = decode_image(data)
            with st["lock"]:
                res, warped = rd.read(img)
            if not res["ok"]:
                return err(res["error"], 422)
            info = {"warnings": res["warnings"], "method": res["method"], "centers": res["centers"],
                    "scores": res["scores"], "name_marks": res["name_marks"],
                    "ai_status": "pending" if ai_enabled() else "off"}
            with con:
                cur = con.execute(
                    "INSERT INTO sheets(exam_id,status,auto_answers,final_answers,flags,info,created_at) VALUES(?,?,?,?,?,?,?)",
                    (exam_id, "pending", db.dumps(res["answers"]), db.dumps(res["answers"]),
                     db.dumps(res["flags"]), db.dumps(info), db.now()))
            sid = cur.lastrowid
            if data[:2] == b"\xff\xd8":
                with open(db.image_path(sid, "orig"), "wb") as out:
                    out.write(data)
            else:
                imwrite_u(db.image_path(sid, "orig"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
            imwrite_u(db.image_path(sid, "warp"), warped, [cv2.IMWRITE_JPEG_QUALITY, 90])
            name = rd.crop(warped, "name_box")
            if name is not None and name.size:
                imwrite_u(db.image_path(sid, "name"), name, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ai_enabled():
                st["ai_queue"].put(sid)
            return jsonify(sheet_summary(con.execute("SELECT * FROM sheets WHERE id=?", (sid,)).fetchone(),
                                         students(con, True, exam["klass"])))
        finally:
            con.close()

    @app.get("/api/exams/<int:exam_id>/sheets")
    def list_sheets(exam_id):
        con = db.connect()
        try:
            exam = get_exam(con, exam_id)
            if not exam:
                return err("회차를 찾을 수 없습니다.", 404)
            rows = con.execute("SELECT * FROM sheets WHERE exam_id=? ORDER BY id", (exam_id,)).fetchall()
            names_in = students(con, True, exam["klass"])  # 이름은 이 회차의 반 명단에서만 찾는다
            return jsonify([sheet_summary(r, names_in) for r in rows])
        finally:
            con.close()

    @app.get("/api/sheets/<int:sid>")
    def get_sheet(sid):
        con = db.connect()
        try:
            r = con.execute("SELECT * FROM sheets WHERE id=?", (sid,)).fetchone()
            if not r:
                return err("카드를 찾을 수 없습니다.", 404)
            info = db.loads(r["info"], {})
            auto, ai = db.loads(r["auto_answers"], []), db.loads(r["ai_answers"])
            out = sheet_summary(r, students(con, True, get_exam(con, r["exam_id"])["klass"]))
            out.update(auto=auto, ai=ai, final=db.loads(r["final_answers"], auto),
                       flags=merged_flags(auto, ai, db.loads(r["flags"], {})),
                       centers=info.get("centers"), ai_error=info.get("ai_error", ""),
                       has_name=os.path.isfile(db.image_path(sid, "name")))
            return jsonify(out)
        finally:
            con.close()

    @app.put("/api/sheets/<int:sid>")
    def edit_sheet(sid):
        body = request.get_json(silent=True) or {}
        con = db.connect()
        try:
            r = con.execute("SELECT * FROM sheets WHERE id=?", (sid,)).fetchone()
            if not r:
                return err("카드를 찾을 수 없습니다.", 404)
            nq = len(db.loads(r["auto_answers"], []))
            student_id = body.get("student_id", r["student_id"])
            final = body.get("final", db.loads(r["final_answers"]))
            if not grading.valid_answers(final, nq):
                return err("답안 형식이 올바르지 않습니다.")
            status = r["status"]
            removed = None
            if "confirm" in body:
                status = "confirmed" if body["confirm"] else "pending"
            if status == "confirmed":
                if not student_id or not con.execute("SELECT 1 FROM students WHERE id=?", (student_id,)).fetchone():
                    return err("학생을 선택하세요.")
                if r["status"] == "pending":  # 애매한 문항은 선생님이 하나씩 답해야 확정된다
                    asked = merged_flags(db.loads(r["auto_answers"], []), db.loads(r["ai_answers"]), db.loads(r["flags"], {}))
                    done = {str(q) for q in body.get("checked") or []}
                    left = sorted((int(q) for q in asked if q not in done))
                    if left:
                        return err("아직 답을 고르지 않은 문항이 있습니다: " + ", ".join(f"{q}번" for q in left), unchecked=left)
                other = con.execute("SELECT id FROM sheets WHERE exam_id=? AND student_id=? AND status='confirmed' AND id<>?",
                                    (r["exam_id"], student_id, sid)).fetchone()
                if other and not body.get("replace"):
                    return err("이 학생은 이번 회차에 이미 확정된 카드가 있습니다.", 409, conflict=True)
                if other:
                    removed = other["id"]
            with con:
                if removed:
                    con.execute("DELETE FROM sheets WHERE id=?", (removed,))
                con.execute("UPDATE sheets SET student_id=?, final_answers=?, status=?, confirmed_at=? WHERE id=?",
                            (student_id, db.dumps(final), status,
                             db.now() if status == "confirmed" else None, sid))
                if status == "confirmed":
                    con.execute("DELETE FROM absences WHERE exam_id=? AND student_id=?", (r["exam_id"], student_id))
            if removed:
                db.remove_images(removed)
            return jsonify(ok=True, status=status)
        finally:
            con.close()

    @app.delete("/api/sheets/<int:sid>")
    def del_sheet(sid):
        con = db.connect()
        try:
            with con:
                con.execute("DELETE FROM sheets WHERE id=?", (sid,))
            db.remove_images(sid)
            return jsonify(ok=True)
        finally:
            con.close()

    @app.post("/api/sheets/<int:sid>/ai")
    def retry_ai(sid):
        if not ai_enabled():
            return err("제미나이 키가 설정되지 않았습니다.")
        con = db.connect()
        try:
            r = con.execute("SELECT info FROM sheets WHERE id=?", (sid,)).fetchone()
            if not r:
                return err("카드를 찾을 수 없습니다.", 404)
            info = db.loads(r["info"], {})
            info["ai_status"] = "pending"
            with con:
                con.execute("UPDATE sheets SET info=? WHERE id=?", (db.dumps(info), sid))
            st["ai_queue"].put(sid)
            return jsonify(ok=True)
        finally:
            con.close()

    @app.get("/img/<int:sid>/<kind>")
    def image(sid, kind):
        if kind not in ("orig", "warp", "name"):
            return err("없는 이미지입니다.", 404)
        path = db.image_path(sid, kind)
        if not os.path.isfile(path):
            return err("없는 이미지입니다.", 404)
        return send_file(path, mimetype="image/jpeg", max_age=0)

    # ---------- 결과 ----------
    @app.get("/api/exams/<int:exam_id>/results")
    def results(exam_id):
        con = db.connect()
        try:
            exam = get_exam(con, exam_id)
            if not exam:
                return err("회차를 찾을 수 없습니다.", 404)
            if not exam["key_ready"]:
                return jsonify(ready=False, reason="정답이 아직 다 입력되지 않았습니다.")
            absent = {r["student_id"] for r in con.execute("SELECT student_id FROM absences WHERE exam_id=?", (exam_id,))}
            res = grading.exam_results(exam["answers"], exam["points"], confirmed_sheets(con, exam_id),
                                       roster(con, exam), absent, exam["structure"])
            res["ready"] = True
            res["pending"] = con.execute("SELECT COUNT(*) FROM sheets WHERE exam_id=? AND status='pending'",
                                         (exam_id,)).fetchone()[0]
            return jsonify(res)
        finally:
            con.close()

    def klass_trends(con, klass):
        """한 반의 회차들과 점수 추이."""
        exams = klass_exams(con, klass)
        by_exam = {e["id"]: confirmed_sheets(con, e["id"]) for e in exams}
        seen = {x["student_id"] for rows in by_exam.values() for x in rows}
        members = [x for x in students(con) if not klass or x["klass"] == klass or x["id"] in seen]
        return exams, by_exam, grading.trends(exams, by_exam, members)

    def graded_rounds(con, exams):
        """정답이 있는 회차마다 (구성, 학생별 틀린 문항). 지문·유형 누적 집계용."""
        out = []
        for e in exams:
            rows = []
            if e["key_ready"]:
                rows = [{"student_id": s["student_id"], "wrong": grading.grade(s["final"], e["answers"], e["points"])[1]}
                        for s in confirmed_sheets(con, e["id"])]
            out.append((e["structure"], rows))
        return out

    @app.get("/api/trends")
    def trends():
        con = db.connect()
        try:
            exams, _, trend = klass_trends(con, request.args.get("klass", ""))
            return jsonify(dict(trend, **structure.cumulative(graded_rounds(con, exams))))
        finally:
            con.close()

    @app.get("/api/students/<int:sid>/report")
    def report(sid):
        con = db.connect()
        try:
            stu = con.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not stu:
                return err("학생을 찾을 수 없습니다.", 404)
            rounds, exams = [], klass_exams(con, stu["klass"], sid)
            for e in exams:
                item = {"exam_id": e["id"], "round_no": e["round_no"], "title": e["title"], "exam_date": e["exam_date"], "score": None}
                if e["key_ready"]:
                    absent = {x["student_id"] for x in
                              con.execute("SELECT student_id FROM absences WHERE exam_id=?", (e["id"],))}
                    res = grading.exam_results(e["answers"], e["points"], confirmed_sheets(con, e["id"]), roster(con, e), absent)
                    item["absent"] = sid in absent
                    item["mean"], item["n"] = res["summary"].get("mean"), res["summary"]["n"]
                    item["total"] = res["summary"]["total"]
                    mine = next((x for x in res["rows"] if x["student_id"] == sid), None)
                    if mine:
                        item.update(score=mine["score"], rank=mine["rank"], wrong=mine["wrong"])
                rounds.append(item)
            return jsonify(student={"id": sid, "name": stu["name"], "klass": stu["klass"]}, rounds=rounds,
                           **structure.cumulative(graded_rounds(con, exams), sid))
        finally:
            con.close()

    @app.get("/api/export.xlsx")
    def export_xlsx():
        con = db.connect()
        try:
            trend_list, reports = [], []
            for klass in [r[0] for r in con.execute("SELECT DISTINCT klass FROM exams ORDER BY klass")] or [""]:
                exams, by_exam, trend = klass_trends(con, klass)
                trend_list.append((klass, trend))
                for e in exams:
                    if not e["key_ready"]:
                        continue
                    absent = {x["student_id"] for x in con.execute("SELECT student_id FROM absences WHERE exam_id=?", (e["id"],))}
                    finals = {s["student_id"]: s["final"] for s in by_exam[e["id"]]}
                    res = grading.exam_results(e["answers"], e["points"], by_exam[e["id"]], roster(con, e), absent, e["structure"])
                    reports.append((e, res, finals))
            data = export.build(trend_list, reports)
            return send_file(io.BytesIO(data), as_attachment=True, download_name="모의고사_성적.xlsx",
                             mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        finally:
            con.close()

    # ---------- 설정 (이 PC에서만 변경 가능) ----------
    @app.get("/api/settings")
    def get_settings():
        out = {"card": cfg["card"], "cards": list_cards(), "ai": ai_enabled(), "gemini_model": cfg["gemini_model"],
               "ai_send_name": bool(cfg.get("ai_send_name")), "local": is_local()}
        if is_local():
            out["pin"] = cfg["pin"]
        return jsonify(out)

    @app.put("/api/settings")
    def put_settings():
        if not is_local():
            return err("설정은 프로그램을 켠 PC에서만 바꿀 수 있습니다.", 403)
        body = request.get_json(silent=True) or {}
        if "gemini_api_key" in body:
            cfg["gemini_api_key"] = str(body["gemini_api_key"]).strip()
        if "gemini_model" in body:
            cfg["gemini_model"] = str(body["gemini_model"]).strip() or "auto"
        if "ai_send_name" in body:
            cfg["ai_send_name"] = bool(body["ai_send_name"])
        if "pin" in body:
            pin = str(body["pin"]).strip()
            if not (pin.isdigit() and 4 <= len(pin) <= 12):
                return err("접속 번호는 숫자 4~12자리로 정하세요.")
            cfg["pin"] = pin
        if "card" in body and body["card"] != cfg["card"]:
            if body["card"] not in [c["id"] for c in list_cards()]:
                return err("없는 양식입니다.")
            cfg["card"] = body["card"]
            with st["lock"]:
                st["reader"] = None
        cfgmod.save(cfg)
        return jsonify(ok=True)

    @app.post("/api/gemini/test")
    def gemini_test():
        if not is_local():
            return err("이 PC에서만 할 수 있습니다.", 403)
        if not ai_enabled():
            return err("키가 설정되지 않았습니다.")
        try:
            models = gemini.list_models(cfg["gemini_api_key"])
            model = gemini.pick_model(cfg["gemini_api_key"], cfg["gemini_model"])
        except gemini.GeminiError as e:
            return err(str(e), 502)
        return jsonify(ok=True, model=model, models=models)

    app.omr_cfg = cfg
    return app
