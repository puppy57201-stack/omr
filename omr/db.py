"""저장소(SQLite). 데이터는 data/omr.db 한 파일과 data/images/ 폴더에 들어간다."""
import datetime
import json
import os
import sqlite3

from .cards import ROOT

DATA = os.environ.get("OMR_DATA_DIR") or os.path.join(ROOT, "data")
IMG = os.path.join(DATA, "images")
DB = os.path.join(DATA, "omr.db")

# AUTOINCREMENT: 지운 회차·카드의 번호를 다시 쓰지 않는다. 다시 쓰면 브라우저가 기억한 옛 사진이 새 카드에 나온다.
SCHEMA = """
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS exams(
  id INTEGER PRIMARY KEY AUTOINCREMENT, round_no INTEGER NOT NULL, title TEXT, exam_date TEXT,
  answers TEXT NOT NULL, points TEXT NOT NULL, created_at TEXT, structure TEXT,
  klass TEXT NOT NULL DEFAULT '', UNIQUE(klass, round_no));
CREATE TABLE IF NOT EXISTS sheets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  student_id INTEGER REFERENCES students(id), status TEXT NOT NULL DEFAULT 'pending',
  auto_answers TEXT, ai_answers TEXT, final_answers TEXT, flags TEXT, info TEXT,
  created_at TEXT, confirmed_at TEXT);
CREATE TABLE IF NOT EXISTS absences(
  exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id), PRIMARY KEY(exam_id, student_id));
"""


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def connect():
    os.makedirs(IMG, exist_ok=True)
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init():
    con = connect()
    with con:
        con.executescript(SCHEMA)
        if "structure" not in [r["name"] for r in con.execute("PRAGMA table_info(exams)")]:
            con.execute("ALTER TABLE exams ADD COLUMN structure TEXT")  # 지문·유형 구성
        if "klass" not in [r["name"] for r in con.execute("PRAGMA table_info(students)")]:
            con.execute("ALTER TABLE students ADD COLUMN klass TEXT NOT NULL DEFAULT ''")  # 반 이름
    if "klass" not in [r["name"] for r in con.execute("PRAGMA table_info(exams)")]:
        _exams_by_klass(con)
    con.close()


def _exams_by_klass(con):
    """예전 파일: 회차 번호가 전체에서 하나뿐이던 표를 반마다 따로 두는 표로 바꾼다. 카드와 결시 기록은 그대로 남는다."""
    con.execute("PRAGMA foreign_keys=OFF")  # 켜 둔 채 표를 지우면 딸린 카드까지 지워진다
    new = SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS exams("):SCHEMA.index("CREATE TABLE IF NOT EXISTS sheets(")]
    cols = "id,round_no,title,exam_date,answers,points,created_at,structure"
    with con:
        con.execute("BEGIN")
        con.execute(new.replace("IF NOT EXISTS exams(", "exams_new(").strip().rstrip(";"))
        con.execute(f"INSERT INTO exams_new({cols}) SELECT {cols} FROM exams")
        con.execute("DROP TABLE exams")
        con.execute("ALTER TABLE exams_new RENAME TO exams")
    con.execute("PRAGMA foreign_keys=ON")


def loads(text, default=None):
    if text is None or text == "":
        return default
    return json.loads(text)


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def image_path(sheet_id, kind):
    """kind: orig(원본) / warp(펴진 카드) / name(이름 칸)"""
    return os.path.join(IMG, f"{int(sheet_id):05d}_{kind}.jpg")


def remove_images(sheet_id):
    for kind in ("orig", "warp", "name"):
        p = image_path(sheet_id, kind)
        if os.path.isfile(p):
            os.remove(p)
