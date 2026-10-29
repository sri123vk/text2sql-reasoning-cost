#!/usr/bin/env python3
"""Build a tiny BIRD-format dataset (dev.json + dev_databases/<db>/<db>.sqlite)
for smoke tests. Not a benchmark: two small databases, 12 questions."""
import json
import os
import random
import sqlite3
import sys

out = sys.argv[1] if len(sys.argv) > 1 else "toy_bird"
rng = random.Random(7)
os.makedirs(out, exist_ok=True)


def make_db(db_id, ddl, fill):
    d = os.path.join(out, "dev_databases", db_id)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{db_id}.sqlite")
    if os.path.exists(p):
        os.remove(p)
    con = sqlite3.connect(p)
    con.executescript(ddl)
    fill(con)
    con.commit()
    con.close()


def fill_school(con):
    majors = ["Physics", "History", "Computer Science", "Biology"]
    for i in range(1, 121):
        con.execute("INSERT INTO student VALUES (?,?,?,?,?)",
                    (i, f"Student {i}", rng.choice("MF"), rng.choice(majors), rng.randint(2019, 2024)))
    courses = [(1, "Databases", "CS", 4), (2, "Operating Systems", "CS", 4), (3, "Genetics", "BIO", 3),
               (4, "World History", "HIST", 3), (5, "Quantum Mechanics", "PHYS", 4)]
    con.executemany("INSERT INTO course VALUES (?,?,?,?)", courses)
    for s in range(1, 121):
        for c in rng.sample(range(1, 6), 2):
            con.execute("INSERT INTO enrollment VALUES (?,?,?,?)",
                        (s, c, rng.choice(["A", "B", "C", "D"]), rng.choice(["Fall 2023", "Spring 2024"])))


def fill_shop(con):
    for i in range(1, 61):
        con.execute("INSERT INTO customers VALUES (?,?,?,?)",
                    (i, f"Cust {i}", rng.choice(["WI", "IL", "MN", "CA"]), rng.choice(["gold", "silver", "basic"])))
    for o in range(1, 301):
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                    (o, rng.randint(1, 60), f"2024-{rng.randint(1,12):02d}-{rng.randint(1,28):02d}",
                     round(rng.uniform(5, 500), 2), rng.choice(["shipped", "pending", "cancelled"])))


make_db("school", """
CREATE TABLE student (student_id INTEGER PRIMARY KEY, name TEXT, gender TEXT, major TEXT, enroll_year INTEGER);
CREATE TABLE course (course_id INTEGER PRIMARY KEY, title TEXT, dept TEXT, credits INTEGER);
CREATE TABLE enrollment (student_id INTEGER, course_id INTEGER, grade TEXT, term TEXT);
""", fill_school)
make_db("shop", """
CREATE TABLE customers (cust_id INTEGER PRIMARY KEY, name TEXT, state TEXT, tier TEXT);
CREATE TABLE orders (order_id INTEGER PRIMARY KEY, cust_id INTEGER, order_date DATE, amount REAL, status TEXT);
""", fill_shop)

qs = [
    ("school", "How many female students major in Physics?", "female refers to gender = 'F'",
     "SELECT COUNT(*) FROM student WHERE gender = 'F' AND major = 'Physics'", "simple"),
    ("school", "List the titles of courses in the CS department.", "",
     "SELECT title FROM course WHERE dept = 'CS'", "simple"),
    ("school", "How many students got an A in Databases?", "",
     "SELECT COUNT(*) FROM enrollment e JOIN course c ON e.course_id = c.course_id WHERE c.title = 'Databases' AND e.grade = 'A'", "moderate"),
    ("school", "What is the average enroll year of male students?", "male refers to gender = 'M'",
     "SELECT AVG(enroll_year) FROM student WHERE gender = 'M'", "simple"),
    ("school", "Which majors have students enrolled in Genetics?", "",
     "SELECT DISTINCT s.major FROM student s JOIN enrollment e ON s.student_id = e.student_id JOIN course c ON e.course_id = c.course_id WHERE c.title = 'Genetics'", "moderate"),
    ("school", "How many enrollments were in Fall 2023?", "",
     "SELECT COUNT(*) FROM enrollment WHERE term = 'Fall 2023'", "simple"),
    ("shop", "How many customers are in Wisconsin?", "Wisconsin refers to state = 'WI'",
     "SELECT COUNT(*) FROM customers WHERE state = 'WI'", "simple"),
    ("shop", "What is the total amount of shipped orders?", "",
     "SELECT SUM(amount) FROM orders WHERE status = 'shipped'", "simple"),
    ("shop", "How many orders did gold tier customers place?", "",
     "SELECT COUNT(*) FROM orders o JOIN customers c ON o.cust_id = c.cust_id WHERE c.tier = 'gold'", "moderate"),
    ("shop", "List the names of customers with a cancelled order in March 2024.", "March 2024 refers to order_date LIKE '2024-03%'",
     "SELECT DISTINCT c.name FROM customers c JOIN orders o ON c.cust_id = o.cust_id WHERE o.status = 'cancelled' AND o.order_date LIKE '2024-03%'", "challenging"),
    ("shop", "What is the average order amount for customers in Illinois?", "",
     "SELECT AVG(o.amount) FROM orders o JOIN customers c ON o.cust_id = c.cust_id WHERE c.state = 'IL'", "moderate"),
    ("shop", "How many pending orders are there?", "",
     "SELECT COUNT(*) FROM orders WHERE status = 'pending'", "simple"),
]
dev = [{"question_id": i, "db_id": d, "question": q, "evidence": e, "SQL": s, "difficulty": diff}
       for i, (d, q, e, s, diff) in enumerate(qs)]
with open(os.path.join(out, "dev.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(dev, f, indent=1)
print(f"toy BIRD written to {out}: {len(dev)} questions")
