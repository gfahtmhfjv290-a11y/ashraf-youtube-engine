import os
import re
import glob
import shutil
import tempfile
import subprocess
from urllib.parse import urlparse

from flask import Flask, request, jsonify, send_file, after_this_request
from flask_cors import CORS

app = Flask(__name__)
CORS(app, resources={r"/download": {"origins": "*"}})

# This service is intentionally limited to YouTube links.
ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "music.youtube.com", "youtu.be", "www.youtube-nocookie.com"
}

def is_youtube_url(value):
    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and (
            host in ALLOWED_HOSTS or host.endswith(".youtube.com")
        )
    except Exception:
        return False

@app.get("/")
def home():
    return jsonify({
        "status": "Ashraf YouTube Engine Working",
        "purpose": "YouTube downloads only"
    })

@app.get("/health")
def health():
    return jsonify({"ok": True})

@app.post("/download")
def download():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url", "")).strip()
    mode = str(data.get("type", "video")).lower()
    quality = str(data.get("quality", "720")).lower()

    if not url:
        return jsonify({"error": "أدخل رابط يوتيوب"}), 400
    if not is_youtube_url(url):
        return jsonify({"error": "هذا المحرك مخصص لروابط YouTube فقط"}), 400
    if mode not in ("video", "audio"):
        return jsonify({"error": "نوع التنزيل غير صحيح"}), 400

    quality_map = {
        "360": "bv*[height<=360]+ba/b[height<=360]/b",
        "480": "bv*[height<=480]+ba/b[height<=480]/b",
        "720": "bv*[height<=720]+ba/b[height<=720]/b",
        "1080": "bv*[height<=1080]+ba/b[height<=1080]/b",
        "max": "bv*+ba/b"
    }
    if quality not in quality_map:
        quality = "720"

    workdir = tempfile.mkdtemp(prefix="ashraf_yt_")
    output_template = os.path.join(workdir, "%(title).120B [%(id)s].%(ext)s")

    if mode == "audio":
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            "-f", "bestaudio/best",
            "-x",
            "--audio-format", "mp3",
            "--audio-quality", "0",
            "-o", output_template,
            url
        ]
    else:
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            "-f", quality_map[quality],
            "--merge-output-format", "mp4",
            "-o", output_template,
            url
        ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=240
        )

        if result.returncode != 0:
            details = (result.stderr or result.stdout or "")[-1200:]
            shutil.rmtree(workdir, ignore_errors=True)
            return jsonify({
                "error": "تعذر تنزيل فيديو يوتيوب",
                "details": details
            }), 502

        candidates = [
            path for path in glob.glob(os.path.join(workdir, "*"))
            if os.path.isfile(path) and not path.endswith((".part", ".ytdl"))
        ]
        if not candidates:
            shutil.rmtree(workdir, ignore_errors=True)
            return jsonify({"error": "لم يتم إنشاء ملف التنزيل"}), 502

        file_path = max(candidates, key=os.path.getsize)
        filename = os.path.basename(file_path)

        @after_this_request
        def cleanup(response):
            # The response is streamed; cleanup after Flask finishes the response.
            # A short-lived background deletion is not available here, so retain
            # the directory until the response has been sent by the WSGI server.
            return response

        response = send_file(
            file_path,
            as_attachment=True,
            download_name=filename,
            conditional=True
        )

        # Remove temporary files when the response closes.
        original_close = response.close
        def close_and_cleanup():
            try:
                original_close()
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
        response.close = close_and_cleanup
        return response

    except subprocess.TimeoutExpired:
        shutil.rmtree(workdir, ignore_errors=True)
        return jsonify({
            "error": "استغرق التنزيل وقتاً طويلاً. جرّب فيديو أقصر."
        }), 504
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        return jsonify({"error": "حدث خطأ داخل المحرك", "details": str(exc)[:500]}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
