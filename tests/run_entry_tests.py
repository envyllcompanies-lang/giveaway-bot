"""Run the entry bot against local test pages and check each result."""
import functools
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp()
os.environ["SWEEPS_DATA"] = TMP
os.environ.update({
    "SWEEPS_FIRST": "Test", "SWEEPS_LAST": "Person", "SWEEPS_EMAIL": "test@example.com",
    "SWEEPS_PHONE": "(303) 555-0100", "SWEEPS_ADDRESS": "1 Main St", "SWEEPS_CITY": "Denver",
    "SWEEPS_STATE": "CO", "SWEEPS_ZIP": "80202", "SWEEPS_DOB": "1990-05-14",
    "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
})
os.environ.setdefault("CHROME_PATH", "/usr/bin/google-chrome")

from sweeps import enter, store  # noqa: E402

SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE)
handler.log_message = lambda *a: None
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()

EXPECT = {
    "simple": "entered", "reveal": "entered", "iframe": "entered", "multistep": "entered",
    "captcha": "captcha", "upload": "manual", "essay": "manual", "ended": "ended", "reject": "failed",
    "norules": "untrusted", "unsafe": "untrusted", "creator": "entered", "cookie": "entered", "agegate": "entered", "lazy": "entered", "silent": "entered", "radio": "entered", "widget": "entered", "progressive": "entered",
}
state = {"sweeps": {}, "seen_listings": {}}
for name in EXPECT:
    state["sweeps"][name] = {
        "title": name, "prize": "cash", "entry_url": f"http://127.0.0.1:8765/{name}.html", "listing_url": "",
        "frequency": "daily", "end_date": None, "status": "active", "found": store.today(),
        "last_entered": None, "entries": 0, "failures": 0, "note": "",
    }
store.save_state(state)
cfg = json.load(open(os.path.join(os.path.dirname(SITE), "..", "config.json")))
cfg["delay_between_entries_s"] = [0, 0]
cfg["give_up_after_failures"] = 1
enter.run(cfg)

final = store.load_state()["sweeps"]
got = {}
for line in open(os.path.join(TMP, "entries.csv")).read().splitlines()[1:]:
    parts = line.split(",")
    got[parts[3]] = parts[1]
bad = 0
for name, want in EXPECT.items():
    mark = "PASS" if got.get(name) == want else "FAIL"
    bad += mark == "FAIL"
    print(f"{mark}  {name:10} want {want:8} got {got.get(name)}  ({final[name]['note']})")
srv.shutdown()
shutil.rmtree(TMP)
sys.exit(1 if bad else 0)
