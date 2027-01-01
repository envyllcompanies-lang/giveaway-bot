"""Enter due giveaways with a headless browser. Skips anything with a CAPTCHA."""
import json
import os
import random
import re
import time
from datetime import date

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

from .store import is_due, load_state, log_entry, save_state, today

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

CAPTCHA_SRC = re.compile(r"recaptcha/api2/(anchor|bframe)|recaptcha/enterprise/(anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha|geetest|captcha-delivery", re.I)
CAPTCHA_SEL = ".g-recaptcha:not([data-size='invisible']), .h-captcha, .cf-turnstile, iframe[title*='captcha' i], #challenge-form, [class*='captcha' i] input, input[name*='captcha' i]:not([type=hidden]), input[id*='captcha' i]:not([type=hidden])"
SENSITIVE = re.compile(r"social security|\bssn\b|credit card|card number|\bcvv\b|\bcvc\b|expiration date|bank account|routing number|driver'?s license|mother'?s maiden|\bpin\b", re.I)
RULES = re.compile(r"\brules\b|no purchase necessary|terms and conditions|terms & conditions|terms of (use|service)|\bterms\b", re.I)
RULES_HREF_JS = "() => [...document.querySelectorAll('a[href]')].some(a => /rules|terms|amoe/i.test(a.href + ' ' + (a.innerText||'')))"
PAY_TO_ENTER = re.compile(r"buy (tickets|entries)|purchase (tickets|entries)|pay to enter|entry fee|donate to enter", re.I)
SUCCESS = re.compile(
    r"thank(s| you) for (entering|your entry|participating|signing up)|you('|’)?re (now )?entered|you('|’)?ve been entered|"
    r"you have been entered|entry (has been )?(received|submitted|confirmed|complete)|successfully (entered|submitted)|"
    r"good luck|come back tomorrow|see you tomorrow|enter again tomorrow|already entered|you('|’)?re in!|you are in!|"
    r"entry confirmed|thanks for your entry|we('|’)?ve received your entry|entry (was )?successful|you have \d+ entr|your entries|"
    r"check your (e-?mail|inbox)|confirm your e-?mail|thank you!|thanks!|you('|’)?re all set|submission (received|successful)",
    re.I,
)
ALREADY = re.compile(r"already entered|already been entered|come back tomorrow|one entry per", re.I)
OPEN_FORM = re.compile(r"^\s*(enter( now| here| to win| today| the (sweepstakes|giveaway|contest|drawing))?|click (here )?to enter|get started|start( now)?|begin|let'?s go|play( now)?|enter (sweepstakes|giveaway|contest)|sign up to (enter|win)|register( now| to win)?|join( now)?|i want to win|win now|continue|next)\s*[!»>→.]*\s*$", re.I)
COOKIE_REJECT = re.compile(r"^\s*(reject( all)?|decline( all)?|deny( all)?|only (necessary|essential|required)|necessary only|essential only|use necessary cookies only|refuse( all)?|do not accept)\s*$", re.I)
COOKIE_CLOSE = re.compile(r"^\s*(close|dismiss|no,? thanks|not now|maybe later|x|×|✕)\s*$", re.I)
AGE_YES = re.compile(r"^\s*(yes|i am( over)? (18|21)\+?|i'?m (over )?(18|21)|i am of legal age|enter site|confirm( age)?|yes,? i am)\s*$", re.I)
AGE_GATE = re.compile(r"(are you|must be) (at least |over )?(18|21)|legal (drinking )?age|age verification|verify your age", re.I)
SUBMIT_TEXT = re.compile(r"enter|submit|continue|next|play|win|sign ?up|register|go|done|send|claim|i'?m in", re.I)
LOGIN_WALL = re.compile(r"log ?in with facebook|sign in with google|continue with facebook|create (an )?account|password", re.I)

