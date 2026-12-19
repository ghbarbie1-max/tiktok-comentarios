"""
Extractor de comentarios de TikTok (página local).

Uso:
  1. Crea una cuenta gratis en https://apify.com y copia tu token
     (Settings > API & Integrations > Personal API token).
  2. Ejecuta:   python tiktok_comentarios.py
     (en Windows puede ser: py tiktok_comentarios.py)
  3. Se abre una página en tu navegador. Pega tu token (una sola vez),
     pega el link del video y descarga el CSV.

No necesita instalar nada extra, solo Python 3.8 o superior.
"""
import csv
import io
import json
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

PORT = 8765
ACTOR = "clockworks~tiktok-comments-scraper"

PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Comentarios de TikTok</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:40px auto;padding:0 16px;color:#222}
h1{font-size:1.4rem} label{display:block;margin-top:16px;font-weight:600}
input{width:100%;padding:10px;font-size:1rem;box-sizing:border-box;margin-top:6px}
button{margin-top:20px;padding:12px 18px;font-size:1rem;cursor:pointer}
.msg{margin-top:20px;padding:12px;background:#fee;border-radius:8px}
small{color:#666}
</style></head><body>
<h1>Extraer comentarios de TikTok</h1>
%MSG%
<form method="post" onsubmit="document.getElementById('b').disabled=true;document.getElementById('b').innerText='Trabajando... puede tardar varios minutos';localStorage.setItem('tk',this.token.value)">
<label>Token de Apify</label>
<input name="token" id="token" type="password" required>
<small>Solo se guarda en tu navegador.</small>
<label>Link del video de TikTok</label>
<input name="url" type="url" placeholder="https://www.tiktok.com/@usuario/video/123..." required>
<label>Máximo de comentarios</label>
<input name="max" type="number" value="10000" min="1">
<button id="b" type="submit">Descargar comentarios (CSV)</button>
</form>
<script>document.getElementById('token').value=localStorage.getItem('tk')||''</script>
</body></html>"""


def _api(method, path, token, body=None):
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(
        f"https://api.apify.com/v2/{path}{sep}token={token}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_comments(token, url, maximo):
    run = _api(
        "POST",
        f"acts/{ACTOR}/runs",
        token,
        {"postURLs": [url], "commentsPerPost": maximo, "maxRepliesPerComment": 0},
    )["data"]
    run_id, dataset = run["id"], run["defaultDatasetId"]
    while True:
        time.sleep(5)
        status = _api("GET", f"actor-runs/{run_id}", token)["data"]["status"]
        if status == "SUCCEEDED":
            break
        if status in ("FAILED", "ABORTED", "TIMED-OUT"):
            raise RuntimeError(f"Apify terminó con estado {status}")
    return _api("GET", f"datasets/{dataset}/items?format=json&clean=true", token)


def to_csv(rows):
    keys = []
    for row in rows:
        for k in row:
            if k not in keys:
                keys.append(k)
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=keys, extrasaction="ignore")
    w.writeheader()
    for row in rows:
        w.writerow(
            {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
             for k, v in row.items()}
        )
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # BOM para que Excel lea acentos


class Handler(BaseHTTPRequestHandler):
    def _html(self, msg=""):
        html = PAGE.replace("%MSG%", f'<div class="msg">{msg}</div>' if msg else "")
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._html()

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        form = parse_qs(self.rfile.read(size).decode("utf-8"))
        token = form.get("token", [""])[0].strip()
        url = form.get("url", [""])[0].strip()
        try:
            maximo = int(form.get("max", ["10000"])[0])
        except ValueError:
            maximo = 10000
        try:
            rows = fetch_comments(token, url, maximo)
            if not rows:
                return self._html("No se encontraron comentarios (¿el video es público?).")
            data = to_csv(rows)
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header(
                "Content-Disposition", 'attachment; filename="comentarios_tiktok.csv"'
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except urllib.error.HTTPError as e:
            self._html(f"Error de Apify ({e.code}). Revisa tu token y tu saldo gratuito.")
        except Exception as e:
            self._html(f"Error: {e}")


if __name__ == "__main__":
    import os
    en_servidor = "PORT" in os.environ
    host = "0.0.0.0" if en_servidor else "127.0.0.1"
    port = int(os.environ.get("PORT", PORT))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Servidor activo en el puerto {port}")
    if not en_servidor:
        threading.Timer(1, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    server.serve_forever()
