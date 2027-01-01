"""Find new giveaways from listing-site RSS feeds and resolve their real entry pages."""
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests
from bs4 import BeautifulSoup

from .store import load_state, save_state, today

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SESSION = requests.Session()
SESSION.headers["User-Agent"] = UA

# Links on listing pages that are never the sponsor's entry page
NOT_ENTRY_HOSTS = (
    "facebook.com", "twitter.com", "x.com", "instagram.com", "pinterest.com", "tiktok.com",
    "youtube.com", "linkedin.com", "reddit.com", "google.com", "amazon.com/dp", "amzn.to",
    "wordpress.org", "gravatar.com", "feedburner", "addtoany", "shareasale", "doubleclick",
    "sweetiessweeps.com", "online-sweepstakes.com", "contestgirl.com", "apple.com/app",
    "play.google.com", "mailchi.mp", "list-manage.com", "apps.apple.com", "itunes.apple.com",
    "walmart.com/ip", "target.com/p", "bit.ly/app",
)
# Bare homepages of big sites are never the entry page
BARE_HOME_BAD = ("amazon.com", "walmart.com", "target.com", "apple.com", "google.com", "facebook.com")
ENTER_TEXT = re.compile(r"(click here to enter|enter here|enter now|enter the|official entry|^website:?$|enter at)", re.I)

FREQ_PATTERNS = [
    ("daily", r"daily|once per day|1 per day|every day"),
    ("weekly", r"weekly|once per week|per week"),
    ("monthly", r"monthly|once per month|per month"),
    ("single", r"single entry|one entry|1 entry per person|one per person|single"),
]


def parse_frequency(text, default):
    t = (text or "").lower()
    for freq, pat in FREQ_PATTERNS:
        if re.search(pat, t):
            return freq
    return default