COLLECT_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const labelOf = el => {
    let t = '';
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t += l.innerText; }
    const pl = el.closest('label'); if (pl) t += ' ' + pl.innerText;
    const lb = el.getAttribute('aria-labelledby'); if (lb) lb.split(' ').forEach(i => { const n = document.getElementById(i); if (n) t += ' ' + n.innerText; });
    if (!t.trim()) { const p = el.parentElement; if (p && p.querySelectorAll('input,select,textarea').length === 1) t = (p.innerText || '').slice(0, 120); }
    return t.replace(/\s+/g, ' ').trim().slice(0, 200);
  };
  const out = []; let i = 0;
  document.querySelectorAll('input, select, textarea').forEach(el => {
    const type = (el.type || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'search'].includes(type)) return;
    const visible = vis(el) || ((type === 'checkbox' || type === 'radio') && el.closest('label') && vis(el.closest('label')));
    if (!visible) return;
    const idx = 'f' + (i++); el.setAttribute('data-sw', idx);
    const form = el.form || el.closest('form, [role=form], .form, [class*=form i]');
    if (form && !form.getAttribute('data-swf')) { window.__swg = (window.__swg || 0) + 1; form.setAttribute('data-swf', 'g' + window.__swg); }
    out.push({ idx, tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '',
      ac: el.autocomplete || '', ph: el.placeholder || '', aria: el.getAttribute('aria-label') || '',
      label: labelOf(el), required: el.required || el.getAttribute('aria-required') === 'true' || /\*/.test(labelOf(el)),
      value: el.value || '', checked: !!el.checked, group: form ? form.getAttribute('data-swf') : 'page',
      options: el.tagName === 'SELECT' ? Array.from(el.options).map(o => [o.value, o.text.trim()]) : [] });
  });
  const buttons = []; let j = 0;
  document.querySelectorAll('button, input[type=submit], input[type=image], [role=button], a').forEach(b => {
    if (!vis(b)) return;
    if (b.tagName === 'A' && !b.matches('[role=button], .btn, .button, [class*=enter i], [class*=btn i], [class*=cta i]')) {
      const t = (b.innerText || '').trim();
      if (t.length > 30 || !/enter|start|play|win|get started|submit|continue/i.test(t)) return;
    }
    const idx = 'b' + (j++); b.setAttribute('data-swb', idx);
    const form = b.form || b.closest('form, [role=form], .form, [class*=form i]');
    buttons.push({ idx, text: (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().slice(0, 60),
      type: (b.type || '').toLowerCase(), group: form ? form.getAttribute('data-swf') : 'page' });
  });
  return { fields: out, buttons, text: (document.body ? document.body.innerText : '').slice(0, 6000) };
}
"""


def profile_from_env():
    p = {k: os.environ.get("SWEEPS_" + k.upper(), "").strip() for k in
         ("first", "last", "email", "phone", "address", "address2", "city", "state", "zip", "dob", "gender")}
    missing = [k for k in ("first", "last", "email", "address", "city", "state", "zip", "dob") if not p[k]]
    if missing:
        raise SystemExit(f"Missing profile secrets: {', '.join('SWEEPS_' + m.upper() for m in missing)}")
    p["state"] = p["state"].upper()
    p["state_name"] = US_STATES.get(p["state"], p["state"])
    p["phone_digits"] = re.sub(r"\D", "", p["phone"])[-10:]
    d = date.fromisoformat(p["dob"])
    p["dob_date"] = d
    t = date.today()
    p["age"] = str(t.year - d.year - ((t.month, t.day) < (d.month, d.day)))
    return p


def classify_field(f):
    """Return the profile key a field wants, or None."""
    t = " ".join([f["name"], f["id"], f["ac"], f["ph"], f["aria"], f["label"]]).lower()
    t = re.sub(r"[_\-\[\].]", " ", t)
    typ = f["type"]
    if typ in ("checkbox", "radio"):
        return typ
    if typ == "file":
        return "file"
    if typ == "password":
        return "password"
    if typ == "email" or re.search(r"e ?mail", t):
        return "email"
    if re.search(r"\b(birth|dob|bday|birthday)\b|date of birth", t) or f["ac"].startswith("bday"):
        if re.search(r"month|\bmm\b", t) or f["ac"] == "bday-month":
            return "dob_month"
        if re.search(r"\bday\b|\bdd\b", t) or f["ac"] == "bday-day":
            return "dob_day"
        if re.search(r"year|yyyy|\byy\b", t) or f["ac"] == "bday-year":
            return "dob_year"
        return "dob"
    if re.search(r"\b(month|mm)\b", t) and f["tag"] == "select":
        return "dob_month"
    if re.search(r"\b(year|yyyy)\b", t) and f["tag"] == "select":
        return "dob_year"
    if re.search(r"\b(day|dd)\b", t) and f["tag"] == "select":
        return "dob_day"
    if re.search(r"first|fname|given", t):
        return "first"
    if re.search(r"last|lname|surname|family", t):
        return "last"
    if typ == "tel" or re.search(r"phone|mobile|cell|tel\b", t):
        return "phone"
    if re.search(r"address ?2|address line 2|addr2|\bapt\b|\bsuite\b|\bunit\b", t):
        return "address2"
    if re.search(r"address|street|addr", t):
        return "address"
    if re.search(r"city|town", t):
        return "city"
    if re.search(r"\bstate\b|province|region", t):
        return "state"
    if re.search(r"zip|postal", t):
        return "zip"
    if re.search(r"country", t):
        return "country"
    if re.search(r"\bage\b", t):
        return "age"
    if re.search(r"gender|\bsex\b", t):
        return "gender"
    if re.search(r"full name|your name|\bname\b", t):
        return "name"
    if f["tag"] == "textarea":
        return "textarea"
    return None


def value_for(key, p, f):
    d = p["dob_date"]
    if key == "dob":
        return d.isoformat() if f["type"] == "date" else d.strftime("%m/%d/%Y")
    return {
        "email": p["email"], "first": p["first"], "last": p["last"], "name": f"{p['first']} {p['last']}",
        "phone": p["phone_digits"], "address": p["address"], "address2": p["address2"], "city": p["city"],
        "state": p["state"], "zip": p["zip"], "age": p["age"], "country": "United States",
        "dob_month": str(d.month), "dob_day": str(d.day), "dob_year": str(d.year), "gender": p["gender"],
    }.get(key)


def pick_option(options, key, p):
    d = p["dob_date"]
    wants = {
        "state": [p["state"], p["state_name"]],
        "country": ["US", "USA", "United States", "United States of America", "U.S."],
        "dob_month": [str(d.month), f"{d.month:02d}", d.strftime("%B"), d.strftime("%b")],
        "dob_day": [str(d.day), f"{d.day:02d}"],
        "dob_year": [str(d.year)],
        "gender": [p["gender"]] if p["gender"] else ["Prefer not to say", "Prefer not to answer", "Decline to state"],
    }.get(key, [])
    for w in wants:
        for val, text in options:
            if w and (val.strip().lower() == w.lower() or text.strip().lower() == w.lower()):
                return val
    return None


CHECK_YES = re.compile(r"agree|accept|rules|terms|eligib|18|legal age|certify|confirm|acknowledge|i am a (legal )?resident|resident of the u", re.I)
CHECK_MARKETING = re.compile(r"newsletter|marketing|offers|promotion|updates|subscribe|sms|text message|partners|special offers", re.I)


def scan(page):
    frames = []
    for fr in page.frames:
        try:
            frames.append((fr, fr.evaluate(COLLECT_JS)))
        except Exception:  # noqa: BLE001  detached / cross-origin hiccups
            continue
    return frames


def has_captcha(page):
    for fr in page.frames:
        if CAPTCHA_SRC.search(fr.url or ""):
            return True
        try:
            if fr.locator(CAPTCHA_SEL).count():
                return True
        except Exception:  # noqa: BLE001
            pass
    try:
        if re.search(r"verify you are human|are you a robot|checking your browser", page.inner_text("body", timeout=2000), re.I):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def page_text(page):
    out = []
    for fr in page.frames:
        try:
            out.append(fr.inner_text("body", timeout=2000))
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(out)


def best_group(frames, need_email=True):
    """Pick the form that looks most like the entry form (first step must have an email field)."""
    best = None
    for fr, data in frames:
        groups = {}
        for f in data["fields"]:
            f["key"] = classify_field(f)
            groups.setdefault(f["group"], []).append(f)
        for g, fields in groups.items():
            keys = {f["key"] for f in fields}
            if need_email and "email" not in keys:
                continue
            if not need_email and not (keys - {None, "checkbox", "radio", "textarea"}):
                continue
            btns = [b for b in data["buttons"] if b["group"] == g] or [b for b in data["buttons"] if SUBMIT_TEXT.search(b["text"])]
            score = len(keys - {None, "checkbox", "radio"}) * 2
            score += 3 if any(re.search(r"enter|win|submit", b["text"], re.I) for b in btns) else 0
            newsletter = (btns and all(re.search(r"subscribe|newsletter|join", b["text"], re.I) for b in btns)) or \
                any(re.search(r"newsletter|subscribe", f["ph"] + f["label"], re.I) for f in fields if f["key"] == "email")
            score -= 6 if newsletter else 0
            if best is None or score > best[0]:
                best = (score, fr, fields, btns, newsletter)
    return best


def fill_group(fr, fields, p):
    """Fill one form. Returns None if done, or a reason string if it needs a human."""
    for f in fields:
        if SENSITIVE.search(" ".join([f["name"], f["id"], f["ph"], f["aria"], f["label"]])):
            return "UNSAFE asks for sensitive info"
    radios_required = {}
    for f in fields:
        key = f["key"]
        loc = fr.locator(f'[data-sw="{f["idx"]}"]')
        try:
            if key in ("file", "password"):
                if f["required"] or key == "password":
                    return f"needs {key}"
                continue
            if key is None and f["tag"] == "select" and f["required"]:
                # unknown required dropdown (e.g. "How did you hear about us?"): pick the first real option
                opts = [v for v, t in f["options"] if v.strip() and not re.search(r"select|choose|--|please", t, re.I)]
                if not opts:
                    return f"can't pick option for {(f['label'] or f['name'])[:40]}"
                loc.select_option(opts[0], timeout=4000)
                continue
            if key == "textarea" or key is None:
                if f["required"] and not f["value"]:
                    return f"unknown required field: {(f['label'] or f['name'])[:40]}"
                continue
            if key == "checkbox":
                lab = f["label"] + " " + f["name"]
                if f["checked"]:
                    continue
                if CHECK_YES.search(lab) and not CHECK_MARKETING.search(lab) or f["required"]:
                    loc.check(force=True, timeout=4000)
                continue
            if key == "radio":
                if f["required"]:
                    radios_required.setdefault(f["name"], []).append(f)
                continue
            if f["tag"] == "select":
                val = pick_option(f["options"], key, p)
                if val is None:
                    if f["required"] or key in ("state", "dob_month", "dob_day", "dob_year"):
                        return f"can't pick {key} option"
                    continue
                loc.select_option(val, timeout=4000)
                continue
            val = value_for(key, p, f)
            if not val:
                if f["required"]:
                    return f"no value for required {key}"
                continue
            if key == "phone":
                # match the format the field shows (e.g. 201-555-0123 or (201) 555-0123)
                d = p["phone_digits"]
                ph = f["ph"]
                if re.search(r"\d{3}-\d{3}-\d{4}", ph):
                    val = f"{d[:3]}-{d[3:6]}-{d[6:]}"
                elif re.search(r"\(\d{3}\)", ph):
                    val = f"({d[:3]}) {d[3:6]}-{d[6:]}"
            loc.fill("", timeout=4000)
            loc.type(val, delay=random.randint(25, 70), timeout=8000)
            try:
                if not loc.input_value(timeout=2000).strip():
                    loc.fill(val, timeout=4000)  # some widgets swallow typed keys
            except PWTimeout:
                pass
        except PWTimeout:
            if f["required"]:
                return f"couldn't fill {key}"
    for name, opts in radios_required.items():
        # simple required choice: prefer a neutral answer (No / Prefer not), else the first option
        if any(o["checked"] for o in opts):
            continue
        pick = next((o for o in opts if re.search(r"\bno\b|prefer not|none|not sure|other", o["label"], re.I)), opts[0])
        if SENSITIVE.search(" ".join(o["label"] for o in opts)):
            return "UNSAFE asks for sensitive info"
        try:
            fr.locator(f'[data-sw="{pick["idx"]}"]').check(force=True, timeout=4000)
        except PWTimeout:
            return "required multiple-choice question"
    return None


def click_submit(fr, btns):
    order = sorted(btns, key=lambda b: (not re.search(r"enter|submit", b["text"], re.I), b["type"] != "submit"))
    for b in order:
        if re.search(r"rules|privacy|terms|cancel|close|back|subscribe only|facebook|google", b["text"], re.I):
            continue
        try:
            fr.locator(f'[data-swb="{b["idx"]}"]').click(timeout=5000)
            return True
        except PWTimeout:
            continue
    try:  # fall back to pressing Enter in the email box
        fr.locator('[data-sw]').last.press("Enter", timeout=3000)
        return True
    except Exception:  # noqa: BLE001
        return False


AMOE_LINK = re.compile(r"amoe|free (online )?(method of )?entry|alternat(e|ive) (method of )?entry|enter (for free|without (a )?purchase)|no purchase (necessary )?entry|free entry form", re.I)


WIDGET_HOSTS = re.compile(r"viralsweep|woobox|shortstack|sweepwidget|wishpond|rafflecreator|kingsumo|upviral|easypromos|votigo|secondstreet|aptivada|promosimple|giveawaytools|socialman", re.I)


def try_widget_frame(page):
    """If the entry form lives in an embedded giveaway widget that didn't render, open the widget directly."""
    try:
        srcs = page.evaluate("() => [...document.querySelectorAll('iframe[src], iframe[data-src]')].map(f => f.src || f.dataset.src)")
    except Exception:  # noqa: BLE001
        return False
    for src in srcs:
        if src and src.startswith("http") and WIDGET_HOSTS.search(src):
            try:
                page.goto(src, timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(3000)
                return True
            except Exception:  # noqa: BLE001
                return False
    return False


def try_amoe_link(page):
    """Creator giveaways often hide a free online entry form behind an 'AMOE' / 'Free entry' link."""
    for fr in page.frames:
        try:
            links = fr.evaluate("""() => [...document.querySelectorAll('a[href]')].map(a => [(a.innerText||'').trim().slice(0,80), a.href])""")
        except Exception:  # noqa: BLE001
            continue
        for text, href in links:
            if href.startswith("http") and (AMOE_LINK.search(text) or re.search(r"amoe|free-?entry", href, re.I)) and not href.lower().endswith(".pdf"):
                try:
                    page.goto(href, timeout=30000, wait_until="domcontentloaded")
                    page.wait_for_timeout(2500)
                    return True
                except Exception:  # noqa: BLE001
                    return False
    return False


def clear_overlays(page):
    """Click through cookie banners (privacy-first), simple age gates and popups. Never touches CAPTCHAs."""
    acted = False
    for fr in page.frames:
        try:
            btns = fr.evaluate("""() => [...document.querySelectorAll('button, [role=button], a, input[type=button], input[type=submit]')]
              .filter(b => { const r = b.getBoundingClientRect(); return r.width > 2 && r.height > 2; })
              .map((b, i) => { b.setAttribute('data-swo', 'o' + i); return ['o' + i, (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().slice(0, 40)]; })""")
            body = fr.inner_text("body", timeout=2000)[:3000]
        except Exception:  # noqa: BLE001
            continue
        def click(idx):
            try:
                fr.locator(f'[data-swo="{idx}"]').click(timeout=3000)
                page.wait_for_timeout(800)
                return True
            except Exception:  # noqa: BLE001
                return False
        if re.search(r"cookie|privacy|consent", body, re.I):
            for idx, t in btns:
                if COOKIE_REJECT.match(t) and click(idx):
                    acted = True
                    break
        if AGE_GATE.search(body):
            for idx, t in btns:
                if AGE_YES.match(t) and click(idx):
                    acted = True
                    break
        for idx, t in btns:
            if COOKIE_CLOSE.match(t) and re.search(r"modal|popup|dialog|newsletter|subscribe", body, re.I):
                if click(idx):
                    acted = True
                    break
    return acted


def scroll_through(page):
    """Scroll to the bottom and back so lazy-loaded forms and embeds appear."""
    try:
        for _ in range(4):
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(500)
        page.evaluate("window.scrollTo(0, 0)")
    except Exception:  # noqa: BLE001
        pass


def try_open_form(page):
    for fr, data in scan(page):
        for b in data["buttons"]:
            if OPEN_FORM.match(b["text"] or ""):
                try:
                    fr.locator(f'[data-swb="{b["idx"]}"]').click(timeout=5000)
                    page.wait_for_timeout(2500)
                    return True
                except PWTimeout:
                    pass
    return False


def enter_one(page, sweep, p, cfg):
    """Returns (result, detail). result: entered | captcha | manual | failed | ended | untrusted."""
    widget_tried = False
    try:
        page.goto(sweep["entry_url"], timeout=cfg["page_timeout_ms"], wait_until="domcontentloaded")
    except PWTimeout:
        return "failed", "page timeout"
    except Exception as e:  # noqa: BLE001
        return "failed", f"load error: {str(e)[:80]}"
    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except PWTimeout:
        pass
    clear_overlays(page)
    scroll_through(page)

    text = page_text(page)
    if re.search(r"(sweepstakes|giveaway|promotion|contest) (has )?(ended|closed|is over)|no longer accepting entries|entry period has ended|(sweepstakes|giveaway|contest|promotion)s? (are|is) (now )?over|has (now )?ended|winners? (has|have) been (selected|announced|chosen)", text, re.I):
        return "ended", "sponsor says it has ended"
    if ALREADY.search(text) and not best_group(scan(page)):
        return "entered", "already entered today"

    opens = 0
    refilled = False
    amoe_tried = False
    submitted = False
    blocked = re.compile(r"access denied|forbidden|request (was )?blocked|unusual traffic|not available in your (region|country)", re.I)
    if len(re.sub(r"\s+", "", text)) < 30 or (blocked.search(text) and len(text) < 600):
        page.wait_for_timeout(5000)
        if try_widget_frame(page):
            widget_tried = True
        text = page_text(page)
        if len(re.sub(r"\s+", "", text)) < 30 or (blocked.search(text) and len(text) < 600):
            return "failed", f"page blank or blocked [{page.title()[:40]}]"
    has_rules = bool(RULES.search(text))
    if not has_rules:
        for fr in page.frames:
            try:
                if fr.evaluate(RULES_HREF_JS):
                    has_rules = True
                    break
            except Exception:  # noqa: BLE001
                pass
    if not has_rules:
        return "untrusted", "no official rules on page"
    if PAY_TO_ENTER.search(text) and not re.search(r"no purchase necessary|free (method of )?entry|amoe", text, re.I):
        return "untrusted", "pay to enter"
    for step in range(8):
        if has_captcha(page):
            return "captcha", "CAPTCHA on page"
        frames = scan(page)
        group = best_group(frames, need_email=(step == 0))
        if group and group[4] and opens < 2:
            opens += 1
            if try_open_form(page):
                clear_overlays(page)
                continue
        if group and group[4] and step > 0:
            group = None
        if not group and step == 0 and opens == 0:
            page.wait_for_timeout(4000)
            group = best_group(scan(page), need_email=True)
        if not group:
            if opens < 2 and try_open_form(page):
                opens += 1
                clear_overlays(page)
                continue
            if step <= 2 and not widget_tried:
                widget_tried = True
                if try_widget_frame(page):
                    continue
            if step <= 2 and not amoe_tried:
                amoe_tried = True
                if try_amoe_link(page):
                    continue
            if step > 0 and SUCCESS.search(page_text(page)):
                return "entered", "confirmation shown"
            if LOGIN_WALL.search(page_text(page)):
                return "manual", "needs login or account"
            if step == 0:
                snippet = re.sub(r"\s+", " ", page_text(page))[:90]
                return "failed", f"no entry form found [{page.title()[:40]}] {snippet}"
            if submitted and not re.search(r"error|invalid|required|try again|not eligible", page_text(page), re.I):
                return "entered", "form accepted (no confirmation text)"
            return "failed", "form gone, no confirmation"
        _, fr, fields, btns, _ = group
        problem = fill_group(fr, fields, p)
        if problem and problem.startswith("UNSAFE"):
            return "untrusted", problem
        if problem:
            return "manual", problem
        page.wait_for_timeout(random.randint(600, 1500))
        before = page.url
        if not click_submit(fr, btns):
            return "failed", "no submit button"
        submitted = True
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except PWTimeout:
            pass
        page.wait_for_timeout(2500)
        if has_captcha(page):
            return "captcha", "CAPTCHA appeared on submit"
        after = page_text(page)
        if SUCCESS.search(after):
            return "entered", "confirmation shown"
        # still the same form with an error showing -> failed
        again = best_group(scan(page), need_email=False)
        if again and again[2] and page.url == before and not refilled:
            empty = [f for f in again[2] if f["key"] not in (None, "checkbox", "radio") and not f["value"]]
            if empty:
                refilled = True
                continue  # new or emptied fields showed up: fill them and submit again
        if again and again[2] and {f["key"] for f in again[2]} == {f["key"] for f in fields} and page.url == before:
            err = re.search(r"[^\n]*(required|invalid|error|please (enter|select|check)|not eligible|must be)[^\n]*", after, re.I)
            return "failed", f"form rejected: {err.group(0)[:80] if err else 'no confirmation'}"
        # otherwise loop: maybe step 2 of a multi-step form
    return "failed", "too many steps"


def run(cfg, log=print, only=None):
    p = profile_from_env()
    state = load_state()
    sweeps = state["sweeps"]
    due = [(sid, s) for sid, s in sweeps.items() if (only is None or sid in only) and is_due(s)]
    # cars and ending-soon first, then the rest
    rank = {"sports": 0, "cash": 1, "car": 2}
    due.sort(key=lambda x: (rank.get(x[1]["prize"], 3), x[1].get("end_date") or "9999"))
    due = due[: cfg["max_entries_per_run"]]
    log(f"[enter] {len(due)} giveaways due today")
    counts = {}
    chrome = os.environ.get("CHROME_PATH")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=chrome or None)
        for n, (sid, s) in enumerate(due):
            ctx = browser.new_context(locale="en-US", timezone_id="America/Denver", viewport={"width": 1280, "height": 900})
            page = ctx.new_page()
            try:
                result, detail = enter_one(page, s, p, cfg)
                if result == "failed" and re.search(r"no entry form|timeout|form gone|no submit|blank", detail):
                    # page-side problem: try once more with a fresh page and slower pacing
                    page.close()
                    page = ctx.new_page()
                    page.set_default_timeout(20000)
                    slow = dict(cfg, page_timeout_ms=60000)
                    r2, d2 = enter_one(page, s, p, slow)
                    if r2 != "failed" or d2 != detail:
                        result, detail = r2, f"{d2} (retry)"
            except Exception as e:  # noqa: BLE001
                result, detail = "failed", f"crash: {str(e)[:100]}"
            if result == "entered":
                s["last_entered"] = today()
                s["entries"] += 1
                s["failures"] = 0
                if s["frequency"] == "single":
                    s["status"] = "done"
            elif result == "captcha":
                s["status"] = "captcha"
            elif result == "manual":
                s["status"] = "manual"
            elif result == "ended":
                s["status"] = "ended"
            elif result == "untrusted":
                s["status"] = "untrusted"
            else:
                s["failures"] += 1
                if s["failures"] >= cfg["give_up_after_failures"]:
                    s["status"] = "broken"
            s["note"] = detail
            log_entry(sid, s, result, detail)
            counts[result] = counts.get(result, 0) + 1
            log(f"[enter] {result:8} {s['prize']:4} {s['title'][:60]}  ({detail})")
            if os.environ.get("SWEEPS_SHOTS"):
                os.makedirs("shots", exist_ok=True)
                try:
                    page.screenshot(path=f"shots/{n:03d}-{result}.png")
                except Exception:  # noqa: BLE001
                    pass
            ctx.close()
            save_state(state)
            if n < len(due) - 1:
                time.sleep(random.uniform(*cfg["delay_between_entries_s"]))
        browser.close()
    save_state(state)
    log(f"[enter] done: {counts}")
    return counts


if __name__ == "__main__":
    run(json.load(open("config.json")))
