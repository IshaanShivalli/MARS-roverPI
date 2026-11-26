
import os
import json
import sqlite3
import urllib.request
import urllib.error

from datetime import datetime

from flask import Flask, request, jsonify

from history_db import initialize_database

from cam import register_camera
from rover import register_rover


# =========================================================
# SPACE POD CONFIGURATION
# =========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(
    BASE_DIR,
    "spacepod_history.db"
)

ORION_URL = "http://127.0.0.1:8080/v1/chat/completions"

AI_MODEL = "Qwen 2.5 1.5B"

AI_PROVIDER = "ORION"


# =========================================================
# FLASK APP
# =========================================================

app = Flask(__name__)


# =========================================================
# INITIALIZE DATABASE
# =========================================================

initialize_database()

print("[SPACE POD] Database initialized.")
print(f"[SPACE POD] Database location: {DB_PATH}")


# =========================================================
# REGISTER CAMERA MODULE
# =========================================================

register_camera(app)


# =========================================================
# REGISTER ROVER MODULE
# =========================================================

register_rover(app)


# =========================================================
# DATABASE CONNECTION
# =========================================================

def get_db_connection():

    connection = sqlite3.connect(DB_PATH)

    connection.row_factory = sqlite3.Row

    return connection


# =========================================================
# AI ANALYSIS FUNCTION
# =========================================================

def ask_orion(water, oxygen, temperature):

    prompt = f"""
You are ORION, the AI assistant for SPACE POD.

SPACE POD is an educational spacecraft resource simulator.

Analyze the simulated spacecraft readings.

Water level: {water}%
Oxygen level: {oxygen}%
Temperature: {temperature} degrees Celsius

Provide:

1. Overall simulated status: NORMAL, WARNING, or CRITICAL.
2. Water status.
3. Oxygen status.
4. Temperature status.
5. A short explanation.
6. Recommended simulator actions.

Keep your response clear and concise.

These are educational simulation readings, not real spacecraft telemetry.
"""

    payload = {

        "model": AI_MODEL,

        "messages": [

            {
                "role": "system",
                "content": (
                    "You are ORION, an educational spacecraft "
                    "simulation AI assistant."
                )
            },

            {
                "role": "user",
                "content": prompt
            }

        ],

        "temperature": 0.4,

        "max_tokens": 400

    }

    encoded_payload = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        ORION_URL,
        data=encoded_payload,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            req,
            timeout=120
        ) as response:

            response_data = json.loads(
                response.read().decode("utf-8")
            )

        ai_response = response_data[
            "choices"
        ][0][
            "message"
        ][
            "content"
        ]

        return ai_response

    except urllib.error.HTTPError as error:

        error_details = error.read().decode(
            "utf-8",
            errors="replace"
        )

        raise Exception(
            f"ORION HTTP Error {error.code}: "
            f"{error_details}"
        )

    except urllib.error.URLError as error:

        raise Exception(
            f"ORION connection failed: {error.reason}"
        )

    except Exception as error:

        raise Exception(
            f"AI analysis failed: {str(error)}"
        )


# =========================================================
# VALIDATE SIMULATION VALUES
# =========================================================

def validate_readings(data):

    try:

        water = float(data["water"])

        oxygen = float(data["oxygen"])

        temperature = float(data["temperature"])

    except (KeyError, TypeError, ValueError):

        return None, None, None

    if not 0 <= water <= 100:

        return None, None, None

    if not 0 <= oxygen <= 100:

        return None, None, None

    if not -100 <= temperature <= 100:

        return None, None, None

    return water, oxygen, temperature


# =========================================================
# AI ANALYSIS ROUTE
# =========================================================

@app.route("/analyse", methods=["POST"])
def analyse():

    data = request.get_json(silent=True)

    if data is None:

        return jsonify({
            "success": False,
            "error": "Request must contain JSON data."
        }), 400

    water, oxygen, temperature = validate_readings(data)

    if water is None:

        return jsonify({
            "success": False,
            "error": (
                "Invalid readings. Water and oxygen must "
                "be 0-100. Temperature must be numeric."
            )
        }), 400

    print("[SPACE POD] AI analysis request received.")

    print(
        f"[SPACE POD] Water={water}% "
        f"Oxygen={oxygen}% "
        f"Temperature={temperature}C"
    )

    try:

        ai_report = ask_orion(
            water,
            oxygen,
            temperature
        )

        return jsonify({

            "success": True,

            "ai_provider": AI_PROVIDER,

            "ai_model": AI_MODEL,

            "water": water,

            "oxygen": oxygen,

            "temperature": temperature,

            "report": ai_report

        })

    except Exception as error:

        print(f"[SPACE POD] AI ERROR: {error}")

        return jsonify({

            "success": False,

            "ai_provider": AI_PROVIDER,

            "ai_model": AI_MODEL,

            "error": str(error)

        }), 502


