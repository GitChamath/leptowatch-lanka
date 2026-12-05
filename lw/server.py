"""Local API + dashboard server (standard library only).

GET  /                         dashboard
GET  /api/summary              current alerts, badges, track records, pooled results (no history)
GET  /api/district/<name>      one district with its full monthly history
GET  /api/replay?month=&lag=   what every district was told for a past month, and what happened
GET  /api/status               data freshness and recent runs
GET  /readme                    the technical README (plain text)
GET  /api/weekly               weekly rolling outlook (next 4 weeks and weeks 5-8), its back-test and model
POST /api/weekly_cases         officer counts for the last 28 days: district,YYYY-MM-DD,cases -> weekly outlook recomputed
POST /api/cases                officer counts as CSV lines: district,YYYY-MM,cases  -> alerts recomputed
"""
import datetime as dt
import hmac
import json
import os
import re
import sqlite3
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config, engine, store, weekly

MAX_CASES_HARD = 10_000
OUTLIER_FACTOR = 5.0
OUTLIER_FLOOR = 100

WEB = config.ROOT / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".geojson": "application/json",
         ".svg": "image/svg+xml"}
_lock = threading.Lock()
_state = {}
_mtime = None
WEEKLY_STATE = config.DATA / "weekly_state.json"
_weekly, _wmtime = {}, None


def load_weekly():
    global _weekly, _wmtime
    if not WEEKLY_STATE.exists():
        return {}
    m = WEEKLY_STATE.stat().st_mtime
    if m != _wmtime:
        _weekly, _wmtime = json.loads(WEEKLY_STATE.read_text(encoding="utf-8")), m
    return _weekly


def rebuild_weekly():
    """Live weekly outlook only, reusing the checked model (no retraining per count)."""
    with _lock:
        state = dict(load_weekly())
        cons = weekly.open_all()
        state["districts"] = weekly.live(cons, state.get("ml"))
        for c in cons:
            c.close()
        tmp = WEEKLY_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")
        tmp.replace(WEEKLY_STATE)
    load_weekly()


def load_state():
    """(Re)load state.json when it changed on disk, e.g. after a scheduled update."""
    global _state, _mtime
    mtime = config.STATE_PATH.stat().st_mtime
    if mtime != _mtime:
        _state = json.loads(config.STATE_PATH.read_text(encoding="utf-8"))
        _mtime = mtime


def rebuild():
    with _lock, store.connect() as con:
        state = engine.build_state(con, ml_model=_state.get("ml"))   # reuse the checked model; no retraining per count
        state["runs"] = store.recent_runs(con)
        engine.write_state(state)
        store.log_run(con, "build_state", "ok", "after officer counts")
    load_state()


def summary():
    return {k: v for k, v in _state.items() if k != "districts"} | {
        "districts": {n: {k: v for k, v in d.items() if k != "history"} for n, d in _state["districts"].items()}}


def replay(month, lag):
    out = {}
    for name, d in _state["districts"].items():
        rec = next((h for h in d["history"] if h["target"] == month and h["lag"] == lag), None)
        out[name] = rec
    return {"month": month, "lag": lag, "districts": out}


def parse_counts(text):
    rows, errors = [], []
    for n, line in enumerate(text.strip().splitlines(), 1):
        parts = [p.strip() for p in line.split(",")]
        if n == 1 and parts[0].lower() == "district":
            continue
        if len(parts) != 3:
            errors.append(f"line {n}: expected district,YYYY-MM,cases"); continue
        district, month, cases = parts
        match = next((d for d in config.DISTRICTS if d.lower() == district.lower()), None)
        if not match:
            errors.append(f"line {n}: unknown district '{district}'")
        elif not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
            errors.append(f"line {n}: month must be YYYY-MM")
        elif not cases.isdigit():
            errors.append(f"line {n}: cases must be a whole number")
        else:
            rows.append((month, match, int(cases)))
    return rows, errors


