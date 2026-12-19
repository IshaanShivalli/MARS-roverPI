import os
import json
import sqlite3
import urllib.request
import urllib.error
import subprocess
import shutil
import time
import sys
import socket
import threading
import logging
from contextlib import redirect_stdout
from datetime import datetime
from flask import Flask, request, jsonify
from history_db import initialize_database
from cam import register_camera
from gallery import register_gallery
from rover import register_rover
from voice import register_voice


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(os.path.dirname(__file__), "db")
DB_PATH = os.path.join(DB_DIR, "spacepod_history.db")
MODEL_PATH = os.path.join(
    BASE_DIR,
    "models",
    "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)
LLAMA_HOST = "127.0.0.1"
LLAMA_PORT = 8080
ORION_URL = f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1/chat/completions"
ORION_HEALTH_URL = f"http://{LLAMA_HOST}:{LLAMA_PORT}/health"
AI_MODEL = "Qwen 2.5 1.5B"
AI_PROVIDER = "ORION"
LLAMA_CONTEXT = 2048
llama_process = None

app = Flask(__name__)

RESET = "\033[0m"
CYAN = "\033[96m"
GREEN = "\033[92m"
RED = "\033[91m"
WHITE = "\033[97m"
DIM = "\033[2m"


def clear_screen():
    os.system("clear" if os.name == "posix" else "cls")


def banner():
    clear_screen()
    print(CYAN + r"""
  ███████╗██████╗  █████╗  ██████╗███████╗
  ██╔════╝██╔══██╗██╔══██╗██╔════╝██╔════╝
  ███████╗██████╔╝███████║██║     █████╗
  ╚════██║██╔═══╝ ██╔══██║██║     ██╔══╝
  ███████║██║     ██║  ██║╚██████╗███████╗
  ╚══════╝╚═╝     ╚═╝  ╚═╝ ╚═════╝╚══════╝
""" + RESET)
    print(CYAN + "  ORION MISSION CONTROL" + RESET)
    print(WHITE + "  ASTRONAUT LIFE MONITORING SYSTEM" + RESET)
    print(DIM + "  Raspberry Pi 5 | LOCAL AI | WI-FI CAMERA" + RESET)
    print(CYAN + "  " + "━" * 58 + RESET)
    print()


class StartupProgress:
    def __init__(self, label, steps, width=30):
        self.label = label
        self.steps = [
            {"label": step, "status": "pending"}
            for step in steps
        ]
        self.total_steps = len(self.steps)
        self.width = width
        self.completed_steps = 0
        self.frame = 0
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.animation_thread = None
        self.stream = sys.stdout
        self.active = False
        self.is_tty = self.stream.isatty()
        self.logs = []
        self.max_logs = 8
        self.current_step = None
        self.output = StartupOutput(self)

    def _dashboard_lines(self):
        percent = int(self.completed_steps / self.total_steps * 100)
        filled = int(self.completed_steps / self.total_steps * self.width)
        bar = "█" * filled + "░" * (self.width - filled)
        current = self.current_step or "Preparing startup"
        spinner = ("◐", "◓", "◑", "◒")[self.frame % 4]
        lines = [
            CYAN + "  ORION MISSION CONTROL" + RESET,
            WHITE + "  ASTRONAUT LIFE MONITORING SYSTEM" + RESET,
            DIM + "  Raspberry Pi 5 | LOCAL AI | WI-FI CAMERA" + RESET,
            CYAN + "  " + "━" * 58 + RESET,
            "",
            f"{CYAN}{self.label}{RESET}",
            f"[{GREEN}{bar}{RESET}] {percent:3d}%  {spinner} {current}",
            "",
            "STARTUP CHECKLIST"
        ]

        for step in self.steps:
            if step["status"] == "done":
                marker = GREEN + "✓" + RESET
            elif step["status"] == "running":
                marker = CYAN + "●" + RESET
            else:
                marker = DIM + "○" + RESET
            lines.append(f"  {marker}  {step['label']}")

        lines.extend(["", "LIVE STARTUP LOG"])
        lines.extend(self.logs[-self.max_logs:])
        return lines

    def _render_tui(self):
        lines = self._dashboard_lines()
        self.frame += 1
        try:
            terminal_height = os.get_terminal_size(self.stream.fileno()).lines
        except (AttributeError, OSError):
            terminal_height = len(lines)

        if len(lines) > terminal_height:
            log_header = lines.index("LIVE STARTUP LOG")
            visible_logs = max(0, terminal_height - log_header - 1)
            lines = lines[:log_header + 1] + (
                lines[-visible_logs:] if visible_logs else []
            )

        self.stream.write("\033[H")
        for row, line in enumerate(lines, start=1):
            self.stream.write(f"\033[{row};1H\033[2K{line}")
        self.stream.write("\033[J")
        self.stream.flush()

    def _render_cli(self):
        percent = int(self.completed_steps / self.total_steps * 100)
        filled = int(self.completed_steps / self.total_steps * self.width)
        bar = "█" * filled + "░" * (self.width - filled)
        self.stream.write(
            f"\r{CYAN}{self.label:<25}{RESET} "
            f"[{GREEN}{bar}{RESET}] {percent:3d}% "
        )
        self.stream.flush()

    def write_message(self, message):
        with self.lock:
            compact = " ".join(str(message).split())
            if len(compact) > 90:
                compact = compact[:87] + "..."
            self.logs.append(compact)
            self.logs = self.logs[-self.max_logs:]
            if self.active and self.is_tty:
                self._render_tui()
            elif not self.is_tty:
                self.stream.write(compact + "\n")
            self.stream.flush()

    def _animate(self):
        while not self.stop_event.wait(0.15):
            with self.lock:
                if self.active and self.is_tty:
                    self._render_tui()

    def start(self):
        with self.lock:
            self.active = True
            if self.is_tty:
                self.stream.write("\033[?25l\033[2J")
                self._render_tui()
            else:
                self.stream.write(
                    f"{self.label:<25} "
                    f"[{'░' * self.width}]   0% "
                )
                self.stream.flush()
        self.animation_thread = threading.Thread(
            target=self._animate,
            daemon=True
        )
        self.animation_thread.start()

    def run_step(self, function):
        with self.lock:
            index = self.completed_steps
            self.current_step = self.steps[index]["label"]
            self.steps[index]["status"] = "running"
            if self.active and self.is_tty:
                self._render_tui()

        try:
            function()
        except Exception:
            with self.lock:
                self.steps[index]["status"] = "failed"
                if self.active and self.is_tty:
                    self._render_tui()
            self.stop()
            raise

        with self.lock:
            self.steps[index]["status"] = "done"
            self.completed_steps += 1
            self.current_step = (
                self.steps[self.completed_steps]["label"]
                if self.completed_steps < self.total_steps
                else "Startup complete"
            )
            if self.active and self.is_tty:
                self._render_tui()
            elif not self.is_tty:
                self._render_cli()

    def stop(self):
        self.stop_event.set()
        if self.animation_thread is not None:
            self.animation_thread.join()
        with self.lock:
            if self.active:
                if self.is_tty:
                    self.stream.write("\033[2J\033[H\033[?25h")
                else:
                    self.stream.write("\n")
                self.stream.flush()
                self.active = False

    def finish(self):
        self.stop()


class StartupOutput:
    def __init__(self, progress):
        self.progress = progress
        self.buffer = ""

    def write(self, text):
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self.progress.write_message(line)
        return len(text)

    def flush(self):
        if self.buffer:
            self.progress.write_message(self.buffer)
            self.buffer = ""


class StartupLogHandler(logging.Handler):
    def __init__(self, progress):
        super().__init__(level=logging.INFO)
        self.progress = progress
        self.setFormatter(logging.Formatter(
            "[%(asctime)s] %(levelname)s in %(name)s: %(message)s"
        ))

    def emit(self, record):
        try:
            if record.exc_info:
                message = record.getMessage()
            else:
                message = self.format(record)
            self.progress.write_message(message)
        except Exception:
            self.handleError(record)


def configure_startup_logging(progress):
    logger = app.logger
    original_handlers = logger.handlers[:]
    original_level = logger.level
    original_propagate = logger.propagate
    for handler in original_handlers:
        logger.removeHandler(handler)
    startup_handler = StartupLogHandler(progress)
    logger.addHandler(startup_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return (
        logger,
        original_handlers,
        original_level,
        original_propagate,
        startup_handler
    )


def restore_startup_logging(logging_state):
    logger, handlers, level, propagate, startup_handler = logging_state
    logger.removeHandler(startup_handler)
    startup_handler.close()
    for handler in handlers:
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = propagate


def fail(message, progress=None):
    if progress is not None:
        progress.stop()
    print(RED + f"[ERROR] {message}" + RESET, flush=True)
    print(RED + "\n  SYSTEM STARTUP FAILED" + RESET)
    sys.exit(1)

def check_storage():
    if not os.path.ismount("/mnt/storage"):
        raise RuntimeError("External storage is not mounted")

    os.makedirs(
        "/mnt/storage/AstronautMonitor/CapturedImages",
        exist_ok=True
    )

def wait_for_orion(url="http://127.0.0.1:8080/health", timeout=180):
    import requests

    start = time.time()

    while time.time() - start < timeout:
        try:
            response = requests.get(url, timeout=2)
            if response.ok:
                return True
        except requests.RequestException:
            pass

        time.sleep(1)

    raise RuntimeError("ORION API did not become ready")

def find_llama_server():
    executable = shutil.which("llama-server")
    if executable:
        return executable
    possible_paths = [
        "/usr/local/bin/llama-server",
        "/usr/bin/llama-server",
        os.path.expanduser("~/llama.cpp/build/bin/llama-server"),
        os.path.expanduser("~/Desktop/llama.cpp/build/bin/llama-server")
    ]
    for path in possible_paths:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None

def start_orion():
    global llama_process
    print("\n[SPACE POD] Starting local ORION model...")
    print(f"[SPACE POD] Model path: {MODEL_PATH}")
    if not os.path.isfile(MODEL_PATH):
        raise FileNotFoundError(f"Model file not found: {MODEL_PATH}")
    llama_executable = find_llama_server()
    if llama_executable is None:
        raise FileNotFoundError(
            "llama-server executable not found. "
            "Install/build llama.cpp or ensure llama-server is available in PATH."
        )
    print(f"[SPACE POD] llama-server: {llama_executable}")
    try:
        with urllib.request.urlopen(ORION_HEALTH_URL, timeout=2) as response:
            if response.status == 200:
                print("[SPACE POD] An ORION server is already running on port 8080.")
                return
    except Exception:
        pass
    command = [
        llama_executable,
        "-m", MODEL_PATH,
        "-c", str(LLAMA_CONTEXT),
        "-np", "1",
        "--host", LLAMA_HOST,
        "--port", str(LLAMA_PORT)
    ]
    print("[SPACE POD] Launch command:")
    print(" ".join(command))
    llama_process = subprocess.Popen(command, stdout=None, stderr=None)
    print(f"[SPACE POD] llama-server PID: {llama_process.pid}")
    print("[SPACE POD] Waiting for model to load...")
    start_time = time.time()
    while time.time() - start_time < 300:
        if llama_process.poll() is not None:
            raise RuntimeError(
                f"llama-server exited unexpectedly with code {llama_process.returncode}"
            )
        try:
            with urllib.request.urlopen(ORION_HEALTH_URL, timeout=2) as response:
                if response.status == 200:
                    print("\n[SPACE POD] ORION model is ready.")
                    return
        except Exception:
            pass
        time.sleep(2)
    raise TimeoutError("ORION model did not become ready within 5 minutes.")

def stop_orion():
    global llama_process
    if llama_process is None:
        return
    if llama_process.poll() is not None:
        print("[SPACE POD] ORION has already stopped.")
        llama_process = None
        return
    print("\n[SPACE POD] Shutting down ORION...")
    try:
        llama_process.terminate()
        llama_process.wait(timeout=15)
        print("[SPACE POD] ORION stopped gracefully.")
    except subprocess.TimeoutExpired:
        print("[SPACE POD] ORION did not stop in time. Forcing shutdown...")
        llama_process.kill()
        llama_process.wait()
        print("[SPACE POD] ORION force-stopped.")
    llama_process = None

def get_db_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection

def ask_orion(water, oxygen, temperature, power):
    prompt = f"""
You are ORION, the AI assistant for SPACE POD.

SPACE POD is an educational spacecraft resource simulator.

Analyze the simulated spacecraft readings.

Water level: {water}%
Oxygen level: {oxygen}%
Temperature: {temperature} degrees Celsius
Power source battery remaining: {power}%

Provide:
1. Overall simulated status: NORMAL, WARNING, or CRITICAL.
2. Water status.
3. Oxygen status.
4. Temperature status.
5. Power source battery status.
6. A short explanation.
7. Recommended simulator actions.

Evaluate all four resources.
Consider battery charge an important spacecraft resource.
Explain when battery levels are low.

Keep your response clear and concise.

These are educational simulation readings, not real spacecraft telemetry.
"""
    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are ORION, an educational "
                    "spacecraft simulation AI assistant."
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
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            response_data = json.loads(response.read().decode("utf-8"))
        return response_data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as error:
        error_details = error.read().decode("utf-8", errors="replace")
        raise Exception(f"ORION HTTP Error {error.code}: {error_details}")
    except urllib.error.URLError as error:
        raise Exception(f"ORION connection failed: {error.reason}")
    except Exception as error:
        raise Exception(f"AI analysis failed: {str(error)}")

def validate_readings(data):
    try:
        water = float(data["water"])
        oxygen = float(data["oxygen"])
        temperature = float(data["temperature"])
        power = float(data["power"])
    except (KeyError, TypeError, ValueError):
        return None, None, None, None
    if not 0 <= water <= 100:
        return None, None, None, None
    if not 0 <= oxygen <= 100:
        return None, None, None, None
    if not -100 <= temperature <= 100:
        return None, None, None, None
    if not 0 <= power <= 100:
        return None, None, None, None
    return water, oxygen, temperature, power

@app.route("/analyse", methods=["POST"])
def analyse():
    data = request.get_json(silent=True)
    if data is None:
        return jsonify({
            "success": False,
            "error": "Request must contain JSON data."
        }), 400
    water, oxygen, temperature, power = validate_readings(data)
    if water is None:
        return jsonify({
            "success": False,
            "error": (
                "Invalid readings. Water, oxygen and power "
                "must be between 0 and 100. "
                "Temperature must be between -100 and 100."
            )
        }), 400
    print("[SPACE POD] AI analysis request received.")
    print(
        f"[SPACE POD] Water={water}% "
        f"Oxygen={oxygen}% "
        f"Temperature={temperature}C "
        f"Power={power}%"
    )
    try:
        ai_report = ask_orion(water, oxygen, temperature, power)
        return jsonify({
            "success": True,
            "ai_provider": AI_PROVIDER,
            "ai_model": AI_MODEL,
            "water": water,
            "oxygen": oxygen,
            "temperature": temperature,
            "power": power,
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

@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "POST":
        return analyse()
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
            "rover_command": "/rover/cmd/<command>",
            "rover_command_legacy": "/cmd/<command>"
        }
    })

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
        power = float(data["power"])
        water_loss = float(data.get("water_loss", 0))
        oxygen_loss = float(data.get("oxygen_loss", 0))
        daily_loss = float(
            data.get("daily_loss", water_loss + oxygen_loss)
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
    if not -100 <= temperature <= 100:
        return jsonify({
            "success": False,
            "error": "Temperature must be between -100 and 100."
        }), 400
    if not 0 <= power <= 100:
        return jsonify({
            "success": False,
            "error": "Power must be between 0 and 100."
        }), 400
    recorded_at = datetime.now().astimezone().isoformat()
    connection = get_db_connection()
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
            f"Day={day} Power={power}%"
        )
        return jsonify({
            "success": True,
            "message": "Snapshot recorded successfully.",
            "id": record_id,
            "day": day,
            "water": water,
            "oxygen": oxygen,
            "temperature": temperature,
            "power": power,
            "recorded_at": recorded_at
        }), 201
    except sqlite3.Error as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500
    finally:
        connection.close()

@app.route("/history", methods=["GET"])
def history():
    connection = get_db_connection()
    try:
        cursor = connection.execute("""
            SELECT
                id, day, water, oxygen, temperature, power,
                water_loss, oxygen_loss, daily_loss, recorded_at
            FROM resource_history
            ORDER BY day ASC, id ASC
        """)
        rows = cursor.fetchall()
        history_data = [dict(row) for row in rows]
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

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "project": "SPACE POD",
        "ai": AI_PROVIDER,
        "model": AI_MODEL,
        "port": 5000
    })

