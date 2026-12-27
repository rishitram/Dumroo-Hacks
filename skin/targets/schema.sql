CREATE TABLE students (id INTEGER PRIMARY KEY, name TEXT, grade_level INTEGER);
CREATE TABLE grades (student_id INTEGER, subject TEXT, score INTEGER);
CREATE TABLE parents (id INTEGER PRIMARY KEY, email TEXT, pin TEXT);

INSERT INTO students VALUES (1, 'Ana', 9), (2, 'Bo', 10), (3, 'Chidi', 9), (4, 'Dara O''Neil', 11);
INSERT INTO grades VALUES (1, 'Biology', 91), (1, 'History', 84), (2, 'Biology', 77),
                          (3, 'Algebra', 95), (4, 'Algebra', 68);
INSERT INTO parents VALUES (1, 'ana.parent@example.test', '4410'), (2, 'bo.parent@example.test', '9273');
