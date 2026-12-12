"""Optional field-aware re-ranker plus an offline evaluation harness.

It sits AFTER the existing hybrid (BM25 + semantic) search and only adds
field signals (title, description, headings, exact phrase, URL), duplicate
suppression and a thin-page penalty.  Every weight defaults to 0, so with
default weights it is a no-op that returns the original order.  Weights
must come from ``tune_weights`` on judged queries, not from guesses.

Result format expected: list of dicts with at least ``url`` and ``score``.
Adapt your search layer's output with a one-line mapping if it differs.
"""

import random
import re
from dataclasses import dataclass, replace
from math import log2

_SPLIT = re.compile(r"[\s.,;:!?\"'()\[\]{}<>/\\|\-_=+*&^%$#@~`]+")

FEATURES = ("title", "description", "headings", "phrase", "url", "thin")


def tokenize(text):
    """Whitespace/punctuation split; safe for Indic scripts (keeps matras)."""
    return [t for t in _SPLIT.split((text or "").lower()) if t]


@dataclass(frozen=True)
class RankingWeights:
    base: float = 1.0
    title: float = 0.0
    description: float = 0.0
    headings: float = 0.0
    phrase: float = 0.0
    url: float = 0.0
    thin: float = 0.0  # penalty weight for very short pages
    thin_threshold: int = 200
    suppress_duplicates: bool = False


def _overlap(query_tokens, text):
    if not query_tokens:
        return 0.0

    tokens = set(tokenize(text))
    return sum(1 for t in query_tokens if t in tokens) / len(query_tokens)


def field_features(query, url, meta, thin_threshold=200):
    q_tokens = tokenize(query)
    phrase = " ".join(q_tokens)
    meta = meta or {}

    title = meta.get("title", "")
    description = meta.get("description", "")
    headings = " . ".join(meta.get("headings", []) or [])

    def has_phrase(text):
        return bool(phrase) and phrase in " ".join(tokenize(text))

    phrase_score = 0.0

    if len(q_tokens) > 1:
        if has_phrase(title):
            phrase_score = 1.0
        elif has_phrase(headings) or has_phrase(description):
            phrase_score = 0.6

    return {
        "title": _overlap(q_tokens, title),
        "description": _overlap(q_tokens, description),
        "headings": _overlap(q_tokens, headings),
        "phrase": phrase_score,
        "url": _overlap(q_tokens, url),
        "thin": 1.0 if meta and meta.get("body_length", 10**9) < thin_threshold else 0.0,
    }


def _normalize(scores):
    if not scores:
        return []

    low, high = min(scores), max(scores)

    # Non-negative scores (BM25-style): ratio to the best result, so a
    # small gap between results stays small.  Scores that can be negative
    # fall back to min-max scaling.
    if low >= 0:
        return [s / high for s in scores] if high > 0 else [1.0] * len(scores)

    if high == low:
        return [1.0] * len(scores)

    return [(s - low) / (high - low) for s in scores]


def rerank(query, results, metadata_lookup, weights=None, limit=None):
    """Return a re-ordered copy of ``results`` (original dicts untouched)."""
    weights = weights or RankingWeights()
    raw_scores = []
    for result in results:
        try:
            value = float(result.get("score", 0.0))
        except (TypeError, ValueError, OverflowError):
            value = 0.0
        if not __import__("math").isfinite(value):
            value = 0.0
        raw_scores.append(value)
    normalized = _normalize(raw_scores)

    scored = []

    for position, (result, base) in enumerate(zip(results, normalized)):
        url = result["url"]
        meta = metadata_lookup(url) if metadata_lookup else None
        feats = field_features(query, url, meta, weights.thin_threshold)

        total = weights.base * base
        total += weights.title * feats["title"]
        total += weights.description * feats["description"]
        total += weights.headings * feats["headings"]
        total += weights.phrase * feats["phrase"]
        total += weights.url * feats["url"]
        total -= weights.thin * feats["thin"]

        item = dict(result)
        item["base_score"] = result.get("score", 0.0)
        item["score"] = total
        item["_dedup_key"] = (
            (meta or {}).get("content_hash")
            or (meta or {}).get("canonical_url")
            or url
        )
        scored.append((total, -position, item))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)

    output, seen = [], set()

    for _, _, item in scored:
        key = item.pop("_dedup_key")

        if weights.suppress_duplicates:
            if key in seen:
                continue

            seen.add(key)

        output.append(item)

    return output[:limit] if limit else output


