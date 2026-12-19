import sqlite3
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "spacepod_history.db")


def connect_database():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    connection = connect_database()
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS resource_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day INTEGER NOT NULL,
                water REAL NOT NULL,
                oxygen REAL NOT NULL,
                temperature REAL NOT NULL,
                power REAL,
                water_loss REAL NOT NULL,
                oxygen_loss REAL NOT NULL,
                daily_loss REAL NOT NULL,
                recorded_at TEXT NOT NULL
            )
        """)
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(resource_history)"
            ).fetchall()
        }
        if "power" not in columns:
            connection.execute(
                "ALTER TABLE resource_history ADD COLUMN power REAL"
            )
            print("[SPACE POD] Power column added.")
        connection.commit()
        print("[SPACE POD] Database initialized.")
        print(f"[SPACE POD] Database location: {DB_PATH}")
    finally:
        connection.close()


def _calc_drop_pct(previous_val, current_val):
    if previous_val is None or previous_val <= 0:
        return 0.0
    drop = ((previous_val - current_val) / previous_val) * 100.0
    return round(max(0.0, drop), 2)


def _resolve_loss(data, key, previous_val, current_val):
    raw = data.get(key)
    if raw is not None and float(raw) != 0.0:
        return round(float(raw), 2)
    return _calc_drop_pct(previous_val, current_val)


def save_snapshot(data):
    recorded_at = datetime.now().astimezone().isoformat()
    previous = get_latest_snapshot()

    day = int(data["day"])
    water = float(data["water"])
    oxygen = float(data["oxygen"])
    temperature = float(data["temperature"])
    power = float(data["power"]) if data.get("power") is not None else None

    prev_water = float(previous["water"]) if previous and previous["water"] is not None else None
    prev_oxygen = float(previous["oxygen"]) if previous and previous["oxygen"] is not None else None

    water_loss = _resolve_loss(data, "water_loss", prev_water, water)
    oxygen_loss = _resolve_loss(data, "oxygen_loss", prev_oxygen, oxygen)

    raw_daily = data.get("daily_loss")
    if raw_daily is not None and float(raw_daily) != 0.0:
        daily_loss = round(float(raw_daily), 2)
    else:
        daily_loss = round((water_loss + oxygen_loss) / 2.0, 2)

    connection = connect_database()
    try:
        cursor = connection.execute("""
            INSERT INTO resource_history (
                day, water, oxygen, temperature, power,
                water_loss, oxygen_loss, daily_loss, recorded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            day,
            water,
            oxygen,
            temperature,
            power,
            water_loss,
            oxygen_loss,
            daily_loss,
            recorded_at
        ))
        connection.commit()
        record_id = cursor.lastrowid
        print(
            f"[SPACE POD] Snapshot saved. "
            f"ID: {record_id} | Day: {day} | "
            f"W-Loss: {water_loss}% | O2-Loss: {oxygen_loss}% | Daily-Loss: {daily_loss}%"
        )
        return record_id
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_history():
    connection = connect_database()
    try:
        rows = connection.execute("""
            SELECT
                id, day, water, oxygen, temperature, power,
                water_loss, oxygen_loss, daily_loss, recorded_at
            FROM resource_history
            ORDER BY id DESC
        """).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_latest_snapshot():
    connection = connect_database()
    try:
        row = connection.execute("""
            SELECT *
            FROM resource_history
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def get_day_history(day):
    connection = connect_database()
    try:
        rows = connection.execute("""
            SELECT *
            FROM resource_history
            WHERE day = ?
            ORDER BY id ASC
        """, (day,)).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_database_stats():
    connection = connect_database()
    try:
        result = connection.execute("""
            SELECT
                COUNT(*) AS total_records,
                MIN(day) AS first_day,
                MAX(day) AS latest_day,
                MAX(recorded_at) AS last_recorded
            FROM resource_history
        """).fetchone()
        return dict(result)
    finally:
        connection.close()