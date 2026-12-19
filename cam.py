import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from ipaddress import ip_address, ip_network
from datetime import datetime
import socket
from urllib.parse import urlsplit, urlunsplit

import requests
from flask import Blueprint, Response, jsonify, request

camera_bp = Blueprint("camera", __name__)

CAMERA_BASE_URL = os.environ.get(
    "CAMERA_BASE_URL",
    "http://192.168.136.221"
).rstrip("/")
CAMERA_STREAM_PATH = os.environ.get("CAMERA_STREAM_PATH", "/stream")
CAMERA_STREAM_PORT = int(os.environ.get("CAMERA_STREAM_PORT", "81"))
CAMERA_CONTROL_PATH = os.environ.get("CAMERA_CONTROL_PATH", "/control")
CAMERA_CAPTURE_PATH = os.environ.get("CAMERA_CAPTURE_PATH", "/capture")
CAMERA_LED_CONTROL_VAR = os.environ.get(
    "CAMERA_LED_CONTROL_VAR",
    "led_intensity"
)
CAMERA_TIMEOUT = (3, 10)
CAMERA_STREAM_TIMEOUT = (3, 15)
STORAGE_MOUNT = "/mnt/storage"
CAPTURE_DIR = os.path.join(
    STORAGE_MOUNT,
    "AstronautMonitor",
    "CapturedImages"
)
MAX_FRAME_SIZE = 700000
MAX_STREAM_FRAME_AGE = 8

logger = logging.getLogger(__name__)
frame_condition = threading.Condition()
latest_stream_frame = None
latest_frame_time = 0.0
stream_sequence = 0
camera_connected = False
reader_started = False
reader_error = None
last_logged_reader_error = None
discovery_lock = threading.Lock()
discovered_camera_host = None
last_discovery_attempt = 0.0
CAMERA_DISCOVERY_INTERVAL = 30.0


def compact_camera_error(error):
    if isinstance(error, requests.exceptions.ConnectTimeout):
        return f"Camera connection timed out ({CAMERA_BASE_URL}:{CAMERA_STREAM_PORT})"
    if isinstance(error, requests.exceptions.Timeout):
        return f"Camera response timed out ({CAMERA_BASE_URL}:{CAMERA_STREAM_PORT})"
    if isinstance(error, requests.exceptions.ConnectionError):
        return f"Camera is unreachable ({CAMERA_BASE_URL}:{CAMERA_STREAM_PORT})"
    if isinstance(error, requests.exceptions.HTTPError):
        status = getattr(error.response, "status_code", None)
        return f"Camera returned HTTP {status}" if status else "Camera HTTP request failed"

    message = str(error).strip()
    if not message:
        return error.__class__.__name__

    first_line = message.splitlines()[0]
    if len(first_line) > 100:
        first_line = first_line[:97] + "..."
    return first_line


def camera_url(path):
    return f"{CAMERA_BASE_URL}/{path.lstrip('/')}"


def probe_camera_status(host):
    url = f"http://{host}/status"
    try:
        response = requests.get(url, timeout=(0.25, 0.75))
        if response.status_code != 200:
            return None
        data = response.json()
        if data.get("camera") != "online":
            return None
        reported_ip = data.get("ip")
        if reported_ip:
            ip_address(reported_ip)
            return reported_ip
        return host
    except (requests.RequestException, ValueError, OSError):
        return None


def discover_camera_base_url(force=False):
    global CAMERA_BASE_URL, discovered_camera_host, last_discovery_attempt

    now = time.time()
    if not force and now - last_discovery_attempt < CAMERA_DISCOVERY_INTERVAL:
        return CAMERA_BASE_URL

    last_discovery_attempt = now

    with discovery_lock:
        current_host = urlsplit(CAMERA_BASE_URL).hostname
        if current_host:
            found = probe_camera_status(current_host)
            if found:
                discovered_camera_host = found
                CAMERA_BASE_URL = f"http://{found}"
                return CAMERA_BASE_URL

        hosts = set()
        try:
            local_ip = ip_address(socket.gethostbyname(socket.gethostname()))
            if local_ip.version == 4:
                network = ip_network(f"{local_ip}/24", strict=False)
                hosts.update(str(host) for host in network.hosts())
        except (OSError, ValueError):
            pass

        if current_host:
            try:
                network = ip_network(
                    f"{ip_address(current_host)}/24",
                    strict=False
                )
                hosts.update(str(host) for host in network.hosts())
            except (ValueError, OSError):
                pass

        hosts.discard(socket.gethostbyname(socket.gethostname()))
        with ThreadPoolExecutor(max_workers=32) as executor:
            futures = {
                executor.submit(probe_camera_status, host): host
                for host in hosts
            }
            for future in as_completed(futures):
                found = future.result()
                if found:
                    discovered_camera_host = found
                    CAMERA_BASE_URL = f"http://{found}"
                    executor.shutdown(wait=False, cancel_futures=True)
                    return CAMERA_BASE_URL

    return CAMERA_BASE_URL


