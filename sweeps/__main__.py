"""python -m sweeps [find|enter|all|report]"""
import json
import os
import sys

from . import enter, finder
from .store import DATA, load_state, today


def report():
    st = load_state()
    s = st["sweeps"].values()
    by = {}
    for sw in s:
        by.setdefault(sw["status"], []).append(sw)
    lines = [f"# Giveaway bot report ({today()})", ""]
    from datetime import date
    last = st.get("last_new_find")
    if last and (date.fromisoformat(today()) - date.fromisoformat(last)).days >= 2:
        lines += [f"**Warning: no new giveaways found since {last}. The search may be stuck; check the [finder] skipped line in the run log.**", ""]
    lines.append("| Status | Count |\n|---|---|")
    for k in ("active", "done", "manual", "captcha", "untrusted", "broken", "ended", "skipped"):
        lines.append(f"| {k} | {len(by.get(k, []))} |")
    total = sum(sw["entries"] for sw in s)
    lines += ["", f"Total entries submitted: **{total}**", ""]
    cars = sorted([sw for sw in s if sw["prize"] in ("car", "sports") and sw["status"] in ("active", "done")], key=lambda x: x.get("end_date") or "9999")
    if cars:
        lines += ["## Car giveaways you're in", ""]
        lines += [f"- [{c['title']}]({c['entry_url']}) ({c['frequency']}, ends {c.get('end_date') or '?'}, {c['entries']} entries)" for c in cars]
        lines.append("")
    manual = by.get("manual", []) + by.get("captcha", [])
    manual = sorted([m for m in manual if (m.get("end_date") or "9999") >= today()], key=lambda x: (x["prize"] != "car", x.get("end_date") or "9999"))
    if manual:
        lines += ["## Worth entering by hand (bot can't)", ""]
        lines += [f"- [{m['title']}]({m['entry_url']}) - {m['prize']}, {m['status']}: {m['note']}" for m in manual[:40]]
    fails = [sw for sw in s if sw["status"] in ("active", "broken") and sw.get("failures")]
    if fails:
        lines += ["", "## Failing right now (bot will retry)", ""]
        lines += [f"- {f['title'][:70]} | {f['entry_url']} | {f['failures']}x | {f['note'][:160]}" for f in fails[:40]]
    out = "\n".join(lines) + "\n"
    with open(os.path.join(DATA, "REPORT.md"), "w") as f:
        f.write(out)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a") as f:
            f.write(out)
    print(out)


def main():
    cfg = json.load(open("config.json"))
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("find", "all"):
        finder.run(cfg)
    if cmd in ("enter", "all"):
        enter.run(cfg)
    report()


if __name__ == "__main__":
    main()