if __name__ == "__main__":
    startup = StartupProgress(
        "SYSTEM INITIALIZATION",
        [
            "Initialize database",
            "Register camera routes and Wi-Fi stream",
            "Register image gallery routes",
            "Register rover routes",
            "Register voice route",
            "Check storage mount",
            "Launch ORION model",
            "Wait for ORION readiness"
        ]
    )
    model_process = [None]
    logging_state = configure_startup_logging(startup)
    startup.start()
    try:
        with redirect_stdout(startup.output):
            startup.run_step(initialize_database)
            startup.run_step(lambda: register_camera(app))
            startup.run_step(lambda: register_gallery(app))
            startup.run_step(lambda: register_rover(app))
            startup.run_step(lambda: register_voice(app))
            startup.run_step(check_storage)

            def launch_model():
                model_path = os.path.join(
                    os.path.dirname(os.path.abspath(__file__)),
                    "models",
                    "qwen2.5-1.5b-instruct-q4_k_m.gguf"
                )
                llama_path = "/home/homepi/llama.cpp/build/bin/llama-server"

                if not os.path.isfile(model_path):
                    raise RuntimeError("ORION model file not found")
                if not os.path.isfile(llama_path):
                    raise RuntimeError("llama-server executable not found")

                model_process[0] = subprocess.Popen(
                    [
                        llama_path,
                        "-m", model_path,
                        "--host", "127.0.0.1",
                        "--port", "8080"
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )

            startup.run_step(launch_model)
            startup.run_step(wait_for_orion)
            startup.finish()

    except Exception as error:
        if model_process[0] and model_process[0].poll() is None:
            model_process[0].terminate()
        restore_startup_logging(logging_state)
        fail(str(error), startup)

    restore_startup_logging(logging_state)
    print()
    print(GREEN + "  ╔══════════════════════════════════════════════════════╗")
    print("  ║              ALL SYSTEMS ONLINE                     ║")
    print("  ╚══════════════════════════════════════════════════════╝" + RESET)

    try:
        app.run(
            host="0.0.0.0",
            port=5000,
            debug=False,
            use_reloader=False
        )
    finally:
        if model_process[0] and model_process[0].poll() is None:
            model_process[0].terminate()
            model_process[0].wait(timeout=10)