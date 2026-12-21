#!/usr/bin/env python3
"""समीक्षक: दूसरे समाचार स्रोतों की सुर्ख़ियाँ auto.json में जमा करता है।
सिर्फ़ शीर्षक + छोटा सार + मूल लिंक रखा जाता है (पूरी ख़बर/फोटो नहीं)।"""
import json, re, html, hashlib, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta

# (नाम, फ़ीड का पता, डिफ़ॉल्ट श्रेणी या None)  -- पता बदला हो तो यहीं सुधारें
SOURCES = [
    # (नाम, फ़ीड का पता, श्रेणी, पक्की_श्रेणी?)
    # पक्की_श्रेणी=True हो तो उस फ़ीड की सारी ख़बरें उसी श्रेणी में जाएँगी;
    # False/None हो तो शीर्षक के शब्दों से श्रेणी तय होगी।
    ("बीबीसी हिंदी",   "https://feeds.bbci.co.uk/hindi/rss.xml", None, False),
    ("अमर उजाला",      "https://www.amarujala.com/rss/breaking-news.xml", None, False),
    ("अमर उजाला",      "https://www.amarujala.com/rss/world.xml", "विदेश", True),
    ("अमर उजाला",      "https://www.amarujala.com/rss/sports.xml", "खेल", True),
    ("अमर उजाला",      "https://www.amarujala.com/rss/astrology.xml", "राशिफल", True),
    ("आज तक",          "https://www.aajtak.in/rssfeeds/?id=home", None, False),
    ("एनडीटीवी ख़बर",   "https://feeds.feedburner.com/ndtvkhabar-latest", None, False),
    ("न्यूज़18 हिंदी",  "https://hindi.news18.com/rss/khabar/nation/nation.xml", "देश", False),
    ("टीवी9 हिंदी",     "https://www.tv9hindi.com/feed", None, False),
    ("वनइंडिया हिंदी",  "https://hindi.oneindia.com/rss/hindi-news-fb.xml", None, False),
    ("दैनिक भास्कर",    "https://www.bhaskar.com/rss-v1--category-1061.xml", None, False),
    ("दैनिक भास्कर",    "https://www.bhaskar.com/rss-v1--category-1125.xml", "विदेश", True),
    ("दैनिक भास्कर",    "https://www.bhaskar.com/rss-v1--category-1053.xml", "खेल", True),
    ("दैनिक भास्कर",    "https://www.bhaskar.com/rss-v1--category-11215.xml", "संस्कृति", True),
    ("दैनिक भास्कर",    "https://www.bhaskar.com/rss-v1--category-3379.xml", "अध्यात्म", True),
    ("द हिंदी",         "https://thehindi.in/feed/", "संस्कृति", False),
]
PER_SOURCE = 20   # हर स्रोत से अधिकतम ख़बरें
KEEP_DAYS  = 3    # इतने दिन पुरानी तक की ख़बरें रखें
PER_CAT    = 15   # हर श्रेणी में अधिकतम
MAX_TOTAL  = 120
OUT = "auto.json"
IST = timezone(timedelta(hours=5, minutes=30))

