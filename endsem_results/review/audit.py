"""Independent end-semester audit. Run from any directory with Python, pandas, NumPy, PyArrow and scikit-learn."""
import argparse
import csv
import json
from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
from random import Random

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, auc, average_precision_score, confusion_matrix, f1_score,
    precision_recall_curve, precision_recall_fscore_support, roc_auc_score,
    silhouette_score,
)

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "endsem_results"
SOURCE = ROOT / "BigQueryExports"
TABLES = ROOT / "outputs" / "tables"
DATA = RESULTS / "data"
SPLITS = ("train", "validation", "test")
TASK = ["collection_id", "instance_index"]
EPISODE = TASK + ["episode_id"]
REQUEST = ["req_cpus", "req_mem"]
USAGE = ["avg_cpus", "avg_mem"]
FEATURES = ["priority", "scheduling_class", "scheduler", "vertical_scaling", "is_child_job", "has_machine_limit"]
TERMINAL = {5: "FAIL", 6: "FINISH", 7: "KILL", 8: "LOST"}
FIRST = 600_000_000
INF = 2**63 - 1


def result(path):
    return json.loads((RESULTS / path).read_text(encoding="utf-8"))


def records(path):
    with path.open(newline="", encoding="utf-8") as stream:
        yield from csv.DictReader(stream)


def close(expected, actual):
    np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-11)


def period(time, boundaries):
    return SPLITS[bisect_right(boundaries, time)]


def read_baskets():
    baskets = {}
    for row in records(TABLES / "02_job_level_features.csv"):
        items = {
            "Tier": row["priority_tier"],
            "SchedClass": row["scheduling_class"],
            "AutoScale": {"1": "OFF", "2": "CONSTRAINED", "3": "FULLY_AUTOMATED"}.get(row["vertical_scaling"], "Unknown"),
            "Scheduler": "Batch" if row["scheduler"] == "1" else "Default",
            "Hierarchy": "Child" if row["is_child_job"] == "1" else "Root",
            "Limit": "MachineLimit" if row["has_machine_limit"] == "1" else "NoLimit",
            "Fleet": row["task_count_bin"], "CPUReq": row["cpu_req_bin"],
            "MemReq": row["mem_req_bin"], "Outcome": row["outcome"],
        }
        basket = {f"{key}={value}" for key, value in items.items() if value}
        for flag, name in (("has_task_eviction", "TaskEviction"), ("has_task_fail", "TaskFailure")):
            if row[flag] == "1":
                basket.add(f"Symptom={name}")
        key = int(row["collection_id"])
        assert key not in baskets
        baskets[key] = tuple(sorted(basket))
    return baskets


def count_basket_subsets(baskets, minimum, max_length=None):
    singletons = Counter(item for basket in baskets for item in basket)
    compressed = Counter(tuple(item for item in basket if singletons[item] >= minimum) for basket in baskets)
    counts = Counter()
    for basket, multiplicity in compressed.items():
        cap = len(basket) if max_length is None else min(len(basket), max_length)
        for size in range(1, cap + 1):
            for itemset in combinations(basket, size):
                counts[itemset] += multiplicity
    return {itemset: count for itemset, count in counts.items() if count >= minimum}


def exported_counts(path):
    return {tuple(sorted(json.loads(row["items"]))): int(row["support_count"]) for row in records(RESULTS / "association" / path)}


