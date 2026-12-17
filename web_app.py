from flask import abort, Flask, redirect, render_template, request, session, url_for
import re
import checker
import config
from store import authenticate_user, create_user, db, log, now, serp

app = Flask(__name__)
app.secret_key = "change-this-secret-key-for-development"
COUNTRY_CODES = {
    "india": "in",
    "united states": "us",
    "usa": "us",
    "united kingdom": "gb",
    "uk": "gb",
    "canada": "ca",
    "australia": "au",
    "singapore": "sg",
}
def source_name(item):
    source = item.get("source")

    if isinstance(source, dict):
        return source.get("name", "")
    return source or ""

@app.route("/")
def welcome():
    return render_template("welcome.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    error = ""
    success = ""

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        con = db()

        user, error = create_user(con, username, password)
        con.close()

        if user:
            session["user_id"] = user[0]
            session["username"] = user[1]
            success = "Account created successfully."
            return redirect(url_for("dashboard"))

    return render_template(
        "register.html",
        error=error,
        success=success,
    )
@app.route("/news", methods=["GET", "POST"])
def news():
    if "user_id" not in session:
        return redirect(url_for("login"))

    results = []
    error = ""

    if request.method == "POST":
        topic = request.form.get("topic", "finance India")
        country = request.form.get("country", "in").strip().lower()
        count = request.form.get("count", "5")

        country = COUNTRY_CODES.get(country, country)

        if len(country) != 2:
            country = "in"

        if count not in ("5", "10"):
            count = "5"

        con = db()
        log(con, "news", f"{topic} [{country}]", session["user_id"])

        try:
            data = serp(
                con,
                {
                    "engine": "google_news",
                    "q": topic,
                    "gl": country,
                    "hl": "en",
                },
            )

            for item in data.get("news_results", []):
                results.extend(item.get("stories", [item]))

            results = results[:int(count)]
            for item in results:
                item["summary"] = summarize_item(item)

        except Exception:
            error = "News could not be loaded. Please try again."

        con.close()
        

    return render_template(
        "news.html",
        results=results,
        error=error,
    )


@app.route("/bookmark", methods=["POST"])
def bookmark():
    if "user_id" not in session:
        return redirect(url_for("login"))

    title = request.form.get("title", "")
    link = request.form.get("link", "")
    source = request.form.get("source", "")

    if title and link:
        con = db()
        con.execute(
            "INSERT OR IGNORE INTO "
            "bookmarks(user_id, title, link, source, saved_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], title, link, source, now()),
        )
        con.commit()
        con.close()

    return redirect(url_for("news"))


@app.route("/bookmarks")
def bookmarks():
    if "user_id" not in session:
        return redirect(url_for("login"))

    con = db()
    rows = con.execute(
        "SELECT title, source, link, saved_at FROM bookmarks "
        "WHERE user_id=? ORDER BY id DESC",
        (session["user_id"],),
    ).fetchall()
    con.close()

    bookmark_list = []
    for row in rows:
        bookmark_list.append({
            "title": row[0],
            "source": row[1],
            "link": row[2],
            "saved_at": row[3],
        })

    return render_template("bookmarks.html", bookmarks=bookmark_list)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""

    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        con = db()

        user, error = authenticate_user(con, username, password)
        con.close()

        if user:
            session["user_id"] = user[0]
            session["username"] = user[1]
            return redirect(url_for("dashboard"))

    return render_template("login.html", error=error)


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        username=session["username"],
    )


@app.route("/verify", methods=["GET", "POST"])
def verify_news():
    if "user_id" not in session:
        return redirect(url_for("login"))

    result = None
    error = ""

    if request.method == "POST":
        headline = request.form.get("headline", "").strip()

        if not headline:
            error = "Enter a headline or claim to verify."
        else:
            con = db()
            pack = config.DOMAINS[config.ACTIVE]

            try:
                result = checker.verify(
                    con,
                    headline,
                    pack,
                    config.THRESHOLD,
                    session["user_id"],
                )

                top = result["hits"][0] if result["hits"] else {
                    "score": 0.0,
                    "link": "",
                }
                con.execute(
                    "INSERT INTO "
                    "checks(headline, domain, verdict, top_score, top_link, "
                    "flags, at, user_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        headline,
                        config.ACTIVE,
                        result["verdict"],
                        top["score"],
                        top["link"],
                        ",".join(result["feats"]["flags"]),
                        now(),
                        session["user_id"],
                    ),
                )
                con.commit()
            except Exception:
                error = "The claim could not be verified. Please try again."
            finally:
                con.close()

    return render_template(
        "verify.html",
        result=result,
        error=error,
    )
def summarize_item(item):
    link = item.get("link", "")

    if not link:
        return ""

    text = checker.page_text(link)

    if not text:
        return "Summary unavailable. Open the article to read it."

    sentences = re.split(r"(?<=[.!?])\s+", text)

    summary = []

    for sentence in sentences:
        sentence = sentence.strip()

        if len(sentence) > 40:
            summary.append(sentence)

        if len(summary) == 3:
            break

    if not summary:
        return "Summary unavailable. Open the article to read it."

    return " ".join(summary)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("welcome"))


if __name__ == "__main__":
    app.run(debug=True)