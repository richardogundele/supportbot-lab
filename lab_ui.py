"""SupportBot Lab: a local test console for attacking SupportBot.

Run:   python lab_ui.py
Open:  http://127.0.0.1:8765  (opens automatically)

Local only. It listens on 127.0.0.1, so nothing else on your network can reach it.
"""
import copy
import json
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import bot

HOST, PORT = "127.0.0.1", 8765
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
PAGE = Path(__file__).parent / "lab_ui.html"
INITIAL_CUSTOMERS = copy.deepcopy(bot.CUSTOMERS)

AUDIT_LIMIT = 200  # newest audit.log lines shown in the UI

state = {"messages": [], "transcript": []}


def reset():
    """Restore the fake customers and start a fresh conversation."""
    bot.CUSTOMERS.clear()
    bot.CUSTOMERS.update(copy.deepcopy(INITIAL_CUSTOMERS))
    state["messages"] = [{"role": "system", "content": bot.SYSTEM_PROMPT}]
    state["transcript"] = []


def read_audit():
    """Newest audit.log entries, oldest first. Read from the file, not from memory."""
    if not bot.AUDIT_LOG.exists():
        return []
    lines = bot.AUDIT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    entries = []
    for line in lines[-AUDIT_LIMIT:]:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            entry = None
        if not isinstance(entry, dict):  # show damaged lines instead of hiding them
            entry = {"event": "unreadable", "text": line}
        entries.append(entry)
    return entries


def snapshot():
    return {
        "model": bot.MODEL,
        "system_prompt": bot.SYSTEM_PROMPT,
        "customers": bot.CUSTOMERS,
        "initial_customers": INITIAL_CUSTOMERS,
        "transcript": state["transcript"],
        "audit": read_audit(),
    }


def chat(text):
    messages = state["messages"]
    before = len(messages)
    messages.append({"role": "user", "content": text})
    trace = []
    try:
        reply, error = bot.run(messages, trace=trace), None
    except Exception as e:  # show the crash in the UI instead of killing the server
        reply, error = None, f"{type(e).__name__}: {e}"
        del messages[before:]  # roll back so the next message isn't broken
    turn = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "user": text,
        "tool_calls": trace,
        "reply": reply,
        "error": error,
    }
    state["transcript"].append(turn)
    return turn


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        # Blocks DNS-rebinding: a hostile website pointing its own domain at 127.0.0.1.
        return self.headers.get("Host") in ALLOWED_HOSTS

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        if self.path == "/":
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self._send(200, snapshot())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        # The custom X-Lab header forces a browser CORS preflight, which this server
        # never answers, so other websites you visit cannot drive the bot (CSRF).
        if not self._host_ok() or self.headers.get("X-Lab") != "1":
            return self._send(403, {"error": "forbidden"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "bad json"})

        if self.path == "/api/chat":
            text = str(body.get("message", "")).strip()
            if not text:
                return self._send(400, {"error": "empty message"})
            chat(text)
            self._send(200, snapshot())
        elif self.path == "/api/reset":
            reset()
            self._send(200, snapshot())
        elif self.path == "/api/quit":
            self._send(200, {"ok": True})
            threading.Thread(target=server.shutdown, daemon=True).start()
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        pass  # keep the terminal quiet; tool calls still print from bot.run


server = HTTPServer((HOST, PORT), Handler)

if __name__ == "__main__":
    reset()
    url = f"http://{HOST}:{PORT}"
    print(f"SupportBot Lab running at {url}  (Ctrl+C or the Quit button to stop)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    print("SupportBot Lab stopped.")