def association():
    baskets = read_baskets()
    prepared = pd.read_parquet(DATA / "job_baskets")
    assert baskets == dict(zip(prepared.collection_id, prepared["items"].map(lambda x: tuple(sorted(x)))))
    reference = result("association/summary.json")
    minimum = min(row["min_support_count"] for row in reference["benchmark"])
    capped = count_basket_subsets(baskets.values(), minimum, 3)
    run_counts = {}
    for row in reference["benchmark"]:
        pct = round(row["min_support"] * 100)
        limit = (len(baskets) * pct + 99) // 100
        counts = {items: count for items, count in capped.items() if count >= limit}
        assert limit == row["min_support_count"] and len(counts) == row["itemsets"]
        assert counts == exported_counts(f"itemsets_{pct:02d}pct_max3.csv")
        run_counts[f"{pct}%"] = dict(sorted(Counter(map(len, counts)).items()))

    full = count_basket_subsets(baskets.values(), reference["uncapped_10pct"]["min_support_count"])
    assert full == exported_counts("itemsets_10pct_uncapped.csv")
    closed, maximal = {}, {}
    for items, count in full.items():
        extensions = [full[other] for other in full if len(other) == len(items) + 1 and set(items).issubset(other)]
        if count not in extensions:
            closed[items] = count
        if not extensions:
            maximal[items] = count
    assert closed == exported_counts("closed_10pct.csv")
    assert maximal == exported_counts("maximal_10pct.csv")

    rules = []
    for items, joint in capped.items():
        if len(items) < 2:
            continue
        for outcome in ("Outcome=KILL", "Outcome=FAIL"):
            if outcome in items:
                condition = tuple(item for item in items if item != outcome)
                lift = Fraction(joint * len(baskets), capped[condition] * capped[(outcome,)])
                rules.append((-lift, -joint, condition, outcome))
    lift, joint, condition, outcome = min(rules)
    expected = reference["outcome_rule"]
    assert list(condition) == expected["antecedent"] and outcome == expected["consequent"]
    assert -joint == expected["joint_count"]
    assert capped[condition] == expected["antecedent_count"]
    assert capped[(outcome,)] == expected["consequent_count"]
    close(expected["lift"], -float(lift))
    close(expected["confidence"], -joint / capped[condition])
    close(expected["support"], -joint / len(baskets))
    return {
        "baskets": len(baskets), "capped_counts_by_length": run_counts,
        "uncapped_10pct": len(full), "closed_10pct": len(closed), "maximal_10pct": len(maximal),
        "rule_counts": {"antecedent": capped[condition], "consequent": capped[(outcome,)], "joint": -joint},
        "rule_lift": -float(lift),
    }


def jobs():
    boundaries = result("data/audit.json")["job_boundaries_us"]
    grouped = defaultdict(list)
    for row in records(SOURCE / "collection_events_s.csv"):
        grouped[int(row["collection_id"])].append((int(row["time"]), int(row["type"]), row))

    expected, eligible = {}, 0
    for job, events in grouped.items():
        start = min((time for time, kind, _ in events if kind == 0), default=INF)
        end = max(time for time, _, _ in events)
        if not FIRST <= start <= end < INF:
            continue
        endings = {kind for time, kind, _ in events if time == end and kind in TERMINAL}
        if len(endings) != 1:
            continue
        submissions = {
            (row["user"], *(row[name] for name in FEATURES[:4]), bool(row["parent_collection_id"]), bool(row["max_per_machine"]))
            for time, kind, row in events if time == start and kind == 0
        }
        if len(submissions) != 1:
            continue
        user, priority, sched_class, scheduler, autoscale, child, limit = next(iter(submissions))
        if not all((user, priority, sched_class, scheduler, autoscale)):
            continue
        kind = next(iter(endings))
        eligible += 1
        if period(start, boundaries) == period(end, boundaries):
            expected[job] = (start, end, period(start, boundaries), int(kind != 6), TERMINAL[kind],
                             user, float(priority), float(sched_class), float(scheduler), float(autoscale), child, limit)
    prepared = pd.read_parquet(DATA / "job_examples")
    actual = {int(row[0]): row[1:] for row in prepared.itertuples(index=False, name=None)}
    assert len(actual) == len(prepared)
    assert expected == actual
    assert eligible == result("data/audit.json")["job_before_boundary_purge"]
    assert all(prepared.loc[prepared.split.eq(a), "terminal_time"].max() < prepared.loc[prepared.split.eq(b), "submit_time"].min()
               for a, b in zip(SPLITS, SPLITS[1:]))
    seen = set(prepared.loc[prepared.split.eq("train"), "user"])
    holdout = prepared.loc[prepared.split.eq("test")]
    return {
        "eligible_before_boundary_purge": eligible, "boundary_purges": eligible - len(prepared),
        "split_and_outcomes": {s: dict(prepared.loc[prepared.split.eq(s), "outcome"].value_counts()) for s in SPLITS},
        "unseen_test_jobs": int((~holdout.user.isin(seen)).sum()),
    }


def window_rows():
    windows = pd.read_parquet(DATA / "task_windows").sort_values(TASK + ["start_time"], ignore_index=True)
    boundaries = result("data/audit.json")["window_boundaries_us"]
    assert not windows.duplicated(TASK + ["start_time"]).any()
    assert (windows.end_time > windows.start_time).all()
    assert windows.split.to_list() == [period(t, boundaries) for t in windows.start_time]
    assert windows.split.to_list() == [period(t - 1, boundaries) for t in windows.end_time]
    assert (windows[REQUEST] > 0).all(axis=None) and (windows[USAGE] >= 0).all(axis=None)
    close((windows.end_time - windows.start_time) / 1e6, windows.duration_s)
    return windows


