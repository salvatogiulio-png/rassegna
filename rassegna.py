import os, sys, re, json, html, hashlib, datetime as dt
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

def clean(text):
    text = " ".join(re.sub(r"<[^>]+>", " ", html.unescape(text or "")).split())
    return text if len(text) <= 220 else text[:220].rsplit(" ", 1)[0] + "…"

def feed(url, n):
    items = ET.fromstring(get(url)).findall("./channel/item")[:n]
    return [(i.findtext("title"), i.findtext("link"), clean(i.findtext("description")))
            for i in items]

def search(q, n):
    q = urllib.parse.quote(q)
    return feed(f"https://www.bing.com/news/search?q={q}&format=rss&setlang=it&cc=it", n)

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
    seen = [key(t) for t, _, _ in search(query, 20)]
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
            if cmd == "/start" and arg.startswith("f_") and arg[2:] in s["items"]:
                follow(s, keywords(s["items"][arg[2:]]))
            elif cmd == "/segui" and arg.strip():
                follow(s, arg.strip())
            elif cmd == "/lista":
                rows = [f"{i}. {html.escape(f['q'])}" for i, f in enumerate(s["follow"], 1)]
                send("\n".join(rows) or "Non segui nulla.")
            elif cmd == "/stop" and arg.strip().isdigit():
                i = int(arg) - 1
                if 0 <= i < len(s["follow"]):
                    send(f"Rimosso: {html.escape(s['follow'].pop(i)['q'])}")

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

CSS = """:root{--bg:#fff;--ink:#111;--mute:#6b6b6b;--line:#e8e8e8}
@media(prefers-color-scheme:dark){:root{--bg:#111;--ink:#eee;--mute:#999;--line:#2a2a2a}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,"Noto Color Emoji",sans-serif}
main{max-width:600px;margin:auto;padding:24px 20px}
h1{font-size:1.4rem;font-weight:600}
h2{font-size:.75rem;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--mute);margin:36px 0 0}
article{padding:14px 0;border-bottom:1px solid var(--line)}
article a{color:var(--ink);text-decoration:none;font-weight:600}
p{color:var(--mute);margin:4px 0;font-size:.92rem}
article a.f{color:var(--mute);font-size:.8rem;font-weight:400;text-decoration:underline}"""

def song(today):
    dates = " ".join(f'"{y}-{today:%m-%d}T00:00:00Z"^^xsd:dateTime'
                     for y in range(1955, today.year + 1)
                     if today.strftime("%m-%d") != "02-29" or y % 4 == 0)
    q = f"""SELECT ?l ?a ?d WHERE {{ VALUES ?d {{ {dates} }}
      ?s wdt:P577 ?d; wdt:P31 wd:Q134556; wikibase:sitelinks ?n; wdt:P175 ?p.
      ?s rdfs:label ?l FILTER(lang(?l) IN ("it","en","mul"))
      ?p rdfs:label ?a FILTER(lang(?a) IN ("it","en","mul")) }}
      ORDER BY DESC(?n) LIMIT 1"""
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    r = json.loads(get(url))["results"]["bindings"][0]
    title, artist = r["l"]["value"], r["a"]["value"]
    term = f"{artist} {title}"
    api = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"term": term, "country": "it", "entity": "song", "limit": 1})
    url, cover = "https://music.apple.com/it/search?term=" + urllib.parse.quote(term), ""
    try:
        res = json.loads(get(api))["results"]
        if res:
            url = res[0]["trackViewUrl"]
            img = res[0]["artworkUrl100"].replace("100x100", "600x600")
            cover = (f'<a href="{html.escape(url)}"><img src="{html.escape(img)}" alt="Copertina" '
                     'width="72" height="72" style="border-radius:6px;display:block;flex:none"></a>')
    except Exception as e:
        print("canzone apple", e)
    return (f'<article style="display:flex;gap:14px;align-items:center">{cover}'
            f'<div>{link(f"{artist} – {title}", url)}'
            f'<p>Uscita il {today:%d/%m}/{r["d"]["value"][:4]} · Apple Music</p></div></article>')

def card(s, bot, title, url, desc, button=True):
    out = f"<article>{link(title, url)}<p>{html.escape(desc)}</p>"
    if button:
        k = key(title)
        s["items"][k] = title
        out += f'<a class="f" href="https://t.me/{bot}?start=f_{k}">Segui</a>'
    return out + "</article>"

def comics():
    found = {}
    for q in ("DC Comics fumetti uscite", "Marvel fumetti uscite", "Panini Comics uscite"):
        new = [x for x in search(q, 10) if x[0] not in found]
        found.update({x[0]: x for x in new[:1]})
    return list(found.values())

def formula1():
    main = search("Formula 1", 2)
    titles = {x[0] for x in main}
    ferrari = [x for x in search("Ferrari Formula 1", 20)
               if "ferrari" in x[0].lower() and x[0] not in titles]
    return main + ferrari[:1]

CITTA = [("Maranello", 44.53, 10.87), ("Livorno", 43.55, 10.31)]

