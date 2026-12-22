"""PC statistics over HTTP for the ESP32-S3 monitor (OLED 128x64).

Run:
    pip install -r requirements.txt
    python monitor.py

Check in a browser:
    http://<PC_IP>:5000/stats

This is the Wi-Fi variant. If the board is connected via USB, use
monitor_usb.py instead; no Wi-Fi or PC IP address is needed.
"""

from __future__ import annotations

from flask import Flask, jsonify

from stats import collect_stats

app = Flask(__name__)


@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/stats")
def stats():
    return jsonify(collect_stats())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