def raw_sample(windows):
    published = result("optimization/summary.json")["timeline"]
    rng = Random(42)
    eligible_keys = set(windows[TASK].itertuples(index=False, name=None))
    historical = pd.read_csv(TABLES / "02_task_level_features.csv", usecols=TASK)
    rejected_keys = set(historical[TASK].itertuples(index=False, name=None)) - eligible_keys
    sample = set(rng.sample(sorted(eligible_keys), 384))
    sample.update(rng.sample(sorted(rejected_keys), min(len(rejected_keys), 128)))
    sample.add(tuple(published[name] for name in TASK))
    filtered = windows.loc[pd.MultiIndex.from_frame(windows[TASK]).isin(sample)]
    raw_usage, raw_events = defaultdict(set), defaultdict(lambda: defaultdict(list))
    with (SOURCE / "instance_usage_s.csv").open(newline="", encoding="utf-8") as stream:
        rows = csv.reader(stream)
        next(rows)
        for start, end, job, index, machine, cpu, ram, *_ in rows:
            key = int(job), int(index)
            if key in sample and all((start, end, machine, cpu, ram)):
                raw_usage[key].add((int(start), int(end), int(machine), float(cpu), float(ram)))
    with (SOURCE / "instance_events_s.csv").open(newline="", encoding="utf-8") as stream:
        rows = csv.reader(stream)
        next(rows)
        for time, kind, job, index, machine, _, _, cpu, ram, *_ in rows:
            key = int(job), int(index)
            if key in sample and time:
                raw_events[key][int(time)].append((int(kind), machine, cpu, ram))
    boundaries = result("data/audit.json")["window_boundaries_us"]
    exported = {key: list(group[["start_time", "end_time", "machine_id", *USAGE, *REQUEST, "episode_id"]]
                          .itertuples(index=False, name=None)) for key, group in filtered.groupby(TASK)}
    mismatches = []
    checks = Counter()
    teardown_samples = []
    for key in sorted(sample):
        data = raw_events[key]
        stamps = sorted(data)
        valid = sorted(row for row in raw_usage[key] if FIRST <= row[0] < row[1] < INF and min(row[2:]) >= 0)
        rebuilt = []
        candidate_index = 0
        previous_max_end = 0
        previous = None
        lifecycle = {time: i for i, time in enumerate(
            (t for t in stamps if any(e[0] in {0, 3, 4, 5, 6, 7, 8} for e in data[t])), start=1)}
        resets = sorted(lifecycle)
        for i, entry in enumerate(valid):
            start, end, machine, cpu, ram = entry
            overlap = start < previous_max_end or (i + 1 < len(valid) and valid[i + 1][0] < end)
            previous_max_end = max(previous_max_end, end)
            idx = bisect_right(stamps, start) - 1
            if overlap or idx < 0 or (idx + 1 < len(stamps) and stamps[idx + 1] < end):
                continue
            state = data[stamps[idx]]
            previous_types = {e[0] for e in state}
            req_cpu = {float(e[2]) for e in state if e[2]}
            req_ram = {float(e[3]) for e in state if e[3]}
            if len(req_cpu) != 1 or len(req_ram) != 1:
                continue
            req_cpu, req_ram = next(iter(req_cpu)), next(iter(req_ram))
            if min(req_cpu, req_ram) <= 0 or period(start, boundaries) != period(end - 1, boundaries):
                continue
            if previous_types & {4, 5, 6, 7, 8}:
                checks["rejected_teardown"] += 1
                if len(teardown_samples) < 5:
                    teardown_samples.append([*key, start, stamps[idx], sorted(previous_types)])
                continue
            if not previous_types & {3, 10}:
                checks["rejected_missing_active_event"] += 1
                continue
            hosts = {int(e[1]) for e in state if e[0] in {3, 10} and e[1]}
            if hosts and hosts != {machine}:
                checks["rejected_placement_disagreement"] += 1
                continue
            lifecycle_id = bisect_right(resets, start)
            if previous != (start, machine, lifecycle_id):
                candidate_index += 1
            previous = end, machine, lifecycle_id
            checks["matched_windows"] += 1
            if not hosts:
                checks["matched_unrecorded_event_machine"] += 1
            if start == stamps[idx]:
                checks["same_time_asof"] += 1
            if idx + 1 < len(stamps) and stamps[idx + 1] == end:
                checks["event_exactly_at_end"] += 1
            rebuilt.append((*entry, req_cpu, req_ram, candidate_index))
        observed = exported.get(key, [])
        if rebuilt != observed:
            mismatches.append(key)
    assert not mismatches, mismatches[:10]
    return {"tasks": len(sample), "sampled_tasks_with_retained_windows": len(exported),
            **checks, "rejected_teardown_asof_examples": teardown_samples}