def weather(nome, lat, lon):
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "timezone": "Europe/Rome",
        "forecast_days": 1,
        "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max"})
    d = json.loads(get(f"https://api.open-meteo.com/v1/forecast?{q}"))["daily"]
    return (f"<p>{nome}: {d['temperature_2m_min'][0]:.0f}° / {d['temperature_2m_max'][0]:.0f}°, "
            f"pioggia {d['precipitation_probability_max'][0]}%</p>")

def next_race(today):
    for year in (today.year, today.year + 1):
        data = json.loads(get(f"https://api.jolpi.ca/ergast/f1/{year}.json"))
        for r in data["MRData"]["RaceTable"]["Races"]:
            if r["date"] < str(today):
                continue
            def when(x):
                if "time" not in x:
                    return f"{dt.date.fromisoformat(x['date']):%d/%m}"
                t = dt.datetime.fromisoformat(f"{x['date']}T{x['time'].replace('Z', '+00:00')}")
                return f"{t.astimezone(ZoneInfo('Europe/Rome')):%d/%m alle %H:%M}"
            days = (dt.date.fromisoformat(r["date"]) - today).days
            text = f"{r['raceName']}: gara {when(r)}"
            if days <= 6 and "Qualifying" in r:
                text += f", qualifiche {when(r['Qualifying'])}"
            left = "oggi" if days == 0 else f"tra {days} giorni"
            return f"<article>{html.escape(text)}<p>{left}</p></article>"
    return "<p>Calendario non ancora disponibile.</p>"

def digest(s, today):
    s["items"] = dict(list(s["items"].items())[-100:])
    bot = tg("getMe")["username"]
    page = []
    for citta in CITTA:
        try:
            page.append(weather(*citta))
        except Exception as e:
            print("meteo", e)
    try:
        page.append("<h2>Canzone del giorno</h2>" + song(today))
    except Exception as e:
        print("canzone", e)
    ansa = "https://www.ansa.it/sito/notizie"
    sections = [
        ("Fumetti", comics),
        ("Formula 1", formula1),
        ("🇮🇹 Italia", lambda: feed(f"{ansa}/cronaca/cronaca_rss.xml", 2)),
        ("🌍 Mondo", lambda: feed(f"{ansa}/mondo/mondo_rss.xml", 2)),
    ]
    for name, load in sections:
        page.append(f"<h2>{name}</h2>")
        if name == "Formula 1":
            try:
                page.append(next_race(today))
            except Exception as e:
                print("calendario", e)
        try:
            page += [card(s, bot, *item) for item in load()] or ["<p>Nessuna notizia.</p>"]
        except Exception as e:
            print(name, e)
            page.append("<p>Non disponibile oggi.</p>")
    try:
        page.append(f"<h2>Accadde oggi</h2><article>{html.escape(history(today))}</article>")
    except Exception as e:
        print("storia", e)
    if today.weekday() == 3:  # giovedì
        page.append('<h2>Uscite della settimana</h2><article>'
                    + link("Sito Panini Comics", "https://comics.panini.it") + "</article>")
        try:
            found = [x for x in search("Panini Comics Marvel DC uscite settimana", 20)
                     if "uscite" in x[0].lower()][:3]
            page += [card(s, bot, *x, button=False) for x in found]
        except Exception as e:
            print("uscite", e)
    for f in s["follow"]:
        try:
            new = [x for x in search(f["q"], 20) if key(x[0]) not in f["seen"]][:3]
            if new:
                page.append(f"<h2>Seguite · {html.escape(f['q'])}</h2>")
                page += [card(s, bot, *x, button=False) for x in new]
                f["seen"] = (f["seen"] + [key(x[0]) for x in new])[-200:]
        except Exception as e:
            print(f["q"], e)
    title = f"Rassegna del {today:%d/%m/%Y}"
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w", encoding="utf-8") as fh:
        fh.write(f'<!doctype html><html lang="it"><meta charset="utf-8">'
                 f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                 f'<title>{title}</title><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Color+Emoji&display=swap"><style>{CSS}</style><main><h1>{title}</h1>{"".join(page)}</main></html>')
    s["avvisa"] = str(today)

def greeting(day):
    d = dt.date.fromisoformat(day)
    giorni = "lunedì martedì mercoledì giovedì venerdì sabato domenica".split()
    mesi = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
    return f"☀️ Buongiorno, oggi è {giorni[d.weekday()]} {d.day} {mesi[d.month - 1]} {d.year}"

def notify(s):
    day = s.pop("avvisa", None)
    if day:
        user, repo = os.environ["GITHUB_REPOSITORY"].split("/")
        send(link(greeting(day), f"https://{user.lower()}.github.io/{repo}/?d={day}&t={int(dt.datetime.now().timestamp())}"))

def main():
    try:
        with open(STATE) as fh:
            s = json.load(fh)
    except FileNotFoundError:
        s = {"offset": 0, "items": {}, "follow": [], "last": ""}
    now = dt.datetime.now(ZoneInfo("Europe/Rome"))
    try:
        if "avvisa" in sys.argv:
            notify(s)
            return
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