# =========================================================
# ROOT ROUTE
# GET  /       -> server information
# POST /       -> compatibility alias for /analyse
# =========================================================

@app.route("/", methods=["GET", "POST"])
def home():

    # -----------------------------------------------------
    # POST ROOT COMPATIBILITY
    # Prevents the 405 if App Inventor posts to /
    # -----------------------------------------------------

    if request.method == "POST":

        return analyse()

    # -----------------------------------------------------
    # GET ROOT
    # -----------------------------------------------------

    return jsonify({

        "project": "SPACE POD",

        "server": "online",

        "ai": AI_PROVIDER,

        "model": AI_MODEL,

        "endpoints": {

            "analyse": "/analyse",

            "snapshot": "/snapshot",

            "history": "/history",

            "camera_status": "/camera/status",

            "camera_stream": "/camera/stream",

            "camera_view": "/camera/view",

            "camera_led": "/camera/led",

            "rover_connect": "/rover/connect",

            "rover_status": "/rover/status",

            "rover_command": "/rover/cmd/<command>"

        }

    })


# =========================================================
# RECORD DAILY SNAPSHOT
# =========================================================

@app.route("/snapshot", methods=["POST"])
def snapshot():

    data = request.get_json(silent=True)

    if data is None:

        return jsonify({
            "success": False,
            "error": "JSON data required."
        }), 400

    try:

        day = int(data["day"])

        water = float(data["water"])

        oxygen = float(data["oxygen"])

        temperature = float(data["temperature"])

        water_loss = float(
            data.get("water_loss", 0)
        )

        oxygen_loss = float(
            data.get("oxygen_loss", 0)
        )

        daily_loss = float(
            data.get(
                "daily_loss",
                water_loss + oxygen_loss
            )
        )

    except (KeyError, TypeError, ValueError):

        return jsonify({
            "success": False,
            "error": "Invalid or missing snapshot values."
        }), 400

    if day < 0:

        return jsonify({
            "success": False,
            "error": "Day cannot be negative."
        }), 400

    if not 0 <= water <= 100:

        return jsonify({
            "success": False,
            "error": "Water must be between 0 and 100."
        }), 400

    if not 0 <= oxygen <= 100:

        return jsonify({
            "success": False,
            "error": "Oxygen must be between 0 and 100."
        }), 400

    recorded_at = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    connection = get_db_connection()

    try:

        connection.execute(
            """
            INSERT INTO resource_history
            (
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
            """,

            (
                day,
                water,
                oxygen,
                temperature,
                water_loss,
                oxygen_loss,
                daily_loss,
                recorded_at
            )

        )

        connection.commit()

        return jsonify({

            "success": True,

            "message": "Snapshot recorded successfully.",

            "day": day,

            "recorded_at": recorded_at

        })

    except sqlite3.Error as error:

        return jsonify({

            "success": False,

            "error": str(error)

        }), 500

    finally:

        connection.close()


# =========================================================
# GET RESOURCE HISTORY
# =========================================================

@app.route("/history", methods=["GET"])
def history():

    connection = get_db_connection()

    try:

        cursor = connection.execute(
            """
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
            """
        )

        rows = cursor.fetchall()

        history_data = [

            dict(row)

            for row in rows

        ]

        return jsonify({

            "success": True,

            "count": len(history_data),

            "history": history_data

        })

    except sqlite3.Error as error:

        return jsonify({

            "success": False,

            "error": str(error)

        }), 500

    finally:

        connection.close()


# =========================================================
# SERVER HEALTH
# =========================================================

@app.route("/health", methods=["GET"])
def health():

    return jsonify({

        "status": "online",

        "project": "SPACE POD",

        "ai": AI_PROVIDER,

        "model": AI_MODEL,

        "port": 5000

    })


# =========================================================
# RUN SERVER
# =========================================================

if __name__ == "__main__":

    print("[SPACE POD] Starting unified server.")

    print("[SPACE POD] AI endpoint: /analyse")

    print("[SPACE POD] Rover endpoints registered.")

    print("[SPACE POD] Camera endpoints registered.")

    app.run(

        host="0.0.0.0",

        port=5000,

        threaded=True,

        debug=False

    )
