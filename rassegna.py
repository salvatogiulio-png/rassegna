import os, re, json, html, hashlib, datetime as dt
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT = os.environ["TELEGRAM_CHAT_ID"]
ORA = 7  # ora italiana di invio
STATE = "state.json"
BASE = "https://news.google.com/rss"
LOC = "hl=it&gl=IT&ceid=IT:it"
UA = {"User-Agent": "rassegna-personale/1.0"}

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()

def tg(method, **params):
    data = urllib.parse.urlencode(params).encode()
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    with urllib.request.urlopen(url, data, timeout=30) as r:
        return json.load(r)["result"]

def send(text, buttons=None):
    extra = {"reply_markup": json.dumps({"inline_keyboard": [buttons]})} if buttons else {}
    tg("sendMessage", chat_id=CHAT, text=text, parse_mode="HTML",
       disable_web_page_preview="true", **extra)

def feed(url, n):
    items = ET.fromstring(get(url)).findall("./channel/item")[:n]
    return [(i.findtext("title"), i.findtext("link")) for i in items]

def search(q, n):
    return feed(f"{BASE}/search?q={urllib.parse.quote(q)}&{LOC}", n)

def link(title, url):
    return f'<a href="{html.escape(url)}">{html.escape(title)}</a>'

def key(text):
    return hashlib.md5(text.encode()).hexdigest()[:10]

def keywords(title):
    title = title.rsplit(" - ", 1)[0]
    words = [w for w in re.findall(r"\w+", title) if len(w) > 3]
    return " ".join(words[:4]) or title

def follow(s, query):
    if any(f["q"] == query for f in s["follow"]):
        return
    seen = [key(t) for t, _ in search(query, 20)]
    s["follow"].append({"q": query, "seen": seen})
    send(f"⭐ Seguo: {html.escape(query)}")

def commands(s):
    for u in tg("getUpdates", offset=s["offset"], timeout=0):
        s["offset"] = u["update_id"] + 1
        cb, msg = u.get("callback_query"), u.get("message")
        if cb and str(cb["message"]["chat"]["id"]) == CHAT:
            title = s["items"].get(cb["data"])
            if title:
                follow(s, keywords(title))
        elif msg and str(msg["chat"]["id"]) == CHAT:
            cmd, _, arg = msg.get("text", "").partition(" ")
            if cmd == "/segui" and arg.strip():
                follow(s, arg.strip())
            elif cmd == "/lista":
                rows = [f"{i}. {html.escape(f['q'])}" for i, f in enumerate(s["follow"], 1)]
                send("\n".join(rows) or "Non segui nulla.")
            elif cmd == "/stop" and arg.strip().isdigit():
                i = int(arg) - 1
                if 0 <= i < len(s["follow"]):
                    send(f"Rimosso: {html.escape(s['follow'].pop(i)['q'])}")

def section(s, name, items):
    if not items:
        send(f"<b>{name}</b>\nNessuna notizia trovata.")
        return
    rows, buttons = [], []
    for i, (title, url) in enumerate(items, 1):
        k = key(title)
        s["items"][k] = title
        rows.append(f"{i}. {link(title, url)}")
        buttons.append({"text": f"⭐ Segui {i}", "callback_data": k})
    send(f"<b>{name}</b>\n" + "\n\n".join(rows), buttons)

def history(today):
    mesi = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
    day = "1º" if today.day == 1 else str(today.day)
    page = f"{day} {mesi[today.month - 1]}"
    q = urllib.parse.urlencode({"action": "query", "prop": "extracts", "explaintext": 1,
                                "titles": page, "format": "json"})
    text = next(iter(json.loads(get(f"https://it.wikipedia.org/w/api.php?{q}"))
                     ["query"]["pages"].values()))["extract"]
    part = re.split(r"\n== ", text.split("== Eventi ==", 1)[1])[0]
    events = [l.strip() for l in part.splitlines() if re.match(r"\s*\d{1,4}\s*[–-]", l)]
    return f"{page}, {events[today.year % len(events)]}"

def digest(s, today):
    s["items"] = dict(list(s["items"].items())[-100:])
    send(f"☀️ <b>Rassegna del {today:%d/%m/%Y}</b>")
    sections = [
        ("📚 Fumetti", lambda: search("fumetti nuove uscite when:7d", 4)),
        ("🏎️ Formula 1", lambda: search('"Formula 1" when:2d', 2)),
        ("🇮🇹 Italia", lambda: feed(f"{BASE}/headlines/section/topic/NATION?{LOC}", 2)),
        ("🌍 Mondo", lambda: feed(f"{BASE}/headlines/section/topic/WORLD?{LOC}", 2)),
    ]
    for name, load in sections:
        try:
            section(s, name, load())
        except Exception as e:
            print(name, e)
            send(f"{name}: non disponibile oggi.")
    try:
        send(f"📜 <b>Accadde oggi</b>\n{html.escape(history(today))}")
    except Exception as e:
        print("storia", e)
    for f in s["follow"]:
        try:
            new = [(t, u) for t, u in search(f["q"], 20) if key(t) not in f["seen"]][:3]
            if new:
                send(f"⭐ <b>{html.escape(f['q'])}</b>\n" + "\n\n".join(link(t, u) for t, u in new))
                f["seen"] = (f["seen"] + [key(t) for t, _ in new])[-200:]
        except Exception as e:
            print(f["q"], e)

def main():
    try:
        with open(STATE) as fh:
            s = json.load(fh)
    except FileNotFoundError:
        s = {"offset": 0, "items": {}, "follow": [], "last": ""}
    now = dt.datetime.now(ZoneInfo("Europe/Rome"))
    try:
        commands(s)
        forced = os.environ.get("FORZA") == "true"
        if forced or (now.hour >= ORA and s["last"] != str(now.date())):
            digest(s, now.date())
            s["last"] = str(now.date())
    finally:
        with open(STATE, "w") as fh:
            json.dump(s, fh, ensure_ascii=False)

if __name__ == "__main__":
    main()