def _configured_tokens():
    """Parse LW_OFFICER_TOKEN or LW_OFFICER_TOKENS ('tok1:actor@District,tok2:admin').
    Returns dict {token: (actor, allowed_district_or_None)}; empty dict means local open mode."""
    tokens = {}
    single = os.environ.get("LW_OFFICER_TOKEN", "").strip()
    if single:
        tokens[single] = ("officer", None)
    raw = os.environ.get("LW_OFFICER_TOKENS", "").strip()
    for item in (raw.split(",") if raw else []):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            tok, meta = item.split(":", 1)
            if "@" in meta:
                actor, dist = meta.split("@", 1)
                match = next((d for d in config.DISTRICTS if d.lower() == dist.strip().lower()), None)
                tokens[tok.strip()] = (actor.strip() or "officer", match)
            else:
                tokens[tok.strip()] = (meta.strip() or "officer", None)
        else:
            tokens[item] = ("officer", None)
    return tokens


def _check_auth(headers):
    """Verify bearer/officer token when tokens are configured (or fail closed if non-loopback)."""
    tokens = _configured_tokens()
    if not tokens:
        return True, ("local", None), None
    auth = headers.get("Authorization", "")
    supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else headers.get("X-Officer-Token", "").strip()
    if not supplied:
        return False, None, (401, "officer token required")
    for expected, meta in tokens.items():
        if hmac.compare_digest(supplied, expected):
            return True, meta, None
    return False, None, (403, "invalid officer token")


