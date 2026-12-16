import sys

import checker
import config
from store import db, log, now, serp


def source_name(item):
    s = item.get("source")
    return s.get("name", "") if isinstance(s, dict) else (s or "")


def search_news(con, query, country):
    log(con, "news", f"{query} [{country}]")
    data = serp(con, {"engine": "google_news", "q": query, "gl": country, "hl": "en"})
    out = []
    for item in data.get("news_results", []):
        out.extend(item.get("stories", [item]))  # some results group sub-stories
    return out


def show(res):
    f = res["feats"]
    print(f"Entities: {f['entities']} | Amounts: {f['amounts']} | Scam-style words: {f['flags']}")
    msg = {"FACT_CHECK_MATCH": "Found a similar page on a fact-check site. Read it: it may debunk or confirm.",
           "OFFICIAL_MATCH": "Found a similar official notice. Likely coverage of a real event: read it.",
           "UNVERIFIED": "No match in trusted sources: UNVERIFIED (this does not mean it is true)."}
    print(f"\nVERDICT: {res['verdict']}\n{msg[res['verdict']]}")
    for h in res["hits"][:3]:
        print(f"  [{h['score']:.2f} = cos {h['cos']:.2f} + bonus {h['bonus']:.2f}] "
              f"({h['group']}) {h['title']}\n      {h['link']}")


def check_headline(con, headline, domain, pack):
    res = checker.verify(con, headline, pack, config.THRESHOLD)
    show(res)
    top = res["hits"][0] if res["hits"] else {"score": 0.0, "link": ""}
    con.execute("INSERT INTO checks(headline, domain, verdict, top_score, top_link, "
                "flags, at) VALUES (?,?,?,?,?,?,?)",
                (headline, domain, res["verdict"], top["score"], top["link"],
                 ",".join(res["feats"]["flags"]), now()))
    con.commit()


def display_news(con, results, domain, pack):
    if not results:
        print("No news results found.")
        return
    for i, item in enumerate(results, 1):
        print(f"{i}. {item.get('title')} ({source_name(item)})")
    count = min(5, len(results))
    if input(f"Verify the first {count} headlines? [y/N]: ").strip().lower() == "y":
        for i, item in enumerate(results[:count], 1):
            headline = item.get("title")
            if not headline:
                print(f"Skipping result {i}: no headline.")
                continue
            print(f"\nChecking {i}/{count}: {headline}")
            check_headline(con, headline, domain, pack)


def stats(con):
    print("\nChecks by verdict:")
    for r in con.execute("SELECT verdict, COUNT(*) FROM checks GROUP BY verdict"):
        print("  ", r)
    print("Most searched topics:")
    for r in con.execute("SELECT query, COUNT(*) c FROM history WHERE kind='news' "
                         "GROUP BY query ORDER BY c DESC LIMIT 5"):
        print("  ", r)
    print("Bookmarks by source:")
    for r in con.execute("SELECT source, COUNT(*) FROM bookmarks GROUP BY source"):
        print("  ", r)


def menu():
    con, domain = db(), config.ACTIVE
    pack = config.DOMAINS[domain]
    last = search_news(con, pack["default_query"], "in")
    display_news(con, last, domain, pack)
    while True:
        pack = config.DOMAINS[domain]
        print(f"\n[{domain}] 1 News | 2 Bookmark | 3 Bookmarks | 4 History | "
              "5 Verify | 6 Stats | 7 Domain | 0 Quit")
        c = input("> ").strip()
        if c == "1":
            q = input(f"topic [{pack['default_query']}]: ").strip() or pack["default_query"]
            country = input("country code [in]: ").strip() or "in"
            last = search_news(con, q, country)
            display_news(con, last, domain, pack)
        elif c == "2" and last:
            it = last[int(input("number from last results: ")) - 1]
            con.execute("INSERT OR IGNORE INTO bookmarks(title, link, source, saved_at) "
                        "VALUES (?,?,?,?)", (it["title"], it["link"], source_name(it), now()))
            con.commit()
            print("Saved.")
        elif c == "3":
            for row in con.execute("SELECT title, source, link FROM bookmarks"):
                print(" | ".join(str(x) for x in row))
        elif c == "4":
            for row in con.execute("SELECT at, kind, query FROM history ORDER BY id DESC LIMIT 20"):
                print(" | ".join(row))
        elif c == "5":
            s = input("headline text, or number from last results: ").strip()
            headline = last[int(s) - 1]["title"] if s.isdigit() and last else s
            check_headline(con, headline, domain, pack)
        elif c == "6":
            stats(con)
        elif c == "7":
            d = input(f"domain {list(config.DOMAINS)}: ").strip()
            domain = d if d in config.DOMAINS else domain
        elif c == "0":
            break


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    menu()