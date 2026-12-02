#!/usr/bin/env python3
"""Что люди вбивают в поиск YouTube — подсказки автодополнения, без ключей и кредитов.

    python3 yt_suggest.py "claude code"
    python3 yt_suggest.py "n8n" --lang ru --deep
    python3 yt_suggest.py "אוטומציה" --lang he

Берёт подсказки YouTube по фразе; с --deep ещё и по фразе + каждая буква алфавита
языка — так всплывают длинные запросы («claude code установка windows»).
Это спрос, а не объём: подсказка значит, что запрос вбивают регулярно.
Для объёма и конкуренции — vidiq_keyword_research (5 кредитов).
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request

ALPHABETS = {
    "ru": "абвгдежзиклмнопрстуфхцчшэюя",
    "en": "abcdefghijklmnopqrstuvwxyz",
    "he": "אבגדהוזחטיכלמנסעפצקרשת",
}
URL = "https://suggestqueries.google.com/complete/search"


def suggest(q, lang):
    params = urllib.parse.urlencode({"client": "firefox", "ds": "yt", "hl": lang, "q": q})
    req = urllib.request.Request(f"{URL}?{params}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8", "ignore"))
    return data[1] if len(data) > 1 else []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("seed", help="фраза, например «claude code»")
    ap.add_argument("--lang", default="ru", choices=sorted(ALPHABETS))
    ap.add_argument("--deep", action="store_true", help="перебрать фразу + буква алфавита")
    a = ap.parse_args()
    seen, rows = set(), []
    queries = [a.seed] + ([f"{a.seed} {c}" for c in ALPHABETS[a.lang]] if a.deep else [])
    for i, q in enumerate(queries):
        try:
            for s in suggest(q, a.lang):
                if s not in seen:
                    seen.add(s)
                    rows.append((i, s))
        except Exception as e:
            print(f"  {q}: {e}", file=sys.stderr)
        time.sleep(0.15)
    for _, s in rows:
        print(s)
    print(f"\n{len(rows)} запросов", file=sys.stderr)


if __name__ == "__main__":
    main()