def _plausibility_error(district, cases, confirm=False):
    """Guard against accidental typos: hard cap + outlier check against district usual."""
    if cases < 0 or cases > MAX_CASES_HARD:
        return 400, f"{district}: cases must be between 0 and {MAX_CASES_HARD}"
    if confirm:
        return None
    wrec = _weekly.get("districts", {}).get(district, {}).get("1")
    normal = (wrec or {}).get("officer_normal") or (wrec or {}).get("cases_normal")
    limit = max(OUTLIER_FLOOR, int(OUTLIER_FACTOR * normal)) if normal else 500
    if cases > limit:
        return 422, f"{district}: {cases} cases looks unusually high (threshold {limit}); resend with confirmation"
    return None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        path = url.path
        if path.startswith("/api/"):
            load_state()
        if path == "/api/summary":
            return self._send(200, summary())
        if path.startswith("/api/district/"):
            name = urllib.parse.unquote(path.rsplit("/", 1)[1])
            d = _state["districts"].get(name)
            return self._send(200, d | {"name": name}) if d else self._send(404, {"error": "unknown district"})
        if path == "/api/replay":
            month, lag = q.get("month", [""])[0], int(q.get("lag", ["2"])[0])
            if not re.fullmatch(r"\d{4}-\d{2}", month):
                return self._send(400, {"error": "month must be YYYY-MM"})
            return self._send(200, replay(month, lag))
        if path == "/api/weekly":
            w = load_weekly()
            return self._send(200, w) if w else self._send(404, {"error": "no weekly outlook yet"})
        if path == "/api/status":
            return self._send(200, {"data": _state["data"], "runs": _state.get("runs", []),
                                    "auth_required": bool(_configured_tokens())})
        if path == "/api/audit":
            if _configured_tokens():
                ok, meta, err = _check_auth(self.headers)
                if not ok:
                    return self._send(err[0], {"error": err[1], "auth_required": True})
                _, scoped = meta
            else:
                scoped = None
            district = scoped or q.get("district", [None])[0]
            with store.connect() as con:
                return self._send(200, {"entries": store.recent_audit(con, district=district)})
        if path == "/readme":                      # technical README for specialists, as plain text
            return self._send(200, (config.ROOT / "README.md").read_bytes(), "text/plain; charset=utf-8")
        if path == "/data/districts.geojson":
            return self._send(200, config.GEO_PATH.read_bytes(), TYPES[".geojson"])
        file = (WEB / ("index.html" if path in ("/", "") else urllib.parse.unquote(path).lstrip("/"))).resolve()
        root = WEB.resolve()
        if (file == root or root in file.parents) and file.is_file():   # stay inside web/ (built React app)
            return self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        if url.path not in ("/api/cases", "/api/weekly_cases"):
            return self._send(404, {"error": "not found"})
        ok, meta, err = _check_auth(self.headers)
        if not ok:
            return self._send(err[0], {"error": err[1], "auth_required": True})
        length = int(self.headers.get("Content-Length") or 0)
        if length > 100_000:
            return self._send(413, {"error": "too large"})
        q = urllib.parse.parse_qs(url.query)
        confirm = self.headers.get("X-Confirm-Outlier") == "1" or q.get("confirm", ["0"])[0] == "1"
        body = self.rfile.read(length).decode("utf-8", "replace")
        actor, scoped_district = meta
        remote = self.client_address[0] if self.client_address else "unknown"
        if url.path == "/api/weekly_cases":
            return self._weekly_cases(body, actor=actor, scoped_district=scoped_district,
                                      confirm=confirm, remote=remote)
        rows, errors = parse_counts(body)
        if errors or not rows:
            return self._send(400, {"error": "; ".join(errors) or "no rows"})
        for month, district, cases in rows:
            if scoped_district and district != scoped_district:
                return self._send(403, {"error": f"token is scoped to {scoped_district}, not {district}"})
            perr = _plausibility_error(district, cases, confirm=confirm)
            if perr:
                return self._send(perr[0], {"error": perr[1], "requires_confirm": perr[0] == 422})
        with store.connect() as con:
            for month, district, cases in rows:
                prev = con.execute("SELECT cases FROM officer_counts WHERE month=? AND district=?",
                                   (month, district)).fetchone()
                store.log_audit(con, "/api/cases", district, month, cases,
                                prev["cases"] if prev else None, actor=actor, remote_addr=remote)
            store.upsert_officer(con, rows)
            store.log_run(con, "officer_counts", "ok", f"{len(rows)} rows ({actor})")
        rebuild()
        self._send(200, {"saved": len(rows)})

    def _weekly_cases(self, text, actor="local", scoped_district=None, confirm=False, remote="127.0.0.1"):
        rows, errors = [], []
        for n, line in enumerate(text.strip().splitlines(), 1):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) != 3:
                errors.append(f"line {n}: expected district,YYYY-MM-DD,cases"); continue
            district = next((d for d in config.DISTRICTS if d.lower() == parts[0].lower()), None)
            try:
                day = dt.date.fromisoformat(parts[1])
            except ValueError:
                day = None
            if not district:
                errors.append(f"line {n}: unknown district '{parts[0]}'")
            elif not day:
                errors.append(f"line {n}: date must be YYYY-MM-DD")
            elif not parts[2].isdigit():
                errors.append(f"line {n}: cases must be a whole number")
            elif scoped_district and district != scoped_district:
                return self._send(403, {"error": f"token is scoped to {scoped_district}, not {district}"})
            else:
                cases = int(parts[2])
                perr = _plausibility_error(district, cases, confirm=confirm)
                if perr:
                    return self._send(perr[0], {"error": perr[1], "requires_confirm": perr[0] == 422})
                rows.append((day.isoformat(), district, cases, store.now()))
        if errors or not rows:
            return self._send(400, {"error": "; ".join(errors) or "no rows"})
        with store.connect() as con:
            con.execute(weekly.OFFICER_SCHEMA)
            for end_date, district, cases, _ in rows:
                prev = con.execute("SELECT cases FROM officer_weekly WHERE end_date=? AND district=?",
                                   (end_date, district)).fetchone()
                store.log_audit(con, "/api/weekly_cases", district, end_date, cases,
                                prev["cases"] if prev else None, actor=actor, remote_addr=remote)
            con.executemany("INSERT OR REPLACE INTO officer_weekly VALUES (?,?,?,?)", rows)
        rebuild_weekly()
        self._send(200, {"saved": len(rows)})

    def log_message(self, fmt, *args):
        pass


def serve(port=8000, host=None):
    host = host or os.environ.get("LW_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost", "::1") and not _configured_tokens():
        raise RuntimeError("Refusing to bind non-loopback host without LW_OFFICER_TOKEN or LW_OFFICER_TOKENS set")
    load_state()
    load_weekly()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"LeptoWatch running at http://{host}:{port}")
    httpd.serve_forever()