def parse_end_date(text):
    m = re.search(r"END DATE:?\s*([A-Za-z]+\.? \d{1,2},? \d{4})", text or "", re.I)
    if not m:
        m = re.search(r"\b(?:ends?|end date|deadline)\b[^A-Za-z0-9]{0,5}([A-Za-z]+\.? \d{1,2},? \d{4})", text or "", re.I)
    if not m:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", text or "")
        if m:
            mo, d, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
            try:
                return date(y, mo, d).isoformat()
            except ValueError:
                return None
        return None
    raw = m.group(1).replace(".", "").replace(",", "")
    for fmt in ("%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _hit(kw, t):
    if kw.startswith("\\$") or kw.startswith("\\b"):  # raw regex keyword
        return re.search(kw, t)
    return re.search(r"\b" + kw + (r"\b" if kw[-1].isalnum() else ""), t)


def classify(text, cfg):
    """Only direct cash, or cars, trucks and motorcycles (sports cars ranked highest)."""
    t = (text or "").lower()
    # listing-site category names say "cash" for gift cards too; don't let them count
    for cat in ("cash & gift cards", "cash &amp; gift cards", "cash and gift cards", "cash & prizes", "cars & cars related", "cars & vehicles"):
        t = t.replace(cat, " ")
    for kw in cfg["skip_keywords"]:
        if kw.lower() in t:
            return None, f"skip:{kw}"
    pk = cfg["prize_keywords"]
    not_vehicle = any(kw in t for kw in cfg.get("not_vehicle_keywords", []))
    if any(_hit(kw, t) for kw in pk["sports"]) and not not_vehicle:
        return "sports", None
    if any(_hit(kw, t) for kw in pk["car"]) and not not_vehicle:
        return "car", None
    if any(_hit(kw, t) for kw in pk["cash"]):
        # a $ amount next to wheels, parts, trips etc. is a prize value, not cash
        not_cash = any(kw in t for kw in cfg.get("not_cash_keywords", [])) or not_vehicle
        real_cash = re.search(r"\bcash\b|\bpaypal\b|\bvenmo\b|cash app|\bcheck for\b", t)
        if real_cash or not not_cash:
            return "cash", None
    if not_vehicle:
        return None, "skip:not a car, truck or motorcycle"
    return None, "skip:prize-type"


def trusted_url(url, cfg):
    host = urllib.parse.urlparse(url).netloc.lower()
    if any(host.endswith(t) for t in cfg.get("untrusted_tlds", [])):
        return False
    if any(w in host for w in cfg.get("untrusted_domain_words", [])):
        return False
    return url.startswith("https://") or url.startswith("http://")


def reclassify(state, cfg, log=print):
    """Re-check tracked giveaways against the current prize and trust rules."""
    n = 0
    for sw in state["sweeps"].values():
        if sw["status"] not in ("active", "broken") or sw.get("note") == "added by you":
            continue
        prize, why = classify(sw["title"], cfg)
        if sw["prize"] in ("car", "sports") and why == "skip:prize-type":
            prize = sw["prize"]  # found in a vehicle category; the title alone may not say "car"
        if not prize or not trusted_url(sw["entry_url"], cfg):
            sw["status"] = "skipped"
            sw["note"] = "not cash, a car, truck or motorcycle" if not prize else "untrusted site"
            n += 1
        else:
            sw["prize"] = prize
    if n:
        log(f"[finder] dropped {n} giveaways that don't fit the rules")


_PW = {}


def browser_html(url):
    """Load a listing page in a real (headless) browser, for pages whose links only appear after scripts run."""
    import os
    from playwright.sync_api import sync_playwright
    if "page" not in _PW:
        _PW["pw"] = sync_playwright().start()
        _PW["browser"] = _PW["pw"].chromium.launch(headless=True, executable_path=os.environ.get("CHROME_PATH") or None)
        _PW["page"] = _PW["browser"].new_page()
    page = _PW["page"]
    page.goto(url, timeout=30000, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:  # noqa: BLE001
        pass
    return page.content(), page.title()


def close_browser():
    try:
        if "browser" in _PW:
            _PW["browser"].close()
            _PW["pw"].stop()
    except Exception:  # noqa: BLE001
        pass
    _PW.clear()


def fetch(url, timeout=25):
    r = SESSION.get(url, timeout=timeout)
    r.raise_for_status()
    return r.text


def parse_rss(xml_text):
    items = []
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    for it in root.iter("item"):
        def g(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        cats = [c.text.strip() for c in it.findall("category") if c.text]
        desc = g("description")
        content = ""
        for child in it:
            if child.tag.endswith("encoded") and child.text:
                content = child.text
        try:
            pub = parsedate_to_datetime(g("pubDate")).date().isoformat() if g("pubDate") else None
        except (TypeError, ValueError):
            pub = None
        items.append({
            "pub": pub,
            "title": g("title"),
            "listing_url": g("link"),
            "categories": cats,
            "description": BeautifulSoup(desc, "html.parser").get_text(" ", strip=True),
            "content_html": content or desc,
        })
    return items


def find_entry_url(html, base_url):
    """Pick the sponsor's entry link out of a listing page (or its RSS content)."""
    soup = BeautifulSoup(html, "html.parser")
    body = soup.select_one("article, .entry-content, .post-content, main") or soup
    candidates = []
    own_host = urllib.parse.urlparse(base_url).netloc.lower()
    for a in body.find_all("a", href=True):
        href = urllib.parse.urljoin(base_url, a["href"].strip())
        if not href.startswith("http"):
            continue
        host = urllib.parse.urlparse(href).netloc.lower()
        if host == own_host or any(bad in href.lower() for bad in NOT_ENTRY_HOSTS) or not host:
            continue
        text = a.get_text(" ", strip=True)
        prev = a.find_previous(string=True)
        label = (prev or "").strip()[-20:]
        score = 0
        if ENTER_TEXT.search(text) or ENTER_TEXT.search(label):
            score += 10
        if re.search(r"rules|terms|privacy|policy", text + href, re.I):
            score -= 20
        candidates.append((score, href))
    def bare_bad(u):
        pu = urllib.parse.urlparse(u)
        host = pu.netloc.lower().removeprefix("www.")
        return host in BARE_HOME_BAD and pu.path.strip("/") == ""
    candidates = [c for c in candidates if not bare_bad(c[1])]
    if not candidates or max(c[0] for c in candidates) < 10:
        # the content block guess may be wrong (sidebars, related posts): look for an explicit enter link anywhere
        for a in soup.find_all("a", href=True):
            href = urllib.parse.urljoin(base_url, a["href"].strip())
            host = urllib.parse.urlparse(href).netloc.lower()
            if href.startswith("http") and host != own_host and not any(bad in href.lower() for bad in NOT_ENTRY_HOSTS) \
                    and ENTER_TEXT.search(a.get_text(" ", strip=True)):
                candidates.append((10, href))
    if not candidates:
        return None
    candidates.sort(key=lambda c: -c[0])
    best = candidates[0]
    return best[1] if best[0] >= 0 else None


def sweep_id(url):
    p = urllib.parse.urlparse(url)
    return (p.netloc.lower().removeprefix("www.") + p.path.rstrip("/")).lower()


def rules_hash(cfg):
    import hashlib
    keys = ("prize_keywords", "not_cash_keywords", "not_vehicle_keywords", "skip_keywords", "untrusted_domain_words", "untrusted_tlds", "max_listing_age_days")
    return hashlib.sha1(json.dumps({k: cfg.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:10]


def run(cfg, log=print):
    state = load_state()
    sweeps = state["sweeps"]
    # When the rules change, look at every listing again instead of trusting old "seen" marks
    h = rules_hash(cfg)
    if state.get("rules_hash") != h:
        state["seen_listings"] = {}
        state["rules_hash"] = h
        log("[finder] rules changed, re-checking all listings")
    reclassify(state, cfg, log)
    added = 0
    stats = {}
    for g in cfg.get("my_giveaways", []):
        sid = sweep_id(g["url"])
        if sid not in sweeps:
            sweeps[sid] = {
                "title": g.get("title") or sid, "prize": g.get("prize", "car"), "entry_url": g["url"],
                "listing_url": "", "frequency": g.get("frequency", "daily"), "end_date": g.get("end_date"),
                "status": "active", "found": today(), "last_entered": None, "entries": 0, "failures": 0, "note": "added by you",
            }
            added += 1
    for src in cfg["sources"]:
        for page in range(1, src.get("pages", 1) + 1):
            url = src["url"] + (f"?paged={page}" if page > 1 else "")
            try:
                items = parse_rss(fetch(url))
            except Exception as e:  # noqa: BLE001
                log(f"[finder] {src['name']} page {page}: {e}")
                break
            if not items:
                break
            log(f"[finder] {src['name']} page {page}: {len(items)} listings")
            for it in items:
                key = it["listing_url"]
                if not key or key in state["seen_listings"]:
                    continue
                state["seen_listings"][key] = today()
                max_age = cfg.get("max_listing_age_days", 60)
                if it["pub"] and it["pub"] < (date.fromisoformat(today()) - timedelta(days=max_age)).isoformat():
                    continue
                blob = " ".join([it["title"], it["description"], " ".join(it["categories"])])
                if re.search(r"\b(canada|canadian|uk|australia)\b", blob, re.I) and not re.search(r"\bUS\b|U\.S\.|United States", blob):
                    continue
                prize, why = classify(blob, cfg)
                if not prize and src.get("prize") == "car" and why == "skip:prize-type":
                    prize = "car"  # vehicle category feed; title may not say "car"
                if not prize:
                    stats[why] = stats.get(why, 0) + 1
                    continue
                entry = find_entry_url(it["content_html"], key)
                if not entry:
                    try:
                        time.sleep(1)
                        entry = find_entry_url(fetch(key), key)
                    except Exception as e:  # noqa: BLE001
                        log(f"[finder] listing fetch failed {key}: {e}")
                if not entry:
                    # plain fetch found nothing: load the listing in the real browser and look again
                    try:
                        html, title = browser_html(key)
                        entry = find_entry_url(html, key)
                        if not entry:
                            log(f"[finder] no entry link on listing [{title[:50]}] {key}")
                    except Exception as e:  # noqa: BLE001
                        log(f"[finder] browser load failed {key}: {str(e)[:80]}")
                if not entry:
                    stats["no entry link"] = stats.get("no entry link", 0) + 1
                    state["seen_listings"].pop(key, None)  # try again next run
                    continue
                if not trusted_url(entry, cfg):
                    stats["untrusted site"] = stats.get("untrusted site", 0) + 1
                    continue
                sid = sweep_id(entry)
                if sid in sweeps:
                    continue
                end = parse_end_date(it["description"])
                if end and end < today():
                    continue
                sweeps[sid] = {
                    "title": it["title"],
                    "prize": prize,
                    "entry_url": entry,
                    "listing_url": key,
                    "frequency": parse_frequency(blob, cfg["unknown_frequency"]),
                    "end_date": end,
                    "status": "active",
                    "found": today(),
                    "last_entered": None,
                    "entries": 0,
                    "failures": 0,
                    "note": "",
                }
                added += 1
                log(f"[finder] + {prize:4} {it['title'][:70]}")
    close_browser()
    if added:
        state["last_new_find"] = today()
    state.setdefault("last_new_find", today())
    save_state(state)
    if stats:
        log("[finder] skipped: " + ", ".join(f"{k} {v}" for k, v in sorted(stats.items(), key=lambda x: -x[1])[:12]))
    log(f"[finder] added {added} new giveaways, tracking {len(sweeps)}")
    return added


if __name__ == "__main__":
    run(json.load(open("config.json")))
