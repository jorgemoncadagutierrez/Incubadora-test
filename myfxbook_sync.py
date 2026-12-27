#!/usr/bin/env python3
"""Sincroniza Myfxbook y sirve el panel en http://localhost:8765 (solo librería estándar)."""
import collections, json, os, threading, time, urllib.parse, urllib.request, webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
API = os.environ.get("MFX_API", "https://www.myfxbook.com/api")
PORT = int(os.environ.get("PORT", "8765"))
MINUTES = max(5, int(os.environ.get("MINUTES", "15")))
LOCK = threading.RLock()      # archivos y memoria
SYNC = threading.Lock()       # una sincronización cada vez
STATUS = {"error": None, "busy": False, "accounts": []}


def load(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(name, obj):
    with LOCK:
        tmp = DATA / (name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        tmp.replace(DATA / name)


CFG = load("config.json", {})


def empty_store():
    return {"history": [], "open": [], "account": None, "daily": [], "magic": {},
            "opened": {}, "gaps": [], "version": 0, "last_sync": None}


def store():
    return load(f"store_{CFG.get('account_id')}.json", empty_store())


class MFXError(Exception):
    pass


def call(method, **params):
    parts = []
    for k, v in params.items():
        v = str(v)
        # el session de Myfxbook puede venir ya codificado: no codificarlo dos veces
        parts.append(f"{k}={v if k == 'session' and '%' in v else urllib.parse.quote(v, safe='')}")
    req = urllib.request.Request(f"{API}/{method}.json?{'&'.join(parts)}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        j = json.loads(r.read().decode("utf-8"))
    if j.get("error"):
        raise MFXError(j.get("message") or "Error de Myfxbook")
    return j


def login():
    CFG["session"] = call("login", email=CFG["email"], password=CFG["password"])["session"]
    save("config.json", CFG)


def authed(method, **params):
    if not CFG.get("session"):
        login()
    try:
        return call(method, session=CFG["session"], **params)
    except MFXError as e:
        if "session" not in str(e).lower():
            raise
        login()   # sesión caducada o cambio de IP
        return call(method, session=CFG["session"], **params)


def trade_key(t):
    return "|".join(str(t.get(k, "")) for k in ("openTime", "closeTime", "symbol", "action", "openPrice", "profit", "comment"))


def open_key(t):
    return f"{t.get('openTime')}|{t.get('symbol')}|{t.get('openPrice')}"


def stamp(s):
    return datetime.strptime(s, "%m/%d/%Y %H:%M")


def merge(st, batch):
    """Añade las operaciones nuevas sin borrar ninguna. Respeta filas idénticas."""
    trades = [t for t in batch if str(t.get("action", "")).lower().startswith(("buy", "sell")) and t.get("closeTime")]
    have, seen, new = collections.Counter(map(trade_key, st["history"])), collections.Counter(), []
    for t in trades:
        k = trade_key(t)
        seen[k] += 1
        if seen[k] > have[k]:
            new.append(t)
    if st["history"] and trades and len(new) == len(trades):
        newest_old = max((t["closeTime"] for t in st["history"]), key=stamp)
        oldest_new = min((t["closeTime"] for t in trades), key=stamp)
        if stamp(oldest_new) > stamp(newest_old):
            st["gaps"].append({"from": newest_old, "to": oldest_new})
    st["history"].extend(new)
    for t in st["history"]:
        if "magic" not in t and open_key(t) in st["opened"]:
            t["magic"] = st["opened"][open_key(t)]


def flatten(x):
    return [i for y in x for i in flatten(y)] if isinstance(x, list) else [x]


def sync():
    if not (CFG.get("email") and CFG.get("password")):
        return
    with SYNC:
        STATUS["busy"] = True
        try:
            accounts = authed("get-my-accounts")["accounts"]
            STATUS["accounts"] = [{"id": a["id"], "name": a["name"]} for a in accounts]
            if not accounts:
                raise MFXError("No hay cuentas en este usuario")
            acc = next((a for a in accounts if str(a["id"]) == str(CFG.get("account_id"))), accounts[0])
            CFG["account_id"] = str(acc["id"])
            save("config.json", CFG)
            history = authed("get-history", id=acc["id"]).get("history", [])
            opened = authed("get-open-trades", id=acc["id"]).get("openTrades", [])
            st = store()
            before = json.dumps([st["history"], st["open"], st["account"], st["daily"]], sort_keys=True)
            for t in opened:
                if t.get("magic") not in (None, ""):
                    st["opened"][open_key(t)] = t["magic"]
                    if t.get("comment"):
                        st["magic"][str(t["magic"])] = t["comment"]
            merge(st, history)
            st["open"], st["account"] = opened, acc
            try:
                first = acc.get("firstTradeDate")
                start = stamp(first).strftime("%Y-%m-%d") if first else "2000-01-01"
                st["daily"] = flatten(authed("get-data-daily", id=acc["id"], start=start, end=date.today().isoformat()).get("dataDaily", []))
            except Exception as e:
                print("Aviso: sin datos diarios:", e)
            if json.dumps([st["history"], st["open"], st["account"], st["daily"]], sort_keys=True) != before:
                st["version"] += 1
            st["last_sync"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            save(f"store_{CFG['account_id']}.json", st)
            STATUS["error"] = None
            print(st["last_sync"], "sincronizado:", len(st["history"]), "operaciones guardadas")
        except Exception as e:
            STATUS["error"] = str(e)
            print("Error de sincronización:", e)
        finally:
            STATUS["busy"] = False


def loop():
    while True:
        sync()
        time.sleep(MINUTES * 60)


def public_data():
    d = store()
    d.pop("opened", None)
    d.update(STATUS, account_id=CFG.get("account_id"), email=CFG.get("email", ""), minutes=MINUTES)
    return d


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, kind="application/json", code=200):
        if not isinstance(body, (str, bytes)):
            body = json.dumps(body, ensure_ascii=False)
        body = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get("Host", "").split(":")[0] in ("localhost", "127.0.0.1")

    def do_GET(self):
        if not self.local():
            return self.send({}, code=403)
        if self.path == "/":
            html = (HERE / "dashboard.html").read_text(encoding="utf-8")
            html = html.replace("<head>", "<head><script>window.claude={use:async()=>null}</script>", 1)
            html = html.replace("</body>", '<script src="/bridge.js"></script></body>')
            return self.send(html, "text/html")
        if self.path == "/bridge.js":
            return self.send((HERE / "bridge.js").read_bytes(), "text/javascript")
        if self.path == "/api/data":
            return self.send(public_data())
        if self.path == "/api/state":
            return self.send(load("state.json", {}))
        self.send({}, code=404)

    def do_POST(self):
        # la cabecera X-FW impide que otras webs abiertas en el navegador envíen órdenes
        if not self.local() or self.headers.get("X-FW") != "1":
            return self.send({}, code=403)
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/state":
            save("state.json", body)
            return self.send({"ok": True})
        if self.path == "/api/connect":
            if body.get("email") and body.get("password"):
                CFG.update(email=body["email"], password=body["password"])
                CFG.pop("session", None)
            if body.get("account_id"):
                CFG["account_id"] = str(body["account_id"])
            save("config.json", CFG)
        elif self.path != "/api/sync":
            return self.send({}, code=404)
        sync()
        self.send(public_data())


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=loop, daemon=True).start()
    url = f"http://localhost:{PORT}"
    print("Panel en", url, "- deja esta ventana abierta. Ctrl+C para salir.")
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    server.serve_forever()
