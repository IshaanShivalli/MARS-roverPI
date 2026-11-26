
import serial
import time
import threading

from flask import Blueprint, jsonify


# =========================================================
# ROVER CONFIGURATION
# =========================================================

ARDUINO_PORT = "/dev/ttyACM0"
ARDUINO_BAUD = 115200

rover_bp = Blueprint("rover", __name__)

arduino = None
rover_connected = False
current_command = "S"

serial_lock = threading.Lock()


# =========================================================
# CONNECT TO ARDUINO
# =========================================================

def connect_rover():

    global arduino
    global rover_connected
    global current_command

    try:

        if arduino and arduino.is_open:
            return True

        arduino = serial.Serial(
            ARDUINO_PORT,
            ARDUINO_BAUD,
            timeout=1
        )

        # UNO resets when serial connection opens
        time.sleep(2)

        arduino.reset_input_buffer()

        arduino.write(b"S\n")
        arduino.flush()

        current_command = "S"
        rover_connected = True

        return True

    except serial.SerialException:

        arduino = None
        rover_connected = False

        return False


# =========================================================
# SEND COMMAND
# =========================================================

def send_rover_command(command):

    global current_command

    allowed_commands = ["F", "B", "L", "R", "S"]

    if command not in allowed_commands:
        return False

    with serial_lock:

        if not rover_connected or arduino is None:
            return False

        if not arduino.is_open:
            return False

        try:

            arduino.write(
                (command + "\n").encode()
            )

            arduino.flush()

            current_command = command

            return True

        except serial.SerialException:

            return False


# =========================================================
# DISCONNECT
# =========================================================

def disconnect_rover():

    global arduino
    global rover_connected
    global current_command

    with serial_lock:

        try:

            if arduino and arduino.is_open:

                arduino.write(b"S\n")
                arduino.flush()
                arduino.close()

        except serial.SerialException:
            pass

        arduino = None
        rover_connected = False
        current_command = "S"


# =========================================================
# CONNECT ENDPOINT
# =========================================================

@rover_bp.route("/rover/connect")
def rover_connect_endpoint():

    if connect_rover():

        return jsonify({
            "success": True,
            "status": "ROVER_CONNECTED"
        })

    return jsonify({
        "success": False,
        "status": "ROVER_DISCONNECTED"
    }), 503


# =========================================================
# COMMAND ENDPOINT
# =========================================================

@rover_bp.route("/rover/cmd/<command>")
def rover_command_endpoint(command):

    command = command.upper()

    if command not in ["F", "B", "L", "R", "S"]:

        return jsonify({
            "success": False,
            "error": "Invalid command"
        }), 400

    if send_rover_command(command):

        return jsonify({
            "success": True,
            "command": command
        })

    return jsonify({
        "success": False,
        "error": "Rover not connected"
    }), 503


# =========================================================
# ROVER STATUS
# =========================================================

@rover_bp.route("/rover/status")
def rover_status_endpoint():

    return jsonify({
        "connected": rover_connected,
        "port": ARDUINO_PORT,
        "current_command": current_command
    })


# =========================================================
# REGISTER ROVER ROUTES IN MAIN APP
# =========================================================

def register_rover(app):

    app.register_blueprint(rover_bp)
