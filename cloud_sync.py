"""Se ejecuta en GitHub Actions: sincroniza Myfxbook, cifra los datos y genera la web."""
import base64, json, os, sys, tempfile
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

import myfxbook_sync as m

ROOT = Path(__file__).resolve().parent
ENC, SITE = ROOT / "data.enc", ROOT / "_site"


def key(salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=310000)
    return kdf.derive(os.environ["DASH_KEY"].encode())


def encrypt(obj):
    salt, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(key(salt)).encrypt(iv, json.dumps(obj).encode(), None)
    return base64.b64encode(salt + iv + data).decode()


def decrypt(text):
    raw = base64.b64decode(text)
    return json.loads(AESGCM(key(raw[:16])).decrypt(raw[16:28], raw[28:], None))


def signature(p):
    st = {k: v for k, v in p["store"].items() if k not in ("last_sync", "version")}
    return [p["account_id"], st, p["backfill"]]


def main():
    missing = [n for n in ("MFX_EMAIL", "MFX_PASSWORD", "DASH_KEY") if not os.environ.get(n)]
    if missing:
        sys.exit("Faltan secretos: " + ", ".join(missing))
    old = decrypt(ENC.read_text()) if ENC.exists() else None
    m.DATA = Path(tempfile.mkdtemp())   # las credenciales nunca se escriben en el repositorio
    m.CFG.clear()
    m.CFG.update(email=os.environ["MFX_EMAIL"], password=os.environ["MFX_PASSWORD"],
                 account_id=os.environ.get("MFX_ACCOUNT") or (old or {}).get("account_id"))
    if old:
        m.save(f"store_{old['account_id']}.json", old["store"])
    m.sync()
    if m.CFG.get("session"):
        try:
            m.call("logout", session=m.CFG["session"])
        except Exception:
            pass
    if m.STATUS["error"]:
        sys.exit("No se pudo sincronizar: " + m.STATUS["error"])
    new = {"account_id": m.CFG["account_id"], "store": m.store(), "backfill": os.environ.get("MFX_BACKFILL", "")}
    stale = old and datetime.now() - datetime.strptime(old["store"]["last_sync"], "%Y-%m-%d %H:%M") > timedelta(hours=20)
    if not old or stale or signature(old) != signature(new):
        ENC.write_text(encrypt(new))

    SITE.mkdir(exist_ok=True)
    html = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    html = html.replace("<head>", "<head><script>window.claude={use:async()=>null}</script>", 1)
    html = html.replace("</body>", '<script src="cloud.js"></script></body>')
    (SITE / "index.html").write_text(html, encoding="utf-8")
    for name in ("cloud.js", "data.enc"):
        (SITE / name).write_bytes((ROOT / name).read_bytes())


if __name__ == "__main__":
    main()