# ---------------- evaluation ----------------

def ndcg_at_k(ranked_urls, grades, k=10):
    """``grades`` maps url -> graded relevance (0 = not relevant)."""
    def dcg(values):
        return sum(v / log2(i + 2) for i, v in enumerate(values))

    gains = [grades.get(url, 0) for url in ranked_urls[:k]]
    ideal = sorted(grades.values(), reverse=True)[:k]
    best = dcg(ideal)

    return dcg(gains) / best if best > 0 else 0.0


def reciprocal_rank(ranked_urls, grades):
    for i, url in enumerate(ranked_urls, start=1):
        if grades.get(url, 0) > 0:
            return 1.0 / i

    return 0.0


def evaluate(rank_fn, judgments, k=10):
    """``rank_fn(query) -> list of urls``; judgments: {query: {url: grade}}."""
    if not judgments:
        return {"ndcg": 0.0, "mrr": 0.0, "queries": 0}

    ndcgs, rrs = [], []

    for query, grades in judgments.items():
        ranked = rank_fn(query)
        ndcgs.append(ndcg_at_k(ranked, grades, k))
        rrs.append(reciprocal_rank(ranked, grades))

    return {
        "ndcg": sum(ndcgs) / len(ndcgs),
        "mrr": sum(rrs) / len(rrs),
        "queries": len(judgments),
    }


def split_judgments(judgments, train_fraction=0.7, seed=13):
    queries = sorted(judgments)
    random.Random(seed).shuffle(queries)
    cut = max(1, int(len(queries) * train_fraction))
    train = {q: judgments[q] for q in queries[:cut]}
    valid = {q: judgments[q] for q in queries[cut:]}
    return train, valid


def tune_weights(
    candidates,
    judgments,
    metadata_lookup,
    grid=(0.0, 0.05, 0.1, 0.2, 0.4, 0.8),
    start=None,
    passes=2,
    k=10,
    min_gain=0.01,
    train_fraction=0.7,
    seed=13
):
    """Coordinate-ascent weight search with a held-out validation split.

    ``candidates``: {query: [result dicts from the existing hybrid search]}.
    Returns a report; ``accepted`` is True only if the tuned weights beat
    the baseline on the VALIDATION queries by at least ``min_gain`` nDCG.
    """
    train, valid = split_judgments(judgments, train_fraction, seed)

    def score(weights, subset):
        def rank_fn(query):
            ranked = rerank(
                query, candidates.get(query, []), metadata_lookup, weights
            )
            return [r["url"] for r in ranked]

        return evaluate(rank_fn, subset, k)["ndcg"]

    baseline = start or RankingWeights()
    best = baseline
    best_train = score(best, train)

    for _ in range(passes):
        for name in ("title", "description", "headings", "phrase", "url", "thin"):
            for value in grid:
                trial = replace(best, **{name: value})
                trial_score = score(trial, train)

                if trial_score > best_train + 1e-9:
                    best, best_train = trial, trial_score

    eval_set = valid or train
    baseline_valid = score(RankingWeights(), eval_set)
    tuned_valid = score(best, eval_set)

    return {
        "weights": best,
        "train_ndcg": best_train,
        "baseline_validation_ndcg": baseline_valid,
        "tuned_validation_ndcg": tuned_valid,
        "accepted": tuned_valid >= baseline_valid + min_gain,
        "validation_queries": len(valid),
    }
