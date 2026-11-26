
import sqlite3
import os
from datetime import datetime


# =========================================================
# DATABASE FILE LOCATION
# =========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(
    BASE_DIR,
    "spacepod_history.db"
)


# =========================================================
# DATABASE CONNECTION
# =========================================================

def connect_database():

    connection = sqlite3.connect(DB_PATH)

    connection.row_factory = sqlite3.Row

    return connection


# =========================================================
# INITIALIZE DATABASE
# =========================================================

def initialize_database():

    connection = connect_database()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS resource_history (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            day INTEGER NOT NULL,

            water REAL NOT NULL,

            oxygen REAL NOT NULL,

            temperature REAL NOT NULL,

            water_loss REAL NOT NULL,

            oxygen_loss REAL NOT NULL,

            daily_loss REAL NOT NULL,

            recorded_at TEXT NOT NULL

        )
    """)

    connection.commit()

    connection.close()

    print("[SPACE POD] Database initialized.")

    print(f"[SPACE POD] Database location: {DB_PATH}")


# =========================================================
# SAVE RESOURCE SNAPSHOT
# =========================================================

def save_snapshot(data):

    recorded_at = datetime.now().astimezone().isoformat()

    connection = connect_database()

    try:

        cursor = connection.execute("""
            INSERT INTO resource_history (

                day,

                water,

                oxygen,

                temperature,

                water_loss,

                oxygen_loss,

                daily_loss,

                recorded_at

            )

            VALUES (?, ?, ?, ?, ?, ?, ?, ?)

        """, (

            data["day"],

            data["water"],

            data["oxygen"],

            data["temperature"],

            data["water_loss"],

            data["oxygen_loss"],

            data["daily_loss"],

            recorded_at

        ))

        connection.commit()

        record_id = cursor.lastrowid

        print(
            f"[SPACE POD] Snapshot saved. "
            f"ID: {record_id} | Day: {data['day']}"
        )

        return record_id

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# =========================================================
# GET ALL HISTORY
# =========================================================

def get_history():

    connection = connect_database()

    try:

        rows = connection.execute("""
            SELECT
                id,
                day,
                water,
                oxygen,
                temperature,
                water_loss,
                oxygen_loss,
                daily_loss,
                recorded_at

            FROM resource_history

            ORDER BY day ASC, id ASC

        """).fetchall()

        history = [
            dict(row)
            for row in rows
        ]

        return history

    finally:

        connection.close()


# =========================================================
# GET LATEST SNAPSHOT
# =========================================================

def get_latest_snapshot():

    connection = connect_database()

    try:

        row = connection.execute("""
            SELECT *

            FROM resource_history

            ORDER BY id DESC

            LIMIT 1

        """).fetchone()

        if row is None:

            return None

        return dict(row)

    finally:

        connection.close()


# =========================================================
# GET HISTORY FOR SPECIFIC SIMULATION DAY
# =========================================================

def get_day_history(day):

    connection = connect_database()

    try:

        rows = connection.execute("""
            SELECT *

            FROM resource_history

            WHERE day = ?

            ORDER BY id ASC

        """, (day,)).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:

        connection.close()


# =========================================================
# GET DATABASE STATISTICS
# =========================================================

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