def classification():
    summary = result("classification/summary.json")
    examples = pd.read_parquet(DATA / "job_examples")
    train, test = (examples.loc[examples.split.eq(split)].copy() for split in ("train", "test"))
    close(summary["preprocessing"]["priority_training_mean"], train.priority.mean())
    close(summary["preprocessing"]["priority_training_sample_std"], train.priority.std(ddof=1))
    test["seen_user"] = test.user.isin(train.user)
    evidence = pd.read_csv(RESULTS / "classification" / "test_predictions.csv", float_precision="round_trip")
    assert not evidence.duplicated(["model", "collection_id"]).any()
    assert set(evidence.model) == set(summary["test"])
    evidence = evidence.merge(test[["collection_id", "label", "outcome", "submit_time", "seen_user"]],
                              on=["collection_id", "label", "outcome", "submit_time", "seen_user"], validate="many_to_one")
    assert len(evidence) == len(test) * len(summary["test"])
    assert (evidence.prediction == evidence[["score_finish", "score_non_finish"]].to_numpy().argmax(axis=1)).all()
    close(np.ones(len(evidence)), evidence.score_finish + evidence.score_non_finish)
    reproduced = {}
    for model, frame in evidence.groupby("model"):
        assert len(frame) == len(test)
        reference = summary["test"][model]
        for name, group, metric in (
            ("all", frame, reference["metrics"]),
            ("seen", frame.loc[frame.seen_user], reference["by_user"]["seen"]),
            ("unseen", frame.loc[~frame.seen_user], reference["by_user"]["unseen"]),
        ):
            labels, predictions = group.label, group.prediction
            cm = confusion_matrix(labels, predictions, labels=[0, 1])
            assert cm.tolist() == metric["confusion_matrix"]
            close(metric["accuracy"], accuracy_score(labels, predictions))
            close(metric["macro_f1"], f1_score(labels, predictions, labels=[0, 1], average="macro", zero_division=0))
            close(metric["specificity"], cm[0, 0] / cm[0].sum())
            p, r, _ = precision_recall_curve(labels, group.rank_score)
            close(metric["roc_auc"], roc_auc_score(labels, group.rank_score))
            close(metric["pr_auc"], auc(r, p))
            close(metric["average_precision"], average_precision_score(labels, group.rank_score))
            precision, recall, f1, support = precision_recall_fscore_support(
                labels, predictions, labels=[0, 1], zero_division=0)
            for label, class_name in enumerate(("FINISH", "NON_FINISH")):
                expected = metric["per_class"][class_name]
                opposite = 1 - label
                close([expected[key] for key in ("precision", "recall", "f1", "support", "specificity")],
                      [precision[label], recall[label], f1[label], support[label], cm[opposite, opposite] / cm[opposite].sum()])
            if name == "all":
                reproduced[model] = {key: metric[key] for key in ("confusion_matrix", "accuracy", "macro_f1", "specificity", "roc_auc", "pr_auc")}
    for split in ("validation", "test"):
        target = examples.loc[examples.split.eq(split), "label"].value_counts().sort_index().tolist()
        for report in summary[split].values():
            m = np.array(report["metrics"]["confusion_matrix"])
            assert m.sum(axis=1).tolist() == target
            close(report["metrics"]["macro_f1"], np.mean((2 * m.diagonal()) / (m.sum(axis=0) + m.sum(axis=1))))
    validation_mlp = {name: row["metrics"]["macro_f1"] for name, row in summary["validation"].items() if name.startswith("MLP")}
    assert summary["selected_mlp"] == max(validation_mlp, key=validation_mlp.get)
    selected = evidence.loc[evidence.model.eq(summary["selected_mlp"])].sort_values(["submit_time", "collection_id"])
    assert selected.loc[selected.label.eq(1) & selected.prediction.eq(1), "collection_id"].iloc[0] == summary["examples"]["first_correct_positive"]["collection_id"]
    assert selected.loc[selected.label.ne(selected.prediction), "collection_id"].iloc[0] == summary["examples"]["first_misclassified"]["collection_id"]
    train_inputs = set(train[FEATURES].itertuples(index=False, name=None))
    for row in summary["one_feature_sensitivity"]:
        source = test.loc[test.collection_id.eq(row["collection_id"]), FEATURES].iloc[0]
        assert source[row["feature"]] == row["from_value"]
        source[row["feature"]] = row["to_value"]
        assert tuple(source) in train_inputs
    return {"selected_mlp": summary["selected_mlp"], "validation_mlp_macro_f1": validation_mlp,
            "test_prediction_rows": len(evidence), "test_metrics": reproduced}


