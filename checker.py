import re

import requests
from bs4 import BeautifulSoup
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from store import log, serp

AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr)\s?\d[\d,]*(?:\.\d+)?\s*(?:crore|lakh|cr|million|billion)?"
    r"|\d+(?:\.\d+)?\s?%", re.I)


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def extract(text, pack):
    """Rule-based claim features: amounts, known entities, scam-style wording."""
    w = words(text)
    return {"amounts": [m.group(0).strip().lower() for m in AMOUNT.finditer(text)],
            "entities": sorted(w & set(pack["entities"])),
            "flags": sorted(w & set(pack["scam_terms"]))}


def page_text(url):
    """BeautifulSoup: title, description meta tag and the first few paragraphs."""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (student project)"},
                         timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        meta = (soup.find("meta", attrs={"property": "og:description"})
                or soup.find("meta", attrs={"name": "description"}))
        paras = " ".join(p.get_text(" ", strip=True) for p in soup.find_all("p")[:5])
        return f"{title}. {meta.get('content', '') if meta else ''} {paras}"[:1500]
    except requests.RequestException:
        return ""


def score(claim, docs, feats):
    """TF-IDF cosine similarity + up to 0.2 bonus for matching entities/amounts."""
    try:
        m = TfidfVectorizer(stop_words="english", ngram_range=(1, 2)).fit_transform([claim] + docs)
        cos = cosine_similarity(m[0], m[1:])[0]
    except ValueError:  # claim had no usable words
        cos = [0.0] * len(docs)
    out = []
    for c, d in zip(cos, docs):
        dw, dflat = words(d), d.lower().replace(" ", "")
        need = [(e, "w") for e in feats["entities"]] + [(a, "s") for a in feats["amounts"]]
        hit = sum(1 for x, kind in need
                  if (x in dw if kind == "w" else x.replace(" ", "") in dflat))
        bonus = 0.2 * hit / len(need) if need else 0.0
        out.append((min(1.0, float(c) + bonus), float(c), bonus))
    return out


def group_of(link, pack):
    for d in pack["factcheck"]:
        if d in link:
            return "factcheck"
    for d in pack["official"]:
        if d in link:
            return "official"
    return "other"


def verify(con, headline, pack, threshold):
    log(con, "verify", headline)
    sites = " OR ".join(f"site:{d}" for d in pack["factcheck"] + pack["official"])
    data = serp(con, {"engine": "google", "q": f"{headline} ({sites})", "num": 10},
                max_age_h=24 * 7)
    res = data.get("organic_results", [])[:6]
    docs = [f"{r.get('title', '')} {r.get('snippet', '')} {page_text(r['link'])}" for r in res]
    feats = extract(headline, pack)
    hits = []
    for r, (s, c, b) in zip(res, score(headline, docs, feats)):
        hits.append({"score": s, "cos": c, "bonus": b, "title": r.get("title", ""),
                     "link": r["link"], "group": group_of(r["link"], pack)})
    hits.sort(key=lambda h: h["score"], reverse=True)
    best = {g: max((h["score"] for h in hits if h["group"] == g), default=0.0)
            for g in ("factcheck", "official")}
    if best["factcheck"] >= threshold:
        verdict = "FACT_CHECK_MATCH"
    elif best["official"] >= threshold:
        verdict = "OFFICIAL_MATCH"
    else:
        verdict = "UNVERIFIED"
    return {"verdict": verdict, "hits": hits, "feats": feats, "best": best}