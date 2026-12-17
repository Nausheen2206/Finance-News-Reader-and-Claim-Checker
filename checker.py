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


def verify(con, headline, pack, threshold, user_id=None):
    log(con, "verify", headline, user_id)
    sites = " OR ".join(f"site:{d}" for d in pack["factcheck"] + pack["official"])
    feats = extract(headline, pack)
    filler_words = {"former", "minister", "finance", "counters", "claims", "claim",
                    "keralam", "cm", "says", "today", "india", "news"}
    claim_terms = [word for word in words(headline)
                   if len(word) >= 4 and word not in filler_words]
    search_terms = claim_terms + feats["entities"] + feats["amounts"]
    query = " ".join(dict.fromkeys(search_terms))
    data = serp(con, {"engine": "google", "q": f"{query} ({sites})", "num": 20},
                max_age_h=24 * 7)
    res = data.get("organic_results", [])[:15]
    docs = [f"{r.get('title', '')} {r.get('snippet', '')} {page_text(r['link'])}" for r in res]
    hits = []
    claim_words = words(headline)
    common_words = {"india", "news", "report", "government", "says", "today"}
    for i, (r, (final_score, cos, bonus)) in enumerate(zip(res, score(headline, docs, feats))):
        doc_words = words(docs[i])
        shared_words = (claim_words & doc_words) - common_words
        has_entity = any(entity in doc_words for entity in feats["entities"])
        has_amount = any(amount.replace(" ", "") in docs[i].lower().replace(" ", "")
                         for amount in feats["amounts"])
        strong_match = final_score >= threshold and (
            has_entity or has_amount or len(shared_words) >= 2
        )
        hits.append({"score": final_score, "cos": cos, "bonus": bonus,
                     "title": r.get("title", ""), "link": r["link"],
                     "snippet": r.get("snippet", ""),
                     "group": group_of(r["link"], pack),
                     "strong_match": strong_match})
    hits.sort(key=lambda h: h["score"], reverse=True)
    best = {g: max((h["score"] for h in hits
                    if h["group"] == g and h["strong_match"]), default=0.0)
            for g in ("factcheck", "official")}
    if best["factcheck"] >= threshold:
        verdict = "FACT_CHECK_MATCH"
    elif best["official"] >= threshold:
        verdict = "OFFICIAL_MATCH"
    else:
        verdict = "UNVERIFIED"
    return {"verdict": verdict, "hits": hits, "feats": feats, "best": best}