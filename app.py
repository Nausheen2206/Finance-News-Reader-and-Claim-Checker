import sys

import checker
import config
import requests
from store import authenticate_user, create_user, db, log, now, serp


COUNTRY_CODES = {
    "india": "in",
    "united states": "us",
    "usa": "us",
    "united kingdom": "gb",
    "uk": "gb",
    "canada": "ca",
    "australia": "au",
    "singapore": "sg",
    "united arab emirates": "ae",
}


def source_name(item):
    s = item.get("source")
    return s.get("name", "") if isinstance(s, dict) else (s or "")


def search_news(con, query, country, user_id):
    log(con, "news", f"{query} [{country}]", user_id)
    try:
        data = serp(con, {"engine": "google_news", "q": query, "gl": country, "hl": "en"})
    except requests.HTTPError as error:
        print("News search failed: SerpAPI rejected the search request.")
        print("Use a two-letter country code, such as in for India.")
        return []
    except requests.RequestException:
        print("News search failed: could not connect to the news service.")
        return []
    out = []
    for item in data.get("news_results", []):
        out.extend(item.get("stories", [item]))  # some results group sub-stories
    return out


def show(res):
    f = res["feats"]
    print(f"Entities: {f['entities']} | Amounts: {f['amounts']} | Scam-style words: {f['flags']}")
    msg = {"FACT_CHECK_MATCH": "Found a similar page on a fact-check site. Read it: it may debunk or confirm.",
           "OFFICIAL_MATCH": "Found a similar official notice. Likely coverage of a real event: read it.",
           "UNVERIFIED": "No strong match was found in trusted sources. This means verification is incomplete, not that the claim is false."}
    print(f"\nVERDICT: {res['verdict']}\n{msg[res['verdict']]}")
    strong_hits = [h for h in res["hits"] if h["strong_match"]]
    related_hits = [h for h in res["hits"] if not h["strong_match"]]
    if strong_hits:
        print("\nStrong matches:")
        for h in strong_hits[:3]:
            print(f"  [{h['score']:.2f} = cos {h['cos']:.2f} + bonus {h['bonus']:.2f}] "
                  f"({h['group']}) {h['title']}")
            if h["snippet"]:
                print(f"      {h['snippet']}")
            print(f"      {h['link']}")
    if related_hits:
        print("\nRelated sources (not enough evidence for a verdict):")
        for h in related_hits[:3]:
            print(f"  [{h['score']:.2f}] ({h['group']}) {h['title']}")
            if h["snippet"]:
                print(f"      {h['snippet']}")
            print(f"      {h['link']}")
    if not res["hits"]:
        print("\nNo trusted-source pages were found for these search terms.")


def check_headline(con, headline, domain, pack, user_id):
    res = checker.verify(con, headline, pack, config.THRESHOLD, user_id)
    show(res)
    top = res["hits"][0] if res["hits"] else {"score": 0.0, "link": ""}
    con.execute("INSERT INTO checks(headline, domain, verdict, top_score, top_link, "
                "flags, at, user_id) VALUES (?,?,?,?,?,?,?,?)",
                (headline, domain, res["verdict"], top["score"], top["link"],
                 ",".join(res["feats"]["flags"]), now(), user_id))
    con.commit()


def explain_news(item):
    if not item:
        print("That news item is not available.")
        return
    print(f"\nHeadline: {item.get('title', '')}")
    print(f"Source: {source_name(item)}")
    print(f"Link: {item.get('link', '')}")
    text = checker.page_text(item["link"]) if item.get("link") else ""
    if text:
        print("\nDetailed information:")
        print(text)
    else:
        print("\nCould not retrieve the article content. Open the link above for details.")


def display_news(con, results, domain, pack, user_id, count):
    if not results:
        print("No news results found.")
        return
    shown = results[:count]
    for i, item in enumerate(shown, 1):
        print(f"{i}. {item.get('title')} ({source_name(item)})")
    while True:
        print("\nActions: 1 Verify a headline | 2 Bookmark a headline"
              " | 3 Explain a headline in detail | 0 Done")
        choice = input("> ").strip()
        if choice == "0":
            break
        if choice not in ("1", "2", "3"):
            print("Choose 1, 2, 3, or 0.")
            continue
        number = input(f"Headline number (1-{len(shown)}, or 0 to cancel): ").strip()
        if not number.isdigit():
            print("Enter a valid headline number.")
            continue
        number = int(number)
        if number == 0:
            continue
        if number < 1 or number > len(shown):
            print("That headline number is not in the displayed list.")
            continue
        item = shown[number - 1]
        if choice == "1":
            headline = item.get("title")
            if headline:
                print(f"\nChecking headline {number}: {headline}")
                check_headline(con, headline, domain, pack, user_id)
        elif choice == "2":
            con.execute(
                "INSERT OR IGNORE INTO bookmarks"
                "(user_id, title, link, source, saved_at) "
                "VALUES (?,?,?,?,?)",
                (user_id, item.get("title"), item.get("link"),
                 source_name(item), now()),
            )
            con.commit()
            print("Saved.")
        else:
            explain_news(item)


