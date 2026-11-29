import glob
import os
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

from flask import Flask, jsonify, request, send_file
from flask_cors import CORS

app = Flask(__name__)
CORS(app, resources={r"/download": {"origins": "*"}})

ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "music.youtube.com", "youtu.be", "www.youtu.be",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
}


def is_youtube_url(value):
    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme in ("http", "https") and (
            host in ALLOWED_HOSTS or host.endswith(".youtube.com")
        )
    except (TypeError, ValueError):
        return False


@app.get("/")
def home():
    return jsonify({
        "status": "Ashraf YouTube Engine Working",
        "purpose": "YouTube downloads only",
        "formats": ["mp4", "mp3"],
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
        "max": "bv*+ba/b",
    }
    if quality not in quality_map:
        quality = "720"

    workdir = tempfile.mkdtemp(prefix="ashraf_yt_")
    output_template = os.path.join(workdir, "%(title).100B [%(id)s].%(ext)s")

    # Use the installed yt-dlp Python package and Deno for YouTube's JS challenges.
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--no-progress",
        "--js-runtimes", "deno",
        "--socket-timeout", "30",
        "--retries", "3",
        "--fragment-retries", "3",
        "-o", output_template,
    ]

    if mode == "audio":
        cmd += ["-f", "bestaudio/best", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        cmd += ["-f", quality_map[quality], "--merge-output-format", "mp4"]
    cmd.append(url)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )

        if result.returncode != 0:
            details = (result.stderr or result.stdout or "لا توجد تفاصيل من yt-dlp")[-1800:]
            shutil.rmtree(workdir, ignore_errors=True)
            return jsonify({
                "error": "تعذر تنزيل فيديو يوتيوب",
                "details": details,
            }), 502

        candidates = [
            path for path in glob.glob(os.path.join(workdir, "*"))
            if os.path.isfile(path) and not path.endswith((".part", ".ytdl"))
        ]
        if not candidates:
            shutil.rmtree(workdir, ignore_errors=True)
            return jsonify({"error": "لم يتم إنشاء ملف التنزيل"}), 502

        file_path = max(candidates, key=os.path.getsize)
        response = send_file(
            file_path,
            as_attachment=True,
            download_name=os.path.basename(file_path),
            conditional=True,
        )
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        return response

    except subprocess.TimeoutExpired:
        shutil.rmtree(workdir, ignore_errors=True)
        return jsonify({
            "error": "استغرق التنزيل وقتاً طويلاً. جرّب فيديو أقصر أو دقة أقل.",
        }), 504
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        app.logger.exception("Download failed")
        return jsonify({
            "error": "حدث خطأ داخل المحرك",
            "details": str(exc)[:500],
        }), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