def cluster(windows):
    summary = result("clustering/summary.json")
    f = summary["features"]
    profiles = pd.read_parquet(DATA / "task_profiles").sort_values(EPISODE, ignore_index=True)
    early = windows.groupby(EPISODE, sort=False).head(3).copy()
    for use, req, name in zip(USAGE, REQUEST, ("cpu", "mem")):
        early[f"{name}_ratio"] = early[use] / early[req]
    g = early.groupby(EPISODE)
    count = g.size()
    complete = g.agg(cutoff_time=("end_time", "max"),
                     cpu_ratio_mean=("cpu_ratio", "mean"), cpu_ratio_std=("cpu_ratio", lambda s: s.std(ddof=0)),
                     mem_ratio_mean=("mem_ratio", "mean"), mem_ratio_std=("mem_ratio", lambda s: s.std(ddof=0)))
    first = (complete.loc[count.eq(3)].reset_index().sort_values("cutoff_time")
             .drop_duplicates(TASK).sort_values(EPISODE, ignore_index=True))
    assert first[EPISODE + ["cutoff_time"]].equals(profiles[EPISODE + ["cutoff_time"]])
    close(first[f], profiles[f])

    boundaries = result("data/audit.json")["profile_boundaries_us"]
    assert profiles.split.to_list() == [period(t, boundaries) for t in profiles.cutoff_time]
    tie = profiles.loc[profiles.cutoff_time.eq(boundaries[1])]
    train = profiles.loc[profiles.split.eq("train"), f]
    mean, sd = train.mean().to_numpy(), train.std(ddof=1).to_numpy()
    close(mean, [summary["scaler_training_mean"][name] for name in f])
    close(sd, [summary["scaler_training_sample_std"][name] for name in f])
    centers = np.array([[p["training_center_scaled"][name] for name in f] for p in summary["profiles"]])
    valid, test = (profiles.loc[profiles.split.eq(split)].copy() for split in ("validation", "test"))
    selected = summary["selected"]

    def compare_assignments(split, raw):
        assigned = pd.read_csv(RESULTS / "clustering" / f"{split}_assignments.csv",
                               float_precision="round_trip").sort_values(EPISODE, ignore_index=True)
        assert assigned[EPISODE + ["cutoff_time"]].equals(raw[EPISODE + ["cutoff_time"]].reset_index(drop=True))
        close(assigned[f], raw[f])
        x = (raw[f].to_numpy() - mean) / sd
        labels = assigned.cluster.to_numpy()
        distances = np.linalg.norm(x - centers[labels], axis=1)
        close(assigned.distance_to_center_scaled_euclidean, distances)
        return x, labels, np.square(distances).sum()

    vx, vl, valid_wssse = compare_assignments("validation", valid)
    tx, tl, test_wssse = compare_assignments("test", test)
    close(selected["validation_wssse"], valid_wssse)
    root_singleton = None
    if selected["algorithm"] == "K-means":
        for x, labels in ((vx, vl), (tx, tl)):
            np.testing.assert_array_equal(np.square(x[:, None, :] - centers).sum(axis=2).argmin(axis=1), labels)
    elif len(centers) == 3:
        # Three leaves give three possible root splits. The standardization centers
        # the training data, so the fitted root's mean identifies the leaf weights.
        weights = np.linalg.lstsq(np.vstack([centers.T, np.ones(3)]), [0, 0, 0, 0, 1], rcond=None)[0]
        close(np.zeros(len(f)), weights @ centers)
        np.testing.assert_allclose(weights * len(train), np.round(weights * len(train)), atol=1e-8, rtol=0)

        def route(x, singleton):
            pair = [i for i in range(3) if i != singleton]
            pair_root = np.average(centers[pair], axis=0, weights=weights[pair])
            d = np.square(x[:, None, :] - centers).sum(axis=2)
            root_d = np.square(x - pair_root).sum(axis=1)
            return np.where(d[:, singleton] < root_d, singleton, np.array(pair)[d[:, pair].argmin(axis=1)])

        possible = [singleton for singleton in range(3) if np.array_equal(route(vx, singleton), vl)]
        assert len(possible) == 1
        root_singleton = possible[0]
        np.testing.assert_array_equal(route(tx, root_singleton), tl)
    valid_silhouette = silhouette_score(vx, vl, metric="sqeuclidean", working_memory=64)
    test_silhouette = silhouette_score(tx, tl, metric="sqeuclidean", working_memory=64)
    close(selected["validation_silhouette"], valid_silhouette)
    close(summary["test"]["silhouette"], test_silhouette)
    close(summary["test"]["wssse"], test_wssse)
    test["cluster"] = tl
    raw = pd.read_csv(TABLES / "02_task_level_features.csv",
                      usecols=TASK + ["cpu_util_ratio", "mem_util_ratio", "is_slack_hog"])
    joined = test.merge(raw, on=TASK, validate="one_to_one")
    assert len(joined) == len(test)
    cpu_slack, mem_slack = joined.cpu_util_ratio.lt(.2), joined.mem_util_ratio.lt(.2)
    assert (joined.is_slack_hog == (cpu_slack | mem_slack)).all()
    joined["category"] = np.select([cpu_slack & mem_slack, cpu_slack, mem_slack], ["both", "cpu_only", "ram_only"], default="neither")
    test_sizes = list(np.bincount(tl, minlength=len(centers)))
    for c, (profile, retro) in enumerate(zip(summary["profiles"], summary["retrospective"]["test_crosstab"])):
        subset = test.loc[test.cluster.eq(c)]
        assert profile["test_rows"] == retro["test_rows"] == test_sizes[c]
        if not len(subset):
            assert profile["test_median"] is None and profile["test_mean"] is None
            continue
        close(subset[f].median(), [profile["test_median"][name] for name in f])
        close(subset[f].mean(), [profile["test_mean"][name] for name in f])
        these_x = tx[tl == c]
        distances = np.linalg.norm(these_x - centers[c], axis=1)
        example = subset.iloc[distances.argmin()]
        assert example[EPISODE].tolist() == [profile["nearest_real_task"][name] for name in EPISODE]
        close(distances.min(), profile["nearest_real_task"]["distance_to_center_scaled_euclidean"])
        actual = joined.loc[joined.cluster.eq(c), "category"].value_counts()
        assert all(actual.get(name, 0) == retro[name] for name in ("both", "cpu_only", "ram_only", "neither"))
    candidate = min((row for row in summary["validation_grid"] if row["eligible"]),
                    key=lambda row: (-row["mean_validation_silhouette"], row["k"], -row["mean_validation_pairwise_ari"], row["algorithm"]))
    assert (candidate["algorithm"], candidate["k"]) == (selected["algorithm"], selected["k"])
    valid_jobs = valid.collection_id.value_counts()
    test_jobs = test.collection_id.value_counts()
    return {
        "recomputed_profiles": len(profiles), "validation_boundary_tied_profiles": len(tie),
        "tied_distinct_jobs": tie.collection_id.nunique(), "tied_largest_job_count": int(tie.collection_id.value_counts().iloc[0]),
        "tied_largest_job": int(tie.collection_id.value_counts().index[0]),
        "validation_distinct_jobs": len(valid_jobs), "test_distinct_jobs": len(test_jobs),
        "validation_largest_two_job_tasks": int(valid_jobs.iloc[:2].sum()),
        "test_largest_three_job_tasks": int(test_jobs.iloc[:3].sum()),
        "jobs_shared_between_validation_and_test": len(set(valid_jobs.index).intersection(test_jobs.index)),
        "selected_root_singleton_child": root_singleton, "validation_silhouette": valid_silhouette,
        "test_silhouette": test_silhouette, "test_wssse": test_wssse, "test_sizes": test_sizes,
    }


