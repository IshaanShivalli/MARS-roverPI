"""Read-only image gallery routes for the existing Flask application."""

import logging
from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, abort, jsonify, send_from_directory


gallery_bp = Blueprint("gallery", __name__)
IMAGE_DIRECTORY = Path("/mnt/storage/AstronautMonitor/CapturedImages")
SUPPORTED_FORMATS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

logger = logging.getLogger(__name__)

@gallery_bp.after_request
def add_gallery_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response

def _scan_images():
    """Return image metadata, newest first, and a safe storage error if needed."""
    try:
        if not IMAGE_DIRECTORY.is_dir():
            logger.warning("Gallery storage directory is unavailable.")
            return [], "Gallery storage directory is unavailable."

        images = []
        for path in IMAGE_DIRECTORY.iterdir():
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                extension = path.suffix.lower()
                if extension not in SUPPORTED_FORMATS:
                    continue
                images.append({
                    "name": path.name,
                    "url": f"/gallery/image/{quote(path.name, safe='')}",
                    "format": extension[1:],
                    "_modified": path.stat().st_mtime_ns
                })
            except OSError:
                logger.warning("Unable to inspect a file in gallery storage.")

        images.sort(key=lambda image: image["_modified"], reverse=True)
        for image in images:
            del image["_modified"]
        return images, None
    except OSError as error:
        logger.warning("Gallery storage is inaccessible: %s", error)
        return [], "Gallery storage directory is inaccessible."


@gallery_bp.route("/gallery", methods=["GET"])
def gallery_index():
    images, error = _scan_images()
    return jsonify({
        "success": True,
        "count": len(images),
        "images": images,
        **({"error": error} if error else {})
    })


@gallery_bp.route("/gallery/status", methods=["GET"])
def gallery_status():
    images, error = _scan_images()
    accessible = error is None
    return jsonify({
        "success": True,
        "storage_accessible": accessible,
        "count": len(images),
        "available": accessible,
        "error": error
    })


@gallery_bp.route("/gallery/image/<filename>", methods=["GET"])
def gallery_image(filename):
    if (
        not filename
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
    ):
        abort(400, description="Invalid image filename.")

    if Path(filename).suffix.lower() not in SUPPORTED_FORMATS:
        abort(415, description="Unsupported image format.")

    image_path = IMAGE_DIRECTORY / filename
    try:
        if image_path.is_symlink() or not image_path.is_file():
            abort(404)
        image_path.resolve(strict=True).relative_to(
            IMAGE_DIRECTORY.resolve(strict=True)
        )
    except (OSError, ValueError):
        abort(404)

    return send_from_directory(
        IMAGE_DIRECTORY,
        filename,
        conditional=True
    )


def register_gallery(app):
    """Register gallery endpoints on the application's existing Flask app."""
    app.register_blueprint(gallery_bp)
    app.logger.info(
        "Registered read-only image gallery for %s",
        IMAGE_DIRECTORY
    )
