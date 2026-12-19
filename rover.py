import os
import threading

import serial
from flask import Blueprint, jsonify


rover_bp = Blueprint("rover", __name__)

ROVER_PORT = os.environ.get("ROVER_PORT", "/dev/ttyACM0")
ROVER_BAUD_RATE = int(os.environ.get("ROVER_BAUD_RATE", "115200"))
VALID_COMMANDS = {"F", "B", "L", "R", "S"}

rover_lock = threading.RLock()
rover_serial = None
rover_connected = False
current_command = "S"


def connect_rover():
    global rover_serial, rover_connected

    with rover_lock:
        if rover_connected and rover_serial is not None:
            return True, "Rover already connected."

        if rover_serial is not None:
            try:
                rover_serial.close()
            except serial.SerialException:
                pass
            rover_serial = None

        try:
            rover_serial = serial.Serial(
                ROVER_PORT,
                ROVER_BAUD_RATE,
                timeout=1,
                write_timeout=1
            )
            rover_connected = True
            return True, "Rover connected."
        except (serial.SerialException, OSError) as error:
            rover_serial = None
            rover_connected = False
            return False, str(error)


def disconnect_rover():
    global rover_serial, rover_connected

    with rover_lock:
        if rover_serial is not None:
            try:
                rover_serial.close()
            except serial.SerialException:
                pass
        rover_serial = None
        rover_connected = False


@rover_bp.route("/rover/status", methods=["GET"])
def rover_status():
    with rover_lock:
        connected = rover_connected
        command = current_command

    return jsonify({
        "success": True,
        "connected": connected,
        "port": ROVER_PORT,
        "baud": ROVER_BAUD_RATE,
        "current_command": command
    })


@rover_bp.route("/rover/connect", methods=["GET"])
def rover_connect():
    connected, message = connect_rover()
    return jsonify({
        "success": connected,
        "connected": connected,
        "message": message,
        "port": ROVER_PORT,
        "baud": ROVER_BAUD_RATE
    }), 200 if connected else 503


def rover_command(command):
    global current_command, rover_connected

    command = command.upper()
    if command not in VALID_COMMANDS:
        return jsonify({
            "success": False,
            "error": "Invalid rover command."
        }), 400

    with rover_lock:
        if not rover_connected or rover_serial is None:
            connected, message = connect_rover()
            if not connected:
                return jsonify({
                    "success": False,
                    "connected": False,
                    "error": message
                }), 503

        try:
            rover_serial.write(command.encode("ascii"))
            current_command = command
        except (serial.SerialException, OSError) as error:
            rover_connected = False
            return jsonify({
                "success": False,
                "connected": False,
                "error": str(error)
            }), 503

    return jsonify({
        "success": True,
        "connected": True,
        "command": command
    })


@rover_bp.route("/rover/cmd/<command>", methods=["GET"])
def rover_command_route(command):
    return rover_command(command)


@rover_bp.route("/cmd/<command>", methods=["GET"])
def rover_command_legacy(command):
    return rover_command(command)


def register_rover(app):
    app.register_blueprint(rover_bp)
    app.logger.info(
        "Registered rover routes (port=%s, baud=%s)",
        ROVER_PORT,
        ROVER_BAUD_RATE
    )
