
import requests

from flask import Blueprint, Response, jsonify, request


# =========================================================
# ESP32-CAM CONFIGURATION
# =========================================================

CAMERA_IP = "192.168.6.180"  # CHANGE to your ESP32-CAM IP

CAMERA_STREAM_URL = f"http://{CAMERA_IP}:81/stream"
CAMERA_CONTROL_URL = f"http://{CAMERA_IP}/control"
CAMERA_STATUS_URL = f"http://{CAMERA_IP}/"


camera_bp = Blueprint("camera", __name__)


# =========================================================
# CAMERA STATUS
# =========================================================

@camera_bp.route("/camera/status")
def camera_status():

    try:
        response = requests.get(
            CAMERA_STATUS_URL,
            timeout=3
        )

        response.raise_for_status()

        return jsonify({
            "camera": "online",
            "ip": CAMERA_IP
        })

    except requests.RequestException:

        return jsonify({
            "camera": "offline",
            "ip": CAMERA_IP
        }), 503


# =========================================================
# CAMERA STREAM PROXY
# ESP32-CAM -> PI 5 -> MOBILE
# =========================================================

@camera_bp.route("/camera/stream")
def camera_stream():

    try:

        camera_response = requests.get(
            CAMERA_STREAM_URL,
            stream=True,
            timeout=(5, None)
        )

        camera_response.raise_for_status()

        content_type = camera_response.headers.get(
            "Content-Type",
            "multipart/x-mixed-replace"
        )

        def generate():

            try:

                for chunk in camera_response.iter_content(
                    chunk_size=4096
                ):

                    if chunk:
                        yield chunk

            finally:
                camera_response.close()

        return Response(
            generate(),
            content_type=content_type
        )

    except requests.RequestException as error:

        return jsonify({
            "error": "Camera stream unavailable",
            "details": str(error)
        }), 503


# =========================================================
# CAMERA VIEW
# WebViewer displays this page
# =========================================================

@camera_bp.route("/camera/view")
def camera_view():

    return """
    <!DOCTYPE html>
    <html>
    <head>

        <meta name="viewport"
              content="width=device-width, initial-scale=1">

        <style>

            body {
                margin: 0;
                background: black;
            }

            img {
                width: 100%;
                height: auto;
                display: block;
            }

        </style>

    </head>

    <body>

        <img src="/camera/stream">

    </body>
    </html>
    """


# =========================================================
# CAMERA LED BRIGHTNESS
# =========================================================

@camera_bp.route("/camera/led")
def camera_led():

    try:

        brightness = int(
            request.args.get("brightness", 0)
        )

        if not 0 <= brightness <= 255:

            return jsonify({
                "success": False,
                "error": "Brightness must be 0-255"
            }), 400

        response = requests.get(
            CAMERA_CONTROL_URL,
            params={
                "var": "led_intensity",
                "val": brightness
            },
            timeout=3
        )

        response.raise_for_status()

        return jsonify({
            "success": True,
            "brightness": brightness
        })

    except (ValueError, requests.RequestException) as error:

        return jsonify({
            "success": False,
            "error": str(error)
        }), 400


# =========================================================
# REGISTER CAMERA ROUTES IN MAIN APP
# =========================================================

def register_camera(app):

    app.register_blueprint(camera_bp)