# श्रेणी तय करने के शब्द (क्रम महत्वपूर्ण है; जोड़-घटा सकते हैं)
KEYWORDS = [
    ("राशिफल", ["राशिफल","आज का भाग्य","साप्ताहिक भविष्यफल"]),
    ("खेल", ["क्रिकेट","मैच","आईपीएल","IPL","ओलंपिक","फुटबॉल","हॉकी","खिलाड़ी","टेस्ट सीरीज","वनडे","टी20","बैडमिंटन","टेनिस","कबड्डी","विश्व कप"]),
    ("साहित्य", ["कविता","साहित्य","कहानी","उपन्यास","कवि","लेखक","पुस्तक","किताब","काव्य"]),
    ("अध्यात्म", ["अध्यात्म","एकादशी","आरती","पंचांग","व्रत","मंत्र","श्लोक","भागवत","प्रवचन","चालीसा"]),
    ("संस्कृति", ["फिल्म","बॉलीवुड","संस्कृति","मंदिर","त्योहार","उत्सव","मेला","संगीत","गायक","अभिनेता","अभिनेत्री","पूजा","कुंभ","दिवाली","होली","सिनेमा","वेब सीरीज"]),
    ("विदेश", ["अमेरिका","चीन","पाकिस्तान","रूस","यूक्रेन","ब्रिटेन","इजराइल","इज़राइल","गाजा","ईरान","बांग्लादेश","नेपाल","श्रीलंका","ट्रंप","संयुक्त राष्ट्र","जापान","फ्रांस","जर्मनी","कनाडा","ऑस्ट्रेलिया","अफगानिस्तान","तालिबान"]),
    ("राजनीति", ["चुनाव","भाजपा","कांग्रेस","मंत्री","मुख्यमंत्री","प्रधानमंत्री","विधानसभा","लोकसभा","राज्यसभा","सांसद","विधायक","राजनीति","विपक्ष","मोदी","राहुल गांधी","केजरीवाल"]),
]

def classify(text):
    for cat, words in KEYWORDS:
        if any(w in text for w in words):
            return cat
    return None

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; SamikshakBot/1.0)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()

def parse(data):
    root = ET.fromstring(data)
    items = []
    for it in root.iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        d = {}
        for c in it:
            t = c.tag.split("}")[-1]
            if t == "title" and "title" not in d:
                d["title"] = c.text or ""
            elif t == "link" and "link" not in d:
                v = (c.text or c.get("href") or "").strip()
                if v:
                    d["link"] = v
            elif t in ("description", "summary") and "desc" not in d:
                d["desc"] = c.text or ""
            elif t in ("pubDate", "published", "updated", "date") and "date" not in d:
                d["date"] = c.text
        items.append(d)
    return items

def to_dt(s):
    now = datetime.now(timezone.utc)
    if not s:
        return now
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return now
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d

def clean(t, n=220):
    t = re.sub(r"<[^>]+>", " ", html.unescape(t or ""))
    t = re.sub(r"\s+", " ", html.unescape(t)).strip()
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0] + "…"
    return t

def main():
    cutoff = datetime.now(IST).date() - timedelta(days=KEEP_DAYS)
    items, seen = [], set()
    for name, url, default, strict in SOURCES:
        try:
            raw = parse(fetch(url))
        except Exception as e:
            print("FAIL", name, e)
            continue
        got = 0
        for d in raw[:PER_SOURCE]:
            title = clean(d.get("title"), 200)
            link = (d.get("link") or "").strip()
            if not title or not link.startswith(("http://", "https://")):
                continue
            key = link.split("?")[0]
            if key in seen or title in seen:
                continue
            dt = to_dt(d.get("date")).astimezone(IST)
            if dt.date() < cutoff:
                continue
            summ = clean(d.get("desc"))
            if summ.startswith(title):
                summ = summ[len(title):].strip(" -–:")
            if summ == title:
                summ = ""
            text = title + " " + summ
            if strict and default:
                cat = "राशिफल" if (default == "अध्यात्म" and "राशिफल" in text) else default
            else:
                cat = classify(text) or default or "देश"
            seen.update([key, title])
            items.append({"id": "a" + hashlib.md5(link.encode()).hexdigest()[:10],
                          "title": title, "cat": cat, "place": "",
                          "date": dt.strftime("%Y-%m-%d"), "img": "",
                          "summary": summ, "source": name, "link": link,
                          "auto": True, "views": 0, "_t": dt.timestamp()})
            got += 1
        print("OK", name, got)
    if not items:
        print("कोई ख़बर नहीं मिली; पुरानी फ़ाइल रखी गई")
        return
    items.sort(key=lambda x: -x["_t"])
    out, count = [], {}
    for it in items:
        c = count.get(it["cat"], 0)
        if c >= PER_CAT:
            continue
        count[it["cat"]] = c + 1
        out.append(it)
        if len(out) >= MAX_TOTAL:
            break
    for it in out:
        it.pop("_t")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("कुल", len(out), "ख़बरें सहेजी गईं")

if __name__ == "__main__":
    main()