def camera_stream_url():
    parts = urlsplit(CAMERA_BASE_URL)
    if not parts.hostname:
        raise ValueError("CAMERA_BASE_URL must include a hostname")

    host = parts.hostname
    if ":" in host:
        host = f"[{host}]"

    return urlunsplit((
        parts.scheme,
        f"{host}:{CAMERA_STREAM_PORT}",
        CAMERA_STREAM_PATH,
        "",
        ""
    ))


def iter_camera_frames(response):
    buffer = bytearray()

    for chunk in response.iter_content(chunk_size=4096):
        if not chunk:
            continue

        buffer.extend(chunk)

        while True:
            frame_start = buffer.find(b"\xff\xd8")
            if frame_start < 0:
                if len(buffer) > 1:
                    del buffer[:-1]
                break

            if frame_start:
                del buffer[:frame_start]

            frame_end = buffer.find(b"\xff\xd9", 2)
            if frame_end < 0:
                if len(buffer) > MAX_FRAME_SIZE:
                    raise ValueError(
                        f"Camera frame exceeds {MAX_FRAME_SIZE} bytes"
                    )
                break

            frame_length = frame_end + 2
            if frame_length > MAX_FRAME_SIZE:
                raise ValueError(
                    f"Camera frame size {frame_length} is outside the "
                    f"allowed range"
                )

            image_data = bytes(buffer[:frame_length])
            del buffer[:frame_length]
            yield image_data


def camera_reader():
    global latest_stream_frame, latest_frame_time, stream_sequence
    global camera_connected, reader_error, last_logged_reader_error

    logger.info("Starting ESP32-CAM Wi-Fi stream discovery")

    while True:
        try:
            stream_url = camera_stream_url()
            with requests.get(
                stream_url,
                stream=True,
                timeout=CAMERA_STREAM_TIMEOUT
            ) as response:
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "")
                if "multipart" not in content_type.lower():
                    raise ValueError(
                        "Camera stream did not return multipart content "
                        f"(Content-Type: {content_type or 'missing'})"
                    )

                with frame_condition:
                    camera_connected = True
                    reader_error = None
                    frame_condition.notify_all()

                logger.info(
                    "Connected to ESP32-CAM Wi-Fi stream (%s)",
                    content_type
                )
                last_logged_reader_error = None

                frame_count = 0
                for image_data in iter_camera_frames(response):
                    with frame_condition:
                        latest_stream_frame = image_data
                        latest_frame_time = time.time()
                        stream_sequence += 1
                        frame_condition.notify_all()

                    frame_count += 1
                    if frame_count == 1 or frame_count % 50 == 0:
                        logger.debug(
                            "Received camera stream frame %d (%d bytes)",
                            frame_count,
                            len(image_data)
                        )

                raise requests.RequestException(
                    "Camera stream ended unexpectedly"
                )
        except (requests.RequestException, OSError, ValueError) as error:
            compact_error = compact_camera_error(error)
            with frame_condition:
                camera_connected = False
                reader_error = compact_error

            if compact_error != last_logged_reader_error:
                logger.warning("ESP32-CAM stream unavailable: %s", compact_error)
                last_logged_reader_error = compact_error

            previous_camera_base_url = CAMERA_BASE_URL
            discovered_url = discover_camera_base_url()
            if discovered_url != previous_camera_base_url:
                logger.info(
                    "ESP32-CAM address discovered at %s",
                    discovered_url
                )
            time.sleep(2)


def start_camera():
    global reader_started

    if reader_started:
        logger.debug("ESP32-CAM Wi-Fi reader is already running")
        return

    reader_started = True
    threading.Thread(
        target=camera_reader,
        name="esp32-camera-wifi",
        daemon=True
    ).start()
    logger.info("ESP32-CAM Wi-Fi reader thread started")


@camera_bp.route("/camera/status")
def camera_status():
    with frame_condition:
        connected = camera_connected
        frame_time = latest_frame_time
        has_frame = latest_stream_frame is not None
        current_error = reader_error

    frame_age = time.time() - frame_time if frame_time else None
    online = (
        connected
        and has_frame
        and frame_age is not None
        and frame_age < MAX_STREAM_FRAME_AGE
    )

    result = {
        "camera": "online" if online else "offline",
        "connection": "Wi-Fi",
        "connection_status": "connected" if connected else "disconnected",
        "device": CAMERA_BASE_URL,
        "last_frame_age_seconds": (
            round(frame_age, 2)
            if frame_age is not None
            else None
        )
    }

    if current_error:
        result["error"] = current_error
    elif not connected:
        result["error"] = "Camera Wi-Fi stream is not connected"
    elif not has_frame:
        result["error"] = "No camera stream frame has been received"
    elif frame_age is not None and frame_age >= MAX_STREAM_FRAME_AGE:
        result["error"] = (
            f"No camera stream frame received for {round(frame_age, 2)} seconds"
        )

    logger.debug(
        "Camera status requested: online=%s connected=%s frame_age=%s",
        online,
        connected,
        frame_age
    )
    return jsonify(result), (200 if online else 503)


