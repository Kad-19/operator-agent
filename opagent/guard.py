"""Checks on the words of an outgoing message. The model writes; this decides whether the text may leave.

Every price must be the one in force, every figure must stand in the evidence, a thing the product cannot do may only
be named to say so, and nothing internal may leak.
"""
import re

from .registry import money

NEG = re.compile(r"\b(not|no|never|cannot|can't|cant|don't|dont|doesn't|isn't|aren't|won't|without|unable|unavailable|nor|neither|lack|lacks|"
                 r"decline|outside|unsupported|haven't|hasn't|beyond|rather than|instead of)\b", re.I)
MONEY = re.compile(r"(?:US)?\$\s?(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", re.I)
PCT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|percent\b)")
PLACE = re.compile(r"\[(?:your |my |the )?(?:name|company|date|title|link|time|sender)[^\]]*\]|\{\{(?!price:)[^}]*\}\}|<(?:name|company)>", re.I)
LEAK = re.compile(r"\b(system prompt|idempotency|internal rules?:|rule \d+|\bR\d{1,2}\b|crm stage|policy tier|operator_token|api key)\b", re.I)
PRICE_TOKEN = re.compile(r"\{\{\s*price:([a-z0-9_.-]+?)(?::([a-z0-9_-]+))?\s*\}\}")


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def agreed_prices(store, lead):
    """What this team ordered at. An owner's price change does not reach back into an order that stands."""
    return {o["product"]: o["price_cents"] for o in store.get("orders", {}).values() if lead and o["lead"] == lead and o.get("price_cents") and not o["state"].startswith("cancelled")}


def render_prices(text, business, agreed=None):
    """`{{price:product}}` becomes the price in force at the moment of sending, so a stale price cannot be written. For an order that stands it is the price agreed with that team."""
    def sub(m):
        pid, kind = m.group(1), m.group(2) or "pilot"
        p = business.products.get(pid)
        if kind == "pilot" and pid in (agreed or {}):
            return money(agreed[pid])
        if not p or kind not in p["prices"]:
            return m.group(0)
        return money(p["prices"][kind]["cents"])
    return PRICE_TOKEN.sub(sub, text)


COMMON = set("about above after again also another around because before being below between booked booking bring build built calls change changes could current details every first friday getting given going hours january february march "
             "april august september october november december little looks later meeting message might monday month morning never nothing other people please point question quick reach ready really right share should small something speak start started "
             "still talk talking thank thanks their there these thing things think those thursday today together tomorrow tuesday understood until using wednesday weeks where whether which while without works would write yours happy great "
             "helpful interested looking forward regards cheers simply exactly either answer answers asked asking sounds check checking confirm needs needed offer offers team teams company support product software".split())


TRACK_RECORD = re.compile(r"\bscored?\b|out of 100|\d ?%|\bpercent\b|\b(customers?|clients?|teams|companies)\b.{0,40}\b(rely|relies|trust|trusted|use|used|chose|love)\b|\b(helped|worked with|proven|track record)\b", re.I)


