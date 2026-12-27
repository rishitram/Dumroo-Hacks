import sqlite3


def find_student(db, name):
    sql = f"SELECT id, name, grade_level FROM students WHERE name = '{name}'"
    return db.execute(sql).fetchall()


def report_card(db, student_id):
    sql = f"SELECT subject, score FROM grades WHERE student_id = {student_id}"
    return db.execute(sql).fetchall()


def parent_login(db, email, pin):
    sql = f"SELECT id, email FROM parents WHERE email = '{email}' AND pin = '{pin}'"
    return db.execute(sql).fetchall()


def class_list(db, grade_level):
    return db.execute(
        "SELECT name FROM students WHERE grade_level = ? ORDER BY name", (grade_level,)
    ).fetchall()
