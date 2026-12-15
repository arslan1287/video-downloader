"""Video Downloader

Run:  python app.py   then open http://localhost:5000
Needs: Python 3.9+, ffmpeg installed, and `pip install -r requirements.txt`
"""
import ipaddress
import os
import shutil
import socket
import tempfile
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, after_this_request, jsonify, request, send_file, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)

RESOLUTIONS = [360, 720, 1080]  # the 3 MP4 qualities offered in the app


def is_safe_url(url: str) -> bool:
    """Only allow http(s) links that point to the public internet."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        for entry in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(entry[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return resp


@app.route("/api/<path:_>", methods=["OPTIONS"])
def preflight(_):
    return ("", 204)


@app.get("/")
def home():
    return send_from_directory(HERE, "index.html")


@app.post("/api/search")
def search():
    data = request.get_json(silent=True) or {}
    q = (data.get("q") or "").strip()[:100]
    if not q:
        return jsonify(error="Type something to search."), 400
    prefix = "ytsearchdate20:" if data.get("sort") == "latest" else "ytsearch20:"
    try:
        opts = {"quiet": True, "extract_flat": True, "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            d = ydl.extract_info(prefix + q, download=False)
    except Exception:
        return jsonify(error="Search failed. Try again."), 422
    items = []
    for e in d.get("entries") or []:
        if not e or not e.get("id"):
            continue
        items.append(dict(
            title=e.get("title") or "video",
            url=e.get("url") or "https://www.youtube.com/watch?v=" + e["id"],
            thumbnail="https://i.ytimg.com/vi/%s/mqdefault.jpg" % e["id"],
            channel=e.get("channel") or e.get("uploader"),
            duration=e.get("duration"),
            views=e.get("view_count"),
        ))
    return jsonify(results=items)


@app.post("/api/info")
def info():
    url = ((request.get_json(silent=True) or {}).get("url") or "").strip()
    if not is_safe_url(url):
        return jsonify(error="Please paste a valid video link."), 400
    try:
        opts = {"quiet": True, "noplaylist": True, "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            d = ydl.extract_info(url, download=False)
    except Exception:
        return jsonify(error="Could not read this link. Is the video public?"), 422

    max_h = max([f.get("height") or 0 for f in d.get("formats", [])] or [0])
    available = [r for r in RESOLUTIONS if r <= max_h] or [RESOLUTIONS[0]]
    return jsonify(
        title=d.get("title") or "video",
        thumbnail=d.get("thumbnail"),
        uploader=d.get("uploader"),
        duration=d.get("duration"),
        resolutions=available,
    )


@app.get("/api/download")
def download():
    url = (request.args.get("url") or "").strip()
    try:
        res = int(request.args.get("res", "720"))
    except ValueError:
        res = 720
    if res not in RESOLUTIONS or not is_safe_url(url):
        return jsonify(error="Bad request."), 400

    tmp = tempfile.mkdtemp(prefix="vd_")

    @after_this_request
    def cleanup(response):
        shutil.rmtree(tmp, ignore_errors=True)
        return response

    opts = {
        "quiet": True,
        "noplaylist": True,
        "outtmpl": os.path.join(tmp, "%(title).80s.%(ext)s"),
        "format": (
            f"bestvideo[height<={res}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo[height<={res}]+bestaudio/best[height<={res}]/best"
        ),
        "merge_output_format": "mp4",
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception:
        return jsonify(error="Download failed. Try another quality or link."), 500

    files = sorted(os.listdir(tmp), key=lambda n: not n.endswith(".mp4"))
    if not files:
        return jsonify(error="Download failed."), 500
    return send_file(os.path.join(tmp, files[0]), as_attachment=True, download_name=files[0])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