@camera_bp.route("/camera/stream")
def camera_stream():
    def generate():
        last_sequence = -1

        while True:
            with frame_condition:
                frame_condition.wait_for(
                    lambda: stream_sequence != last_sequence,
                    timeout=10
                )

                if stream_sequence == last_sequence:
                    continue

                image_data = latest_stream_frame
                last_sequence = stream_sequence

            if image_data is None:
                continue

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                b"Content-Length: "
                + str(len(image_data)).encode("ascii")
                + b"\r\n\r\n"
                + image_data
                + b"\r\n"
            )

    logger.debug("Camera proxy stream client connected")
    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


@camera_bp.route("/camera/view")
def camera_view():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body { margin: 0; background: black; }
            img { width: 100%; height: auto; display: block; }
        </style>
    </head>
    <body>
        <img src="/camera/stream">
    </body>
    </html>
    """


@camera_bp.route("/camera/led")
def camera_led():
    try:
        brightness = int(request.args.get("brightness", 0))
    except ValueError:
        logger.warning("Rejected invalid camera LED brightness value")
        return jsonify({
            "success": False,
            "error": "Brightness must be an integer from 0 to 255"
        }), 400

    if not 0 <= brightness <= 255:
        logger.warning("Rejected out-of-range camera LED brightness: %d", brightness)
        return jsonify({
            "success": False,
            "error": "Brightness must be 0-255"
        }), 400

    params = {
        "var": CAMERA_LED_CONTROL_VAR,
        "val": brightness
    }
    led_url = camera_url(CAMERA_CONTROL_PATH)
    logger.info(
        "Setting ESP32-CAM LED brightness to %d via %s",
        brightness,
        led_url
    )

    try:
        response = requests.get(
            led_url,
            params=params,
            timeout=CAMERA_TIMEOUT
        )
        response.raise_for_status()
        logger.debug(
            "ESP32-CAM LED control succeeded with HTTP %d",
            response.status_code
        )
        return jsonify({
            "success": True,
            "brightness": brightness,
            "connection": "Wi-Fi"
        })
    except requests.RequestException as error:
        compact_error = compact_camera_error(error)
        logger.warning("ESP32-CAM LED control request failed: %s", compact_error)
        return jsonify({
            "success": False,
            "error": compact_error
        }), 502


@camera_bp.route("/camera/capture", methods=["GET", "POST", "PATCH"])
def camera_capture():
    if not os.path.ismount(STORAGE_MOUNT):
        logger.error("Camera capture rejected: %s is not mounted", STORAGE_MOUNT)
        return jsonify({
            "success": False,
            "error": "External storage is not mounted"
        }), 503

    capture_url = camera_url(CAMERA_CAPTURE_PATH)
    logger.info("Requesting ESP32-CAM capture from %s", capture_url)

    try:
        response = requests.get(capture_url, timeout=CAMERA_TIMEOUT)
        capture_source = "capture_endpoint"

        if response.status_code == 404:
            with frame_condition:
                image_data = latest_stream_frame
                frame_age = (
                    time.time() - latest_frame_time
                    if latest_frame_time
                    else None
                )

            if (
                image_data is None
                or frame_age is None
                or frame_age >= MAX_STREAM_FRAME_AGE
            ):
                raise ValueError(
                    f"Camera capture endpoint {CAMERA_CAPTURE_PATH} returned "
                    "404 and no recent stream frame is available"
                )

            capture_source = "stream"
            logger.warning(
                "Camera capture endpoint returned 404; saving latest stream "
                "frame (%.2f seconds old)",
                frame_age
            )
        else:
            response.raise_for_status()
            image_data = response.content

        if (
            not image_data.startswith(b"\xff\xd8")
            or not image_data.endswith(b"\xff\xd9")
            or len(image_data) > MAX_FRAME_SIZE
        ):
            raise ValueError("Camera capture response is not a valid JPEG")

        os.makedirs(CAPTURE_DIR, exist_ok=True)
        filename = datetime.now().strftime(
            "Astronaut_%Y%m%d_%H%M%S_%f.jpg"
        )
        filepath = os.path.join(CAPTURE_DIR, filename)
        temporary_path = filepath + ".tmp"

        with open(temporary_path, "wb") as image_file:
            image_file.write(image_data)

        os.replace(temporary_path, filepath)
        logger.info(
            "Saved ESP32-CAM image %s (%d bytes)",
            filepath,
            len(image_data)
        )

        result = jsonify({
            "success": True,
            "message": "Image captured successfully",
            "filename": filename,
            "saved_to": filepath,
            "size_bytes": len(image_data),
            "source": capture_source
        })
        result.headers["Cache-Control"] = "no-store"
        return result, 201

    except (requests.RequestException, OSError, ValueError) as error:
        compact_error = compact_camera_error(error)
        logger.warning("ESP32-CAM capture failed: %s", compact_error)
        return jsonify({
            "success": False,
            "error": compact_error
        }), 502


def register_camera(app):
    global logger

    logger = app.logger
    app.register_blueprint(camera_bp)
    start_camera()
    logger.info(
        "Registered ESP32-CAM Wi-Fi routes for %s "
        "(stream=%s, control=%s, capture=%s)",
        CAMERA_BASE_URL,
        camera_stream_url(),
        CAMERA_CONTROL_PATH,
        CAMERA_CAPTURE_PATH
    )
