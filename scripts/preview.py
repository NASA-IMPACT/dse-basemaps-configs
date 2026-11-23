# /// script
# requires-python = ">=3.11"
# ///
"""Serve the styles on localhost and reload the map whenever a style part changes.

The preview builds each style the same way build.py does, minus the validator,
so a change shows up within a second of saving the file.  Nothing is sent to
Mapbox except the tile, font and tileset requests the map itself makes.
"""
import argparse
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import build
from common import ROOT, Fail, env, load_json

WATCHED = ("styles.json", "bases/*.json", "shared/*.json", "overrides/*.json")
GL_JS = "https://api.mapbox.com/mapbox-gl-js/v3.9.0"


def public_token():
    value = env("MAPBOX_PUBLIC_TOKEN")
    if not value:
        fallback = env("MAPBOX_TOKEN")
        value = fallback if fallback and fallback.startswith("pk.") else None
    if not value:
        raise Fail("set MAPBOX_PUBLIC_TOKEN (a pk. token from the teamimpact account) in the environment or in .env")
    if not value.startswith("pk."):
        raise Fail("MAPBOX_PUBLIC_TOKEN must be a public token (pk.…); the map cannot use secret tokens")
    return value


def version():
    files = sorted(p for pattern in WATCHED for p in ROOT.glob(pattern))
    return f"{len(files)}-{max((p.stat().st_mtime_ns for p in files), default=0)}"


PAGE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Basemap preview</title>
<link rel="stylesheet" href="__GL_JS__/mapbox-gl.css">
<script src="__GL_JS__/mapbox-gl.js"></script>
<style>
  html, body, #map { margin: 0; height: 100%; }
  #bar { position: absolute; top: 10px; left: 10px; z-index: 1; display: flex; gap: 8px; align-items: center;
         background: #fff; padding: 6px 10px; border-radius: 4px; font: 13px system-ui, sans-serif;
         box-shadow: 0 1px 4px rgba(0, 0, 0, .3); }
  #status { color: #555; }
  #error { display: none; position: absolute; left: 10px; right: 10px; bottom: 36px; z-index: 1; max-height: 40%;
           overflow: auto; background: #b00020; color: #fff; padding: 8px 10px; border-radius: 4px;
           font: 12px ui-monospace, monospace; white-space: pre-wrap; }
</style>
</head>
<body>
<div id="bar"><select id="style"></select><span id="status"></span></div>
<div id="error"></div>
<div id="map"></div>
<script>
mapboxgl.accessToken = __TOKEN__;
const select = document.getElementById("style");
const status = document.getElementById("status");
const errorBox = document.getElementById("error");
let map = null;

function showError(message) {
  errorBox.textContent = message;
  errorBox.style.display = "block";
}

async function show() {
  const name = select.value;
  const url = new URL(location);
  url.searchParams.set("style", name);
  history.replaceState(null, "", url);
  status.textContent = "building…";
  try {
    const r = await fetch(`/style/${encodeURIComponent(name)}.json`);
    const text = await r.text();
    if (!r.ok) throw new Error(text);
    const style = JSON.parse(text);
    errorBox.style.display = "none";
    if (map) {
      map.setStyle(style, { diff: false });
    } else {
      map = new mapboxgl.Map({ container: "map", style, hash: true });
      map.addControl(new mapboxgl.NavigationControl());
      map.on("error", (e) => showError((e.error && e.error.message) || String(e)));
    }
    status.textContent = `${name} · built ${new Date().toLocaleTimeString()}`;
  } catch (e) {
    showError(e.message);
    status.textContent = `${name} · build failed, showing the last good build`;
  }
}

async function main() {
  const names = await (await fetch("/styles")).json();
  for (const name of names) select.add(new Option(name, name));
  const wanted = new URL(location).searchParams.get("style");
  if (names.includes(wanted)) select.value = wanted;
  select.addEventListener("change", show);
  await show();
  let seen = await (await fetch("/version")).text();
  setInterval(async () => {
    try {
      const now = await (await fetch("/version")).text();
      if (now !== seen) { seen = now; show(); }
    } catch (e) { status.textContent = "preview server stopped"; }
  }, 1000);
}
main();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    page = b""

    def do_GET(self):
        path = unquote(self.path.split("?", 1)[0])
        try:
            if path == "/":
                self.reply(200, "text/html; charset=utf-8", self.page)
            elif path == "/version":
                self.reply(200, "text/plain", version())
            elif path == "/styles":
                self.reply(200, "application/json", json.dumps(list(load_json(ROOT / "styles.json"))))
            elif path.startswith("/style/") and path.endswith(".json"):
                self.reply(200, "application/json", build.assemble(path[len("/style/"):-len(".json")]))
            else:
                self.reply(404, "text/plain", "not found")
        except Fail as e:
            self.reply(422, "text/plain", str(e))
        except Exception as e:
            self.reply(500, "text/plain", f"unexpected error: {type(e).__name__}: {e}")

    def reply(self, code, content_type, body):
        body = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description="Preview the styles locally; the map reloads when a style part changes.")
    parser.add_argument("style", nargs="?", help="style to open first (default: the first in styles.json)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-open", action="store_true", help="do not open a browser")
    args = parser.parse_args()

    try:
        token = public_token()
        names = list(load_json(ROOT / "styles.json"))
        if args.style and args.style not in names:
            raise Fail(f"no style {args.style} in styles.json")
    except Fail as e:
        print(f"preview: {e}", file=sys.stderr)
        sys.exit(1)

    Handler.page = PAGE.replace("__GL_JS__", GL_JS).replace("__TOKEN__", json.dumps(token)).encode("utf-8")
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        print(f"preview: cannot listen on port {args.port} ({e.strerror}); try --port", file=sys.stderr)
        sys.exit(1)
    url = f"http://127.0.0.1:{args.port}/" + (f"?style={args.style}" if args.style else "")
    print(f"previewing at {url}")
    print("edit styles.json, bases/, shared/ or overrides/ and the map reloads; Ctrl+C to stop")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