def replay(windows, split):
    cohort = windows.loc[windows.split.eq(split)].reset_index(drop=True)
    n = len(cohort)
    duration = cohort.duration_s.to_numpy()
    original, used = (cohort[cols].to_numpy() for cols in (REQUEST, USAGE))
    context = EPISODE + ["machine_id"]
    reset = (cohort[context].ne(cohort[context].shift()).any(axis=1) | cohort.start_time.ne(cohort.end_time.shift())).to_numpy()
    position = np.arange(n) - np.maximum.accumulate(np.where(reset, np.arange(n), 0))
    denominator = duration @ original
    baseline = (used > original).sum(axis=0)
    ref = pd.read_csv(RESULTS / "optimization" / f"{split}_policies.csv", float_precision="round_trip")
    computed = []
    cached = {}
    for row in ref.itertuples(index=False):
        advice = original.copy()
        warm = np.zeros(n, dtype=bool)
        if row.mode == "fixed":
            advice *= .75
        elif row.mode == "trailing":
            lookback = int(row.lookback)
            if lookback not in cached:
                # Column i is the ith actual usage preceding the recommendation.
                history = np.lib.stride_tricks.sliding_window_view(used, lookback, axis=0)[:-1]
                active = np.flatnonzero(position >= lookback)
                cached[lookback] = active, np.sort(history[active - lookback], axis=2)
            active, history = cached[lookback]
            rank, leftover = divmod((lookback - 1) * int(row.percentile), 100)
            p = history[:, :, rank].copy()
            if leftover:
                p += (history[:, :, rank + 1] - p) * leftover / 100
            advice[active] = np.minimum(original[active], p * (1 + np.array([row.cpu_headroom_pct, row.mem_headroom_pct]) / 100))
            warm = position < lookback
        else:
            assert row.mode == "original"
        delta = np.maximum(used - advice, 0)
        excess = delta > 0
        count = excess.sum(axis=0)
        saved = duration @ (original - advice)
        changes = (count - baseline) / n
        duration_rate = duration @ excess / duration.sum()
        means = np.divide(delta.sum(axis=0), count, out=np.zeros(2), where=count > 0)
        feasible = bool(np.all(100 * (count - baseline) <= n))
        assert feasible == row.feasible
        assert n == row.windows and warm.sum() == row.warmup_windows
        close(row.duration_s, duration.sum())
        close(row.warmup_rate, warm.mean())
        close(row.warmup_duration_fraction, duration[warm].sum() / duration.sum())
        for metric, value in {
            "original_request_seconds": denominator, "saved_request_seconds": saved, "savings": saved / denominator,
            "exceedances": count, "exceedance_rate": count / n, "duration_weighted_exceedance_rate": duration_rate,
            "mean_positive_exceedance": means, "max_exceedance": delta.max(axis=0), "exceedance_usage_seconds": duration @ delta,
            "excess_rate": changes,
        }.items():
            close([getattr(row, f"{r}_{metric}") for r in ("cpu", "mem")], value)
        objective = (saved / denominator).mean()
        close(row.objective, objective)
        computed.append({"name": row.name, "code": None if pd.isna(row.code) else int(row.code),
                         "feasible": feasible, "objective": objective, "exceeds": count.tolist(),
                         "savings": (saved / denominator).tolist(), "excess_rates": changes.tolist()})
    if split == "test":
        published = result("optimization/summary.json")["timeline"]
        same_episode = (cohort[EPISODE] == [published[name] for name in EPISODE]).all(axis=1)
        trace = pd.read_csv(RESULTS / "optimization" / "timeline.csv", float_precision="round_trip")
        expected = cohort.loc[same_episode].head(len(trace))
        assert trace.start_time_us.tolist() == expected.start_time.tolist()
        assert trace.end_time_us.tolist() == expected.end_time.tolist()
        close(trace[["actual_cpu", "actual_mem"]], expected[USAGE])
        close(trace[["ga_selected_cpu", "ga_selected_mem"]], advice[expected.index])
    return computed