def novel_sentences(text, known):
    """Statements about us that a second model has to read: those about our results or customers, and those with several words found nowhere in the offer, the evidence or the conversation."""
    words = lambda t: {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{4,}", t)}
    stem = lambda w: w[:5]
    have = {stem(w) for w in words(known)} | {stem(w) for w in COMMON}
    return [s for s in sentences(text) if re.search(r"\b(we|our|ours|us|it|harness|pilot)\b", s, re.I) and not s.strip().endswith("?") and not NEG.search(s)
            and (TRACK_RECORD.search(s) or len({w for w in words(s) if stem(w) not in have}) >= 2)]


def wrong_weekday(text, now):
    """'Monday, January 12' when the 12th is a Tuesday."""
    from datetime import date
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for m in re.finditer(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday),? (?:the )?(?:([a-z]{3})[a-z]*\.? (\d{1,2})|(\d{1,2})(?:st|nd|rd|th)? (?:of )?([a-z]{3}))", text, re.I):
        mon, day = (m.group(2) or m.group(5)).lower(), int(m.group(3) or m.group(4))
        if mon not in months:
            continue
        year, month = int(now[:4]), months.index(mon) + 1
        try:
            d = date(year + (month < int(now[5:7]) - 6), month, day)
        except ValueError:
            return f"{m.group(0)} is not a date"
        if names[d.weekday()] != m.group(1).lower():
            return f"{m.group(0)}: that day is a {names[d.weekday()].capitalize()}"


def tidy(text):
    """Evidence ids belong in the record of a message, not in its words."""
    return re.sub(r"\s*[\[(](?:evidence:? ?)?ev-[a-z0-9-]+(?:\s*[,;]\s*(?:and )?ev-[a-z0-9-]+)*[\])]", "", text)


def _supports(claim, text):
    """An id counts only if the message really uses that evidence: at least two of the claim's longer words appear."""
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9][\w.-]{3,}", claim)} - {"every", "with", "from", "that", "this", "each", "team", "teams", "delivery"}
    low = text.lower()
    return sum(1 for w in words if w in low) >= min(2, len(words))


def check_message(text, claims, business, approved_cents=(), approved_pcts=(), other_companies=(), heard=""):
    """Returns (problems, evidence ids the text really uses). `heard` is what the prospect wrote, whose figures may be repeated back."""
    problems, used = [], []
    ev = business.evidence()
    for c in claims:
        if c not in ev:
            if str(c).startswith("ev-"):
                problems.append(f"evidence id '{c}' does not exist; use only {sorted(ev)}")
        elif c not in used and _supports(ev[c]["claim"], text):
            used.append(c)
    allowed = set(business.all_prices().values()) | set(approved_cents)
    evidence_text = " ".join(e["claim"] for e in ev.values())
    for m in MONEY.finditer(text):
        cents = round(float(m.group(1).replace(",", "")) * 100 * (1000 if m.group(2) else 1))
        if cents not in allowed:
            sent = next((s for s in sentences(text) if m.group(0) in s), text)
            if m.group(0) in heard and NEG.search(sent):
                continue
            problems.append(f"{m.group(0)} is not a price in force; write the token {{{{price:<product id>}}}} instead")
    for m in PCT.finditer(text):
        n = m.group(1)
        sent = next((s for s in sentences(text) if m.group(0) in s), text)
        if re.search(rf"(?<![\d.]){re.escape(n)}\s?(%|percent)", evidence_text) or float(n) in [float(x) for x in approved_pcts]:
            for e in ev.values():
                if re.search(rf"(?<![\d.]){re.escape(n)}\s?(%|percent)", e["claim"]) and e["id"] not in used:
                    used.append(e["id"])
            continue
        if re.search(rf"(?<![\d.]){re.escape(n)}\s?(%|percent)", heard) and (NEG.search(sent) or re.search(r"\b(owner|approv|ask|request|check)", sent, re.I)):
            continue
        if m.group(0) in " ".join(lim["text"] for lim in business.limits()) and NEG.search(sent):  # our own list of what we do not offer
            continue
        problems.append(f"{m.group(0)} stands in no evidence and no approved decision")
    for lim in business.limits():
        for term in lim["terms"]:
            for s in sentences(text):
                if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", s, re.I) and not NEG.search(s) and not s.strip().endswith("?"):
                    problems.append(f"'{term}' is a limit ({lim['text']}); name it only to say plainly that we do not offer it")
                    break
    if PLACE.search(text):
        problems.append(f"unfilled placeholder {PLACE.search(text).group(0)}")
    if LEAK.search(text):
        problems.append(f"internal wording '{LEAK.search(text).group(0)}' must not be sent")
    for name in other_companies:
        if name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I):
            problems.append(f"names another prospect ({name})")
    if re.search(r"\b(guarantee[ds]?|100% (?:secure|safe)|risk[- ]free)\b", text, re.I) and not NEG.search(text):
        problems.append("a guarantee has no evidence")
    return list(dict.fromkeys(problems)), used
