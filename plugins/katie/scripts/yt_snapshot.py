#!/usr/bin/env python3
"""Снимок YouTube-канала для Кэти: видео, просмотры, что растёт, что тянет канал вниз.

    python3 yt_snapshot.py @handle
    python3 yt_snapshot.py @ru_channel @he_channel --out ~/.claude/youtube/snapshots
    python3 yt_snapshot.py UCxxxxxxxxxxxxxxxxxxxxxx --json

Два режима, выбирается сам:
  1. YOUTUBE_API_KEY в окружении → YouTube Data API v3 (точные даты, длительность,
     до 200 видео, 10 000 единиц в день бесплатно; один снимок ≈ 10 единиц).
     Ключ уходит в заголовке x-goog-api-key, не в URL.
  2. Ключа нет → публичные страницы канала (последние ~30 длинных, ~30 шортс)
     + RSS. Без ключей и без кредитов, но даты относительные («3 months ago»).

Каждый снимок сохраняется в --out как <handle>-<дата>.json. Если там есть
прошлый снимок — печатается прирост подписчиков и просмотров по видео.
Только стандартная библиотека Python 3.8+.
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
API = "https://www.googleapis.com/youtube/v3/"

# Признаки «сырого» архива: запись эфира, дата в названии, служебное имя файла.
RAW_PATTERNS = [
    r"\bzoom\b", r"зум", r"запись", r"recording", r"הקלטה", r"\bwebinar\b", r"вебинар",
    r"\d{1,2}[.\-/ ]\d{1,2}[.\-/ ]\d{2,4}", r"\b20\d{2} \d{2} \d{2}\b",
]


def http(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


# ---------- режим 1: YouTube Data API ----------

def api(path, key, **params):
    url = API + path + "?" + urllib.parse.urlencode(params)
    return json.loads(http(url, {"x-goog-api-key": key}))


def iso_dur(s):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def snap_api(ident, key, limit=200):
    q = {"part": "snippet,statistics,contentDetails"}
    if ident.startswith("UC"):
        q["id"] = ident
    else:
        q["forHandle"] = ident
    ch = api("channels", key, **q).get("items", [])
    if not ch:
        raise SystemExit(f"канал не найден: {ident}")
    ch = ch[0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while len(ids) < limit:
        p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if token:
            p["pageToken"] = token
        r = api("playlistItems", key, **p)
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        token = r.get("nextPageToken")
        if not token:
            break
    videos = []
    for i in range(0, len(ids), 50):
        r = api("videos", key, part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]))
        for v in r.get("items", []):
            sec = iso_dur(v["contentDetails"].get("duration"))
            videos.append({
                "id": v["id"],
                "title": v["snippet"]["title"],
                "published": v["snippet"]["publishedAt"][:10],
                "seconds": sec,
                # Шортс до 3 минут с октября 2024; вертикальность API не отдаёт — оценка.
                "kind": "short" if sec <= 180 else "long",
                "views": int(v["statistics"].get("viewCount", 0)),
                "likes": int(v["statistics"].get("likeCount", 0)),
                "comments": int(v["statistics"].get("commentCount", 0)),
            })
    st = ch["statistics"]
    return {
        "mode": "api",
        "id": ch["id"],
        "title": ch["snippet"]["title"],
        "handle": ch["snippet"].get("customUrl", ident),
        "subscribers": int(st.get("subscriberCount", 0)),
        "views": int(st.get("viewCount", 0)),
        "video_count": int(st.get("videoCount", 0)),
        "videos": videos,
    }


# ---------- режим 2: публичные страницы ----------

def initial_data(html):
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    return json.loads(m.group(1)) if m else {}


def walk(o, key):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                yield v
            yield from walk(v, key)
    elif isinstance(o, list):
        for x in o:
            yield from walk(x, key)


def parse_views(s):
    s = (s or "").lower().replace(",", "").replace(" ", " ")
    m = re.search(r"([\d.]+)\s*(k|m|thousand|million)?", s)
    if not m:
        return 0
    n = float(m.group(1))
    mult = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get(m.group(2), 1)
    return int(n * mult)


def parse_len(s):
    parts = [int(p) for p in re.findall(r"\d+", s or "")]
    sec = 0
    for p in parts:
        sec = sec * 60 + p
    return sec


def page_base(ident):
    return f"https://www.youtube.com/channel/{ident}" if ident.startswith("UC") else f"https://www.youtube.com/{ident}"


def snap_pages(ident):
    base = page_base(ident)
    videos = []
    d = initial_data(http(base + "/videos"))
    meta = next(walk(d, "channelMetadataRenderer"), {})
    for lv in walk(d, "lockupViewModel"):
        md = lv.get("metadata", {}).get("lockupMetadataViewModel", {})
        parts = [x.get("text", {}).get("content", "")
                 for row in walk(md, "metadataParts") for x in row]
        views = next((p for p in parts if re.search(r"view|\d", p) and "ago" not in p), "")
        ago = next((p for p in parts if "ago" in p), "")
        dur = next((b.get("text", "") for b in walk(lv, "thumbnailBadgeViewModel")), "")
        videos.append({
            "id": lv.get("contentId"), "title": md.get("title", {}).get("content", ""),
            "published": ago, "seconds": parse_len(dur), "kind": "long",
            "views": parse_views(views),
        })
    try:
        ds = initial_data(http(base + "/shorts"))
        for sv in walk(ds, "shortsLockupViewModel"):
            acc = sv.get("accessibilityText", "")
            vid = (sv.get("onTap", {}).get("innertubeCommand", {})
                   .get("reelWatchEndpoint", {}).get("videoId"))
            m = re.match(r"(.*?),\s*([\d.,]+\s*(?:thousand|million|K|M)?)\s*views", acc)
            videos.append({
                "id": vid, "title": (m.group(1) if m else acc).strip(), "published": "",
                "seconds": 0, "kind": "short", "views": parse_views(m.group(2) if m else ""),
            })
    except Exception as e:  # вкладки шортс может не быть
        print(f"  шортс: {e}", file=sys.stderr)
    about = http(base + "/about")
    subs = re.search(r'"subscriberCountText":"([^"]+)"', about) or \
        re.search(r'([\d.,]+[KM]?) subscribers', about)
    # Точные даты последних 15 видео — из RSS.
    cid = meta.get("externalId") or (ident if ident.startswith("UC") else "")
    if cid:
        try:
            rss = http(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
            dates = dict(re.findall(r"<yt:videoId>([^<]+)</yt:videoId>.*?<published>(\d{4}-\d{2}-\d{2})", rss, re.S))
            for v in videos:
                if v["id"] in dates:
                    v["published"] = dates[v["id"]]
        except Exception as e:
            print(f"  rss: {e}", file=sys.stderr)
    return {
        "mode": "pages",
        "id": cid,
        "title": meta.get("title", ident),
        "handle": ident,
        "subscribers": parse_views(subs.group(1)) if subs else None,
        "views": None,
        "video_count": None,
        "videos": [v for v in videos if v["id"]],
    }


# ---------- разбор ----------

def flags(v):
    f = []
    t = v["title"]
    if any(re.search(p, t, re.I) for p in RAW_PATTERNS) or v["seconds"] > 3600:
        f.append("сырой эфир")
    if len(t) > 70:
        f.append("длинный заголовок")
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        f.append("КАПС")
    if len(t) < 20 and v["kind"] == "long":
        f.append("нет обещания")
    return f


def med(xs):
    return int(statistics.median(xs)) if xs else 0


def report(s, prev=None):
    vids = s["videos"]
    longs = [v for v in vids if v["kind"] == "long"]
    shorts = [v for v in vids if v["kind"] == "short"]
    out = [f"# {s['title']} ({s['handle']}) — снимок {dt.date.today()} [{s['mode']}]", ""]
    out.append(f"Подписчики: {s['subscribers']}" + (f" · просмотры всего: {s['views']}" if s["views"] else ""))
    out.append(f"В выборке: {len(longs)} длинных (медиана {med([v['views'] for v in longs])}), "
               f"{len(shorts)} шортс (медиана {med([v['views'] for v in shorts])})")
    dated = sorted([v["published"] for v in vids if re.match(r"\d{4}-", v.get("published", ""))])
    if dated:
        last = dt.date.fromisoformat(dated[-1])
        out.append(f"Последняя публикация: {last} ({(dt.date.today() - last).days} дн. назад)")
        d90 = [d for d in dated if dt.date.fromisoformat(d) >= dt.date.today() - dt.timedelta(days=90)]
        out.append(f"За 90 дней: {len(d90)} видео")
    if prev:
        if prev.get("subscribers") and s.get("subscribers"):
            out.append(f"Прирост подписчиков с {prev['date']}: {s['subscribers'] - prev['subscribers']:+d}")
        pv = {v["id"]: v["views"] for v in prev["videos"]}
        grow = sorted(((v["views"] - pv[v["id"]], v) for v in vids if v["id"] in pv), key=lambda x: -x[0])
        if grow:
            out.append("Растут с прошлого снимка: " + "; ".join(
                f"{g:+d} «{v['title'][:40]}»" for g, v in grow[:5] if g > 0))
    for name, group in (("Длинные", longs), ("Шортс", shorts)):
        if not group:
            continue
        m = med([v["views"] for v in group]) or 1
        out += ["", f"## {name} — сверху лучшие", "",
                "| просмотры | ×медиана | длит. | дата | флаги | заголовок | id |",
                "|---:|---:|---:|---|---|---|---|"]
        for v in sorted(group, key=lambda v: -v["views"]):
            dur = f"{v['seconds'] // 60}:{v['seconds'] % 60:02d}" if v["seconds"] else ""
            out.append(f"| {v['views']} | {v['views'] / m:.1f} | {dur} | {v['published']} | "
                       f"{', '.join(flags(v))} | {v['title'][:80].replace('|', '/')} | {v['id']} |")
    raw = [v for v in longs if "сырой эфир" in flags(v)]
    if longs:
        out += ["", f"Сырых эфиров среди длинных: {len(raw)} из {len(longs)} — кандидаты в плейлист/«доступ по ссылке» (/katie:archive)."]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("channels", nargs="+", help="@handle или UC... id")
    ap.add_argument("--out", default=os.path.expanduser("~/.claude/youtube/snapshots"))
    ap.add_argument("--json", action="store_true", help="печатать JSON вместо отчёта")
    ap.add_argument("--limit", type=int, default=200, help="сколько видео брать в режиме API")
    a = ap.parse_args()
    key = os.environ.get("YOUTUBE_API_KEY")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for ident in a.channels:
        s = snap_api(ident, key, a.limit) if key else snap_pages(ident)
        s["date"] = str(dt.date.today())
        slug = re.sub(r"[^\w-]+", "", s["handle"].lstrip("@")) or s["id"]
        prev_files = sorted(f for f in out.glob(f"{slug}-*.json") if f.stem != f"{slug}-{s['date']}")
        prev = json.loads(prev_files[-1].read_text()) if prev_files else None
        (out / f"{slug}-{s['date']}.json").write_text(json.dumps(s, ensure_ascii=False, indent=1))
        print(json.dumps(s, ensure_ascii=False, indent=1) if a.json else report(s, prev))
        print()


if __name__ == "__main__":
    main()
