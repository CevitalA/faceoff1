#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LiveFaceScan license server.

- Standard library only. No pip install.
- Reads the Telegram bot token from the TELEGRAM_BOT_TOKEN env var. Never hard-code it.
- HTTP endpoints: GET /health  and  GET /verify?code=LF-XXXX-XXXX-CCCC
- Telegram bot commands: /new [days]  /revoke CODE  /list

Run:
    set TELEGRAM_BOT_TOKEN=123456:ABC...
    set ADMIN_CHAT_ID=123456789
    python license_server.py

Source file is pure ASCII on purpose: the Arabic messages are stored as
\\uXXXX escapes so the script parses on Windows with any console code page.
"""

import hashlib
import json
import os
import secrets
import socketserver
import string
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SALT = "LIVEFACESCAN-2026"
DAY_MS = 24 * 60 * 60 * 1000
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.environ.get("ADMIN_CHAT_ID", "").strip()
HOST = os.environ.get("HOST", "0.0.0.0").strip() or "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
DEFAULT_DAYS = int(os.environ.get("DEFAULT_DAYS", "30"))


def resolve_codes_file():
    """CODES_FILE wins. Otherwise /data/codes.json when a volume is mounted
    (Railway volume path), else codes.json next to the script."""
    explicit = os.environ.get("CODES_FILE", "").strip()
    if explicit:
        return explicit
    if os.path.isdir("/data"):
        return "/data/codes.json"
    return "codes.json"


CODES_FILE = resolve_codes_file()

_lock = threading.Lock()

MSG = {
    "admin_only": "\u0647\u0630\u0627 \u0627\u0644\u0623\u0645\u0631 \u0644\u0644\u0645\u0633\u0624\u0648\u0644 \u0641\u0642\u0637.",
    "new_code": "\u0643\u0648\u062f \u062c\u062f\u064a\u062f \u0644\u0645\u062f\u0629 {} \u064a\u0648\u0645:\n{}\n\n\u064a\u062f\u062e\u0644 \u0641\u064a \u0627\u0644\u062a\u0637\u0628\u064a\u0642 \u0641\u064a \u0634\u0627\u0634\u0629 \u0627\u0644\u062a\u0641\u0639\u064a\u0644.",
    "revoke_usage": "\u0627\u0633\u062a\u062e\u062f\u0645: /revoke LF-XXXX-XXXX-CCCC",
    "revoked": "\u062a\u0645 \u0625\u0644\u063a\u0627\u0621 \u0627\u0644\u0643\u0648\u062f.",
    "not_found": "\u0627\u0644\u0643\u0648\u062f \u063a\u064a\u0631 \u0645\u0648\u062c\u0648\u062f.",
    "no_codes": "\u0644\u0627 \u062a\u0648\u062c\u062f \u0623\u0643\u0648\u0627\u062f.",
    "list_line": "{} - {} (\u0641\u0627\u0636\u0644 {} \u064a\u0648\u0645)",
    "start_help": "\u0627\u0644\u0623\u0648\u0627\u0645\u0631:\n/new [\u0623\u064a\u0627\u0645] - \u0643\u0648\u062f \u062c\u062f\u064a\u062f\n/revoke \u0643\u0648\u062f - \u0625\u0644\u063a\u0627\u0621\n/list - \u0643\u0644 \u0627\u0644\u0623\u0643\u0648\u0627\u062f",
    "state_revoked": "\u0645\u0644\u063a\u064a",
    "state_expired": "\u0645\u0646\u062a\u0647\u064a",
    "state_active": "\u0634\u063a\u0627\u0644",
    "boot_http": "HTTP \u0639\u0644\u0649 \u0627\u0644\u0645\u0646\u0641\u0630 {}",
    "boot_no_token": "\u0644\u0627 \u064a\u0648\u062c\u062f TELEGRAM_BOT_TOKEN\u060c \u0627\u0644\u0628\u0648\u062a \u0644\u0646 \u064a\u0639\u0645\u0644 (\u0627\u0644\u0633\u064a\u0631\u0641\u0631 \u0634\u063a\u0627\u0644).",
    "boot_bot": "\u0627\u0644\u0628\u0648\u062a \u0634\u063a\u0627\u0644...",
    "boot_error": "\u062e\u0637\u0623 \u0641\u064a \u0627\u0644\u0628\u0648\u062a: {}",
    "boot_http_fail": "\u0645\u0646\u0641\u0630 {0} \u0645\u0634 \u0645\u062a\u0627\u062d: {1}",
    "boot_codes": "\u0645\u0644\u0641 \u0627\u0644\u0623\u0643\u0648\u0627\u062f: {}",
}


def safe_print(text):
    try:
        print(text)
    except Exception:
        try:
            sys.stdout.write(text.encode("ascii", "replace").decode("ascii") + "\n")
        except Exception:
            pass


def checksum(payload):
    digest = hashlib.sha256((SALT + payload).encode("utf-8")).hexdigest()
    return digest[:4].upper()


def make_code():
    alphabet = string.ascii_uppercase + string.digits
    p1 = "".join(secrets.choice(alphabet) for _ in range(4))
    p2 = "".join(secrets.choice(alphabet) for _ in range(4))
    payload = p1 + p2
    return "LF-{}-{}-{}".format(p1, p2, checksum(payload))


def load_codes():
    if not os.path.exists(CODES_FILE):
        return {}
    try:
        with open(CODES_FILE, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return {}


def save_codes(codes):
    directory = os.path.dirname(os.path.abspath(CODES_FILE))
    if directory and not os.path.isdir(directory):
        try:
            os.makedirs(directory, exist_ok=True)
        except Exception as error:
            safe_print(MSG["boot_error"].format(error))
    with open(CODES_FILE, "w", encoding="utf-8") as handle:
        json.dump(codes, handle, ensure_ascii=False, indent=2)


def create_code(days):
    with _lock:
        codes = load_codes()
        code = make_code()
        while code in codes:
            code = make_code()
        now_ms = int(time.time() * 1000)
        codes[code] = {
            "created_at_ms": now_ms,
            "expires_at_ms": now_ms + days * DAY_MS,
            "revoked": False,
        }
        save_codes(codes)
    return code


def revoke_code(code):
    code = code.strip().upper()
    with _lock:
        codes = load_codes()
        if code not in codes:
            return False
        codes[code]["revoked"] = True
        save_codes(codes)
    return True


def verify_code(code):
    code = code.strip().upper()
    parts = code.split("-")
    if len(parts) != 4 or parts[0] != "LF":
        return {"valid": False}
    if checksum(parts[1] + parts[2]) != parts[3]:
        return {"valid": False}
    with _lock:
        entry = load_codes().get(code)
    if entry is None:
        return {"valid": False}
    if entry.get("revoked"):
        return {"valid": False}
    expires = int(entry.get("expires_at_ms", 0))
    if expires and expires <= int(time.time() * 1000):
        return {"valid": False, "expires_at_ms": expires}
    return {"valid": True, "expires_at_ms": expires}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            self._json({"ok": True})
            return
        if parsed.path == "/verify":
            params = urllib.parse.parse_qs(parsed.query)
            code = (params.get("code") or [""])[0]
            self._json(verify_code(code))
            return
        self._json({"error": "not found"}, status=404)

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    """HTTPServer.server_bind() calls socket.getfqdn(), which can hang for
    seconds in containers and delay the Railway healthcheck. Skip it."""

    daemon_threads = True

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name = HOST
        self.server_port = self.server_address[1]


def start_http():
    try:
        server = Server((HOST, PORT), Handler)
    except Exception as error:
        # If the port is taken the service cannot work: fail loudly so Railway
        # shows the real reason instead of a healthcheck timeout.
        safe_print(MSG["boot_http_fail"].format(PORT, error))
        os._exit(1)
    safe_print(MSG["boot_http"].format(PORT))
    server.serve_forever()


def tg(method, payload):
    url = "https://api.telegram.org/bot{}/{}".format(TOKEN, method)
    data = urllib.parse.urlencode(payload).encode("utf-8")
    with urllib.request.urlopen(url, data=data, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def allowed(chat_id):
    return (not ADMIN_CHAT_ID) or str(chat_id) == ADMIN_CHAT_ID


def bot_loop():
    if not TOKEN:
        safe_print(MSG["boot_no_token"])
        return
    offset = None
    safe_print(MSG["boot_bot"])
    while True:
        try:
            params = {"timeout": 50}
            if offset is not None:
                params["offset"] = offset
            result = tg("getUpdates", params).get("result", [])
            for update in result:
                offset = update["update_id"] + 1
                message = update.get("message") or {}
                chat_id = str((message.get("chat") or {}).get("id", ""))
                text = (message.get("text") or "").strip()
                if not text.startswith("/"):
                    continue
                if not allowed(chat_id):
                    tg("sendMessage", {"chat_id": chat_id, "text": MSG["admin_only"]})
                    continue
                parts = text.split()
                command = parts[0].split("@")[0].lower()
                if command == "/new":
                    days = DEFAULT_DAYS
                    if len(parts) > 1 and parts[1].isdigit():
                        days = max(1, min(365, int(parts[1])))
                    code = create_code(days)
                    tg("sendMessage", {
                        "chat_id": chat_id,
                        "text": MSG["new_code"].format(days, code),
                    })
                elif command == "/revoke":
                    if len(parts) < 2:
                        tg("sendMessage", {"chat_id": chat_id, "text": MSG["revoke_usage"]})
                        continue
                    ok = revoke_code(parts[1])
                    tg("sendMessage", {
                        "chat_id": chat_id,
                        "text": MSG["revoked"] if ok else MSG["not_found"],
                    })
                elif command == "/list":
                    with _lock:
                        codes = load_codes()
                    if not codes:
                        tg("sendMessage", {"chat_id": chat_id, "text": MSG["no_codes"]})
                        continue
                    lines = []
                    now = int(time.time() * 1000)
                    for code, entry in codes.items():
                        if entry.get("revoked"):
                            state = MSG["state_revoked"]
                        elif entry.get("expires_at_ms", 0) <= now:
                            state = MSG["state_expired"]
                        else:
                            state = MSG["state_active"]
                        days_left = max(0, (entry.get("expires_at_ms", 0) - now) // DAY_MS)
                        lines.append(MSG["list_line"].format(code, state, days_left))
                    tg("sendMessage", {"chat_id": chat_id, "text": "\n".join(lines[:60])})
                elif command == "/start":
                    tg("sendMessage", {"chat_id": chat_id, "text": MSG["start_help"]})
        except Exception as error:
            safe_print(MSG["boot_error"].format(error))
            time.sleep(3)


if __name__ == "__main__":
    codes_dir = os.path.dirname(os.path.abspath(CODES_FILE))
    if codes_dir and not os.path.isdir(codes_dir):
        try:
            os.makedirs(codes_dir, exist_ok=True)
        except Exception as error:
            safe_print(MSG["boot_error"].format(error))
    safe_print(MSG["boot_codes"].format(CODES_FILE))
    threading.Thread(target=start_http, daemon=True).start()
    bot_loop()
