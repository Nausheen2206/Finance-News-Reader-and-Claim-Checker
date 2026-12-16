import csv
import random

import checker
import config
from store import db


def load(path="labels.csv"):
    with open(path, newline="", encoding="utf-8") as f:
        return [(r["headline"], int(r["label"])) for r in csv.DictReader(f)]


def metrics(scores, labels, t):
    tp = sum(s >= t and y == 1 for s, y in zip(scores, labels))
    fp = sum(s >= t and y == 0 for s, y in zip(scores, labels))
    fn = sum(s < t and y == 1 for s, y in zip(scores, labels))
    tn = sum(s < t and y == 0 for s, y in zip(scores, labels))
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return prec, rec, fpr, f1


def main():
    pack, con = config.DOMAINS[config.ACTIVE], db()
    rows = load()
    random.seed(7)
    random.shuffle(rows)
    # score = best fact-check-site match score for each headline
    scored = [(checker.verify(con, h, pack, 0)["best"]["factcheck"], y) for h, y in rows]
    half = len(scored) // 2
    tune, test = scored[:half], scored[half:]
    grid = [t / 100 for t in range(10, 95, 5)]
    best_t = max(grid, key=lambda t: metrics([s for s, _ in tune], [y for _, y in tune], t)[3])
    p, r, fpr, f1 = metrics([s for s, _ in test], [y for _, y in test], best_t)
    print(f"items={len(rows)} tune={len(tune)} test={len(test)}")
    print(f"threshold chosen on tune half: {best_t}")
    print(f"TEST  precision={p:.2f} recall={r:.2f} false-match-rate={fpr:.2f} F1={f1:.2f}")


if __name__ == "__main__":
    main()