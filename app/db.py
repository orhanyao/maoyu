from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cats (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, sex TEXT NOT NULL,
 color TEXT NOT NULL, community TEXT NOT NULL, description TEXT NOT NULL,
 neutered INTEGER NOT NULL, vaccinated INTEGER NOT NULL, health TEXT NOT NULL,
 adoption_status TEXT NOT NULL, photo_url TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
 id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER NOT NULL REFERENCES cats(id),
 image_url TEXT NOT NULL, features TEXT NOT NULL, feature_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sightings (
 id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER NOT NULL REFERENCES cats(id),
 latitude REAL NOT NULL, longitude REAL NOT NULL, location TEXT NOT NULL,
 source TEXT NOT NULL, observed_at TEXT NOT NULL, notes TEXT NOT NULL, image_url TEXT
);
CREATE TABLE IF NOT EXISTS care (
 id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER NOT NULL REFERENCES cats(id),
 kind TEXT NOT NULL, notes TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER REFERENCES cats(id),
 author TEXT NOT NULL, category TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS adoptions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, cat_id INTEGER NOT NULL REFERENCES cats(id),
 applicant TEXT NOT NULL, contact TEXT NOT NULL, experience TEXT NOT NULL, home TEXT NOT NULL,
 commitment INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sightings_cat_time ON sightings(cat_id, observed_at);
CREATE INDEX IF NOT EXISTS photos_version ON photos(feature_version);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(path: Path):
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(path: Path, seed: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT 1 FROM metadata WHERE key='initialized'").fetchone():
            return
        if not seed or conn.execute('SELECT COUNT(*) FROM cats').fetchone()[0]:
            conn.execute("INSERT INTO metadata VALUES('initialized','1')")
            return
        # All identities and coordinates are fictional demonstration records.
        rows = [
            ('橘子', 'female', '橘白', '梧桐社区', '演示档案：亲人，常在花园休息。', 0, 1, 'healthy', 'available'),
            ('奶盖', 'male', '黑白', '梧桐社区', '演示档案：已完成绝育，喜欢晒太阳。', 1, 1, 'healthy', 'available'),
            ('小灰', 'unknown', '灰色', '银杏社区', '演示档案：近期需要观察食欲与精神状态。', 0, 0, 'observe', 'unavailable'),
            ('三花', 'female', '三花', '银杏社区', '演示档案：待志愿者评估后安排 TNR。', 0, 0, 'healthy', 'available'),
        ]
        for index, row in enumerate(rows):
            conn.execute("INSERT INTO cats (name,sex,color,community,description,neutered,vaccinated,health,adoption_status,photo_url,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (*row, f'/static/cat-{index + 1}.svg', now()))
        time = datetime.now(timezone.utc)
        for cat_id in range(1, 5):
            for offset in range(3):
                conn.execute("INSERT INTO sightings(cat_id,latitude,longitude,location,source,observed_at,notes) VALUES(?,?,?,?,?,?,?)",
                             (cat_id, 31.228 + cat_id * .001 + offset * .00025,
                              121.403 + cat_id * .001 + offset * .0003,
                              ['花园入口', '步道', '志愿者观察点'][offset], 'user',
                              (time - timedelta(days=2-offset, hours=cat_id)).isoformat(), '虚构演示目击点'))
        conn.execute("INSERT INTO posts(cat_id,author,category,content,created_at) VALUES(?,?,?,?,?)",
                     (1, '演示志愿者', 'daily', '今天在花园见到了橘子。请保持观察距离，记录目击位置，帮助完善猫咪档案。', now()))
        conn.execute("INSERT INTO posts(author,category,content,created_at) VALUES(?,?,?,?)",
                     ('猫遇科普', 'science', 'TNR 是抓捕、绝育、放归的管理方式。具体救助与手术安排需由专业人员评估。', now()))
        conn.execute("INSERT INTO metadata VALUES('initialized','1')")
