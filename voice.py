import json
import sqlite3
import os
import urllib.request
from flask import request, jsonify


def register_voice(app):
    DB_DIR = os.path.join(os.path.dirname(__file__), "db")
    DB_PATH = os.path.join(DB_DIR, "spacepod_history.db")
    
    ORION_URL = "http://127.0.0.1:8080/v1/chat/completions"
    AI_MODEL = "Qwen 2.5 1.5B"
    AI_PROVIDER = "ORION"

    @app.route("/voice-report", methods=["POST"])
    def voice_report():
        data = request.get_json(silent=True)

        if not data or not data.get("question"):
            return jsonify({
                "success": False,
                "error": "Question required."
            }), 400

        question = str(data["question"]).strip()

        connection = sqlite3.connect(DB_PATH)
        connection.row_factory = sqlite3.Row

        try:
            latest = connection.execute("""
                SELECT * FROM resource_history
                ORDER BY day DESC, id DESC LIMIT 1
            """).fetchone()

            if latest is None:
                return jsonify({
                    "success": False,
                    "error": "No snapshots found."
                }), 404

            latest_data = dict(latest)

            history = connection.execute("""
                SELECT * FROM resource_history
                ORDER BY day DESC, id DESC LIMIT 5
            """).fetchall()

            recent_history = [dict(row) for row in history]
        finally:
            connection.close()

        recent_history.reverse()

        database_context = json.dumps({
            "latest_snapshot": latest_data,
            "recent_history": recent_history
        }, indent=2)

        prompt = f"""
You are ORION, SPACE POD's AI assistant.

User question: {question}

Database data:
{database_context}

Analyse the stored data and answer directly.
Report water, oxygen, temperature and trends when relevant.
Never invent data.
Mention insufficient historical data when applicable.
Make your response concise and suitable for speech.
This is an educational spacecraft simulator.
"""

        payload = {
            "model": AI_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": "You are ORION. Analyse SPACE POD database data accurately."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.3,
            "max_tokens": 350
        }

        req = urllib.request.Request(
            ORION_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                result = json.loads(response.read().decode("utf-8"))

            report = result["choices"][0]["message"]["content"]

            return jsonify({
                "success": True,
                "ai": AI_PROVIDER,
                "model": AI_MODEL,
                "question": question,
                "database_data": latest_data,
                "report": report
            }), 200

        except Exception as error:
            print("[SPACE POD VOICE] Error:", error)
            return jsonify({
                "success": False,
                "error": str(error)
            }), 502