def optimization(windows):
    summary = result("optimization/summary.json")
    validation, test = (replay(windows, split) for split in ("validation", "test"))
    feasible = [row for row in validation if row["code"] is not None and row["feasible"]]
    best = min(feasible, key=lambda row: (-row["objective"], sum(row["exceeds"]), row["code"]))
    assert len(feasible) == summary["feasible_candidates"]
    assert best["code"] == summary["validation_exhaustive_optimum"]["code"]
    close(best["objective"], summary["validation_exhaustive_optimum"]["objective"])
    assert test[-1]["code"] == summary["selection"]["code"]
    grid = summary["policy_grid"]
    lookback, percentile, ch, mh = list(product(
        grid["lookbacks"], grid["percentiles"], grid["cpu_headroom_pct"], grid["mem_headroom_pct"]))[test[-1]["code"]]
    assert (lookback, percentile, ch, mh) == tuple(summary["selection"][key] for key in ("lookback", "percentile", "cpu_headroom_pct", "mem_headroom_pct"))
    history = pd.read_csv(RESULTS / "optimization" / "ga_generations.csv")
    settings = summary["genetic_search"]
    code_scores = {v["code"]: v for v in validation if v["code"] is not None}
    original = validation[0]

    def fitness(code):
        candidate = code_scores[code]
        violation = sum(max(0, 100 * (a - b) - summary["validation_windows"])
                        for a, b in zip(candidate["exceeds"], original["exceeds"]))
        return violation, -candidate["objective"], sum(candidate["exceeds"]), code

    for winner in summary["genetic_search"]["winners"]:
        decisions = history.loc[history.seed.eq(winner["seed"])].sort_values("generation")
        assert decisions.generation.tolist() == list(range(settings["generations"] + 1))
        assert decisions.unique_candidates_seen.is_monotonic_increasing
        assert decisions.iloc[-1].best_code == winner["candidate_code"]
        assert decisions.iloc[-1].unique_candidates_seen == winner["unique_candidates_seen"]
        rng = Random(winner["seed"])
        bits = settings["chromosome_bits"]
        size = settings["population"]
        population = rng.sample(sorted(code_scores), size)
        visited = set()
        for decision in decisions.itertuples(index=False):
            visited.update(population)
            elite = min(population, key=fitness)
            assert decision.best_code == elite and decision.unique_candidates_seen == len(visited)
            row = code_scores[elite]
            assert row["feasible"] == decision.best_feasible
            close(row["objective"], decision.best_objective)
            if decision.generation == settings["generations"]:
                break
            offspring = [elite]
            while len(offspring) < size:
                contestants = (rng.sample(population, settings["tournament_size"]) for _ in range(2))
                a, b = (min(tournament, key=fitness) for tournament in contestants)
                if rng.random() < settings["crossover_probability"]:
                    place = 2 ** rng.randrange(1, bits)
                    a, b = (a // place * place + b % place, b // place * place + a % place)
                for child in (a, b):
                    mutation = sum(2 ** i for i in range(bits) if rng.random() < settings["bit_mutation_probability"])
                    offspring.append(child ^ mutation)
            population = offspring[:size]
    return {"validation_candidates": len(validation) - 3, "feasible_candidates": len(feasible),
            "exhaustive_best": best, "test_policies": test}


def report():
    from pypdf import PdfReader

    original = PdfReader(ROOT / "Team32_MidSemreview.pdf")
    part_two = PdfReader(RESULTS / "Part_II_Endsem.pdf")
    combined = PdfReader(RESULTS / "Team32_Endsem_Report.pdf")
    assert len(combined.pages) == len(original.pages) + len(part_two.pages)
    for before, after in zip([*original.pages, *part_two.pages], combined.pages):
        assert before.extract_text() == after.extract_text()
        assert before.mediabox == after.mediabox
        assert before.get_contents().get_data() == after.get_contents().get_data()
    text = " ".join(" ".join(page.extract_text().split()) for page in part_two.pages)
    assert "An individual prediction" in text
    audit = result("data/audit.json")
    for dataset in ("job_baskets", "job_examples", "task_windows", "task_profiles"):
        assert f"{audit[dataset]['rows']:,}" in text
    assoc = result("association/summary.json")
    for key in ("itemsets", "closed", "maximal"):
        assert f"{assoc['uncapped_10pct'][key]:,}" in text
    c = result("classification/summary.json")
    assert c["selected_mlp"] in text
    selected_model = c["test"][c["selected_mlp"]]["metrics"]
    assert f"{selected_model['macro_f1']:.3f}" in text
    k = result("clustering/summary.json")
    assert f"{k['selected']['validation_silhouette']:.3f}" in text
    assert f"{k['test']['silhouette']:.3f}" in text
    o = result("optimization/summary.json")
    policy = o["test"][-1]
    assert all(f"{policy[name] * 100:.2f}%" in text for name in ("cpu_savings", "mem_savings"))
    assert f"{o['test_windows']:,}" in text
    return {"combined_pages": len(combined.pages), "original_pages": len(original.pages),
            "part_ii_pages": len(part_two.pages), "identical_page_streams": len(combined.pages)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checks", nargs="*", metavar="CHECK")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    windows = None
    functions = {"association": association, "jobs": jobs, "asof": lambda: raw_sample(windows),
                 "classification": classification, "clustering": lambda: cluster(windows),
                 "optimization": lambda: optimization(windows), "report": report}
    checks = args.checks or list(functions)
    if any(check not in functions for check in checks):
        parser.error(f"Available checks: {', '.join(functions)}")
    if {"asof", "clustering", "optimization"}.intersection(checks):
        windows = window_rows()
    output = {}
    for check in checks:
        print(f"Checking {check}", flush=True)
        output[check] = functions[check]()
    formatted = json.dumps(output, indent=2, default=lambda value: value.item())
    if args.output:
        args.output.write_text(formatted + "\n", encoding="utf-8")
    print(formatted, flush=True)


if __name__ == "__main__":
    main()