def stats(con, user_id):
    print("\nChecks by verdict:")
    for r in con.execute("SELECT verdict, COUNT(*) FROM checks WHERE user_id=? GROUP BY verdict", (user_id,)):
        print("  ", r)
    print("Most searched topics:")
    for r in con.execute("SELECT query, COUNT(*) c FROM history WHERE kind='news' AND user_id=? "
                         "GROUP BY query ORDER BY c DESC LIMIT 5", (user_id,)):
        print("  ", r)
    print("Bookmarks by source:")
    for r in con.execute("SELECT source, COUNT(*) FROM bookmarks WHERE user_id=? GROUP BY source", (user_id,)):
        print("  ", r)


def show_bookmarks(con, user_id):
    print("\nYour bookmarked news:")
    rows = con.execute(
        "SELECT id, title, source, link, saved_at FROM bookmarks "
        "WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    if not rows:
        print("You have no bookmarks yet.")
        return
    for i, row in enumerate(rows, 1):
        print(f"{i}. {row[1]} ({row[2]})")
        print(f"   Saved: {row[4]}")
        print(f"   Link: {row[3]}")


def welcome_menu(con):
    print("\nWelcome to the Finance News Reader and Claim Checker")
    while True:
        print("1 Create account | 2 Login | 0 Quit")
        choice = input("> ").strip()
        if choice == "1":
            username = input("Username: ").strip()
            password = input("Password: ").strip()
            user, error = create_user(con, username, password)
            if error:
                print(error)
            else:
                print(f"Account created. Welcome, {user[1]}!")
                return user
        elif choice == "2":
            username = input("Username: ").strip()
            password = input("Password: ").strip()
            user, error = authenticate_user(con, username, password)
            if user:
                print(f"Welcome back, {user[1]}!")
                return user
            print(error)
        elif choice == "0":
            return None


def menu(con, user):
    user_id, username = user
    domain = config.ACTIVE
    pack = config.DOMAINS[domain]
    last = []
    while True:
        pack = config.DOMAINS[domain]
        print(f"\n[{domain}] 1 News | 2 Save from last results | 3 Show bookmarks | 4 History | "
              f"5 Verify | 6 Stats | 7 Domain | 0 Logout ({username})")
        c = input("> ").strip()
        if c == "1":
            q = input(f"topic [{pack['default_query']}]: ").strip() or pack["default_query"]
            country = input("country code [in]: ").strip() or "in"
            country = COUNTRY_CODES.get(country.lower(), country.lower())
            if len(country) != 2:
                print("Using default country code 'in'.")
                country = "in"
            count = input("How many news items should I display? 5 or 10 [5]: ").strip()
            if count not in ("5", "10"):
                count = "5"
            last = search_news(con, q, country, user_id)
            display_news(con, last, domain, pack, user_id, int(count))
        elif c == "2" and last:
            it = last[int(input("number from last results: ")) - 1]
            con.execute("INSERT OR IGNORE INTO bookmarks"
                        "(user_id, title, link, source, saved_at) "
                        "VALUES (?,?,?,?,?)",
                        (user_id, it["title"], it["link"], source_name(it), now()))
            con.commit()
            print("Saved.")
        elif c == "3":
            show_bookmarks(con, user_id)
        elif c == "4":
            for row in con.execute(
                    "SELECT at, kind, query FROM history WHERE user_id=? "
                    "ORDER BY id DESC LIMIT 20", (user_id,)):
                print(" | ".join(row))
        elif c == "5":
            s = input("headline text, or number from last results: ").strip()
            headline = last[int(s) - 1]["title"] if s.isdigit() and last else s
            check_headline(con, headline, domain, pack, user_id)
        elif c == "6":
            stats(con, user_id)
        elif c == "7":
            d = input(f"domain {list(config.DOMAINS)}: ").strip()
            domain = d if d in config.DOMAINS else domain
        elif c == "0":
            break


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    con = db()
    while True:
        user = welcome_menu(con)
        if user is None:
            break
        menu(con, user)
        print("You have been logged out.")