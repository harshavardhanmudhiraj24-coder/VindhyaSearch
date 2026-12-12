import math

from engine.rerank import (
    RankingWeights,
    evaluate,
    field_features,
    ndcg_at_k,
    reciprocal_rank,
    rerank,
    split_judgments,
    tokenize,
    tune_weights,
)


def meta_lookup(table):
    return lambda url: table.get(url)


def results(*pairs):
    return [{"url": u, "score": s} for u, s in pairs]


def test_tokenize_keeps_indic_scripts_intact():
    assert tokenize("భౌతిక శాస్త్రం, परिचय-भौतिकी!") == [
        "భౌతిక", "శాస్త్రం", "परिचय", "भौतिकी"
    ]


def test_default_weights_are_a_noop():
    base = results(("u1", 3.0), ("u2", 2.0), ("u3", 1.0))
    table = {"u3": {"title": "exact query match", "content_hash": "x3"}}

    out = rerank("exact query match", base, meta_lookup(table))

    assert [r["url"] for r in out] == ["u1", "u2", "u3"]
    assert out[0]["base_score"] == 3.0


def test_title_weight_promotes_matching_page():
    base = results(("u1", 1.0), ("u2", 0.9))
    table = {
        "u1": {"title": "campus map", "content_hash": "a"},
        "u2": {"title": "python tutorial", "content_hash": "b"},
    }

    out = rerank("python tutorial", base, meta_lookup(table), RankingWeights(title=0.5))

    assert [r["url"] for r in out] == ["u2", "u1"]


def test_phrase_description_heading_url_features():
    meta = {
        "title": "Home",
        "description": "learn linear algebra fast",
        "headings": ["Linear Algebra", "Vectors"],
    }
    feats = field_features("linear algebra", "https://a.edu/linear-algebra", meta)

    assert feats["title"] == 0.0
    assert feats["description"] == 1.0
    assert feats["headings"] == 1.0
    assert feats["phrase"] == 0.6
    assert feats["url"] == 1.0

    meta["title"] = "Linear Algebra Notes"
    assert field_features("linear algebra", "u", meta)["phrase"] == 1.0
    assert field_features("linear", "u", meta)["phrase"] == 0.0  # single word


def test_thin_page_penalty():
    base = results(("thin", 1.0), ("full", 0.95))
    table = {
        "thin": {"title": "t", "content_hash": "a", "body_length": 20},
        "full": {"title": "t", "content_hash": "b", "body_length": 5000},
    }

    out = rerank("q", base, meta_lookup(table), RankingWeights(thin=0.3))

    assert [r["url"] for r in out] == ["full", "thin"]


def test_duplicates_are_suppressed_keeping_best():
    base = results(("u1", 3.0), ("u2", 2.9), ("u3", 1.0))
    table = {
        "u1": {"content_hash": "same"},
        "u2": {"content_hash": "same"},
        "u3": {"content_hash": "other"},
    }

    out = rerank(
        "q", base, meta_lookup(table),
        RankingWeights(suppress_duplicates=True)
    )
    assert [r["url"] for r in out] == ["u1", "u3"]

    kept = rerank("q", base, meta_lookup(table), RankingWeights(suppress_duplicates=False))
    assert len(kept) == 3


def test_missing_metadata_and_empty_results_are_safe():
    assert rerank("q", [], meta_lookup({})) == []
    out = rerank("q", results(("u1", 1.0)), meta_lookup({}), RankingWeights(title=1.0))
    assert [r["url"] for r in out] == ["u1"]
    assert rerank("q", results(("u1", 1.0), ("u2", 0.5)), None, limit=1)[0]["url"] == "u1"


def test_input_results_are_not_mutated():
    base = results(("u1", 1.0))
    rerank("q", base, meta_lookup({}), RankingWeights(title=1.0))
    assert base == [{"url": "u1", "score": 1.0}]


# ---------------- metrics ----------------

def test_ndcg_known_values():
    grades = {"a": 3, "b": 2, "c": 0}

    assert ndcg_at_k(["a", "b", "c"], grades) == 1.0
    worse = ndcg_at_k(["c", "b", "a"], grades)
    expected = (2 / math.log2(3) + 3 / math.log2(4)) / (3 + 2 / math.log2(3))
    assert math.isclose(worse, expected)
    assert ndcg_at_k(["x"], {}) == 0.0


def test_reciprocal_rank_and_evaluate():
    assert reciprocal_rank(["x", "a"], {"a": 1}) == 0.5
    assert reciprocal_rank(["x"], {"a": 1}) == 0.0

    report = evaluate(lambda q: ["a"], {"q1": {"a": 1}, "q2": {"b": 1}})
    assert report["queries"] == 2
    assert report["mrr"] == 0.5
    assert evaluate(lambda q: [], {})["queries"] == 0


def test_split_is_deterministic_and_disjoint():
    judgments = {"q%d" % i: {"u": 1} for i in range(10)}
    train_a, valid_a = split_judgments(judgments, 0.7, seed=1)
    train_b, valid_b = split_judgments(judgments, 0.7, seed=1)

    assert train_a == train_b and valid_a == valid_b
    assert len(train_a) == 7 and len(valid_a) == 3
    assert not set(train_a) & set(valid_a)


# ---------------- tuning ----------------

def synthetic(queries=10, helpful=True):
    candidates, judgments, table = {}, {}, {}

    for i in range(queries):
        word = "topic%d" % i
        bad, good = "bad%d" % i, "good%d" % i
        candidates[word] = results((bad, 1.0), (good, 0.9))
        judgments[word] = {good: 2}
        table[bad] = {"title": "unrelated page", "content_hash": bad}
        table[good] = {
            "title": (word + " guide") if helpful else "unrelated page",
            "content_hash": good,
        }

    return candidates, judgments, table


def test_tuning_accepts_weights_that_improve_validation():
    candidates, judgments, table = synthetic()

    report = tune_weights(candidates, judgments, meta_lookup(table))

    assert report["accepted"] is True
    assert report["weights"].title > 0
    assert report["tuned_validation_ndcg"] > report["baseline_validation_ndcg"]
    assert report["validation_queries"] == 3


def test_tuning_rejects_when_no_signal():
    candidates, judgments, table = synthetic(helpful=False)

    report = tune_weights(candidates, judgments, meta_lookup(table))

    assert report["accepted"] is False


def test_default_weights_preserve_duplicates_and_order():
    base = results(("u1", 3.0), ("u2", 2.9), ("u3", 1.0))
    table = {
        "u1": {"content_hash": "same"},
        "u2": {"content_hash": "same"},
        "u3": {"content_hash": "other"},
    }
    out = rerank("q", base, meta_lookup(table))
    assert [r["url"] for r in out] == ["u1", "u2", "u3"]
