# One "domain pack" per topic area. Finance is the build; health shows the design is reusable.
DOMAINS = {
    "finance": {
        "factcheck": ["factcheck.pib.gov.in", "boomlive.in", "factly.in",
                      "altnews.in", "factcheck.org", "snopes.com"],
        "official": ["rbi.org.in", "sebi.gov.in", "npci.org.in", "pib.gov.in"],
        "entities": ["rbi", "sebi", "npci", "upi", "sbi", "hdfc", "icici", "axis",
                     "paytm", "irdai", "epfo", "nse", "bse", "budget", "gst"],
        "scam_terms": ["freeze", "frozen", "kyc", "refund", "guaranteed", "double",
                       "lottery", "blocked", "suspended", "cashback", "loan",
                       "expire", "urgent", "free"],
        "default_query": "finance India",
    },
    "health": {
        "factcheck": ["factcheck.pib.gov.in", "boomlive.in", "factly.in",
                      "altnews.in", "factcheck.org", "snopes.com"],
        "official": ["who.int", "mohfw.gov.in", "icmr.gov.in"],
        "entities": ["who", "icmr", "vaccine", "covid", "cancer", "diabetes", "fda"],
        "scam_terms": ["cure", "miracle", "guaranteed", "detox", "secret", "banned"],
        "default_query": "health India",
    },
}
ACTIVE = "finance"
THRESHOLD = 0.45   # tuned later by eval.py