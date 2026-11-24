
import sqlite3
from config import Config

db = sqlite3.connect(Config.DATABASE)
db.row_factory = sqlite3.Row

rows = db.execute("""
    SELECT
        examinations.id,
        examinations.examination_name,
        examinations.status AS exam_status,
        courses.course_name,
        courses.status AS course_status
    FROM examinations
    JOIN courses
        ON examinations.course_id = courses.id
""").fetchall()

for row in rows:
    print(dict(row))

db.close()
