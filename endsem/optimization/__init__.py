"""Chronological resource-request replay, validation scoring, and genetic search."""

import csv
import json
import math
import random
from dataclasses import asdict, dataclass, replace
from time import perf_counter

import numpy as np


LOOKBACKS = (3, 6, 12, 24)
PERCENTILES = (75, 85, 95, 100)
HEADROOMS = (0, 10, 25, 50)
EPISODE = ("collection_id", "instance_index", "episode_id")
GA_SEEDS = (42, 43, 44)
POPULATION = 24
GENERATIONS = 20
CHROMOSOME_BITS = 8
CROSSOVER_PROBABILITY = 0.8
MUTATION_PROBABILITY = 1 / CHROMOSOME_BITS
TIMELINE_LIMIT = 80


@dataclass(frozen=True)
class Policy:
    name: str
    mode: str
    lookback: int | None = None
    percentile: int | None = None
    cpu_headroom_pct: int | None = None
    mem_headroom_pct: int | None = None
    code: int | None = None


ORIGINAL = Policy("original", "original")
FIXED = Policy("fixed_75pct", "fixed")
TRAILING = Policy("fixed_trailing_p95", "trailing", 6, 95, 25, 25)
BASELINES = (ORIGINAL, FIXED, TRAILING)


def _decode(code):
    return Policy(
        f"candidate_{code:03d}", "trailing", LOOKBACKS[(code >> 6) & 3],
        PERCENTILES[(code >> 4) & 3], HEADROOMS[(code >> 2) & 3], HEADROOMS[code & 3], code,
    )


def _quantiles(values, window_size):
    """Linear interpolation over a short, fully observed window history."""
    ordered = sorted(values)
    result = []
    for percentile in PERCENTILES:
        index, remainder = divmod((window_size - 1) * percentile, 100)
        lower = ordered[index]
        result.append(lower if remainder == 0 else lower + (ordered[index + 1] - lower) * remainder / 100)
    return result


def _replay_features(rows, lookbacks):
    last_key, last_end = None, None
    cpu_history, mem_history = [], []
    max_lookback = max(lookbacks, default=0)
    for row in rows:
        key = (row.collection_id, row.instance_index, row.episode_id, row.machine_id, row.split)
        if key != last_key or row.start_time != last_end:
            cpu_history.clear()
            mem_history.clear()

        measurements = (row.duration_s, row.avg_cpus, row.avg_mem, row.req_cpus, row.req_mem)
        if (not all(math.isfinite(value) for value in measurements) or row.duration_s <= 0
                or min(row.req_cpus, row.req_mem) <= 0 or min(row.avg_cpus, row.avg_mem) < 0
                or row.end_time <= row.start_time):
            raise ValueError(f"Invalid measurements for episode {key[:3]} at {row.start_time}")

        # Supply only windows that had ended at the moment the request would be set.
        features = {}
        for lookback in lookbacks:
            if len(cpu_history) >= lookback:
                features[lookback] = tuple(zip(
                    _quantiles(cpu_history[-lookback:], lookback), _quantiles(mem_history[-lookback:], lookback)
                ))
        yield row, features

        cpu_history.append(row.avg_cpus)
        mem_history.append(row.avg_mem)
        if len(cpu_history) > max_lookback:
            cpu_history.pop(0)
            mem_history.pop(0)
        last_key, last_end = key, row.end_time


def _project_batch(batch, policies, lookbacks, quantile_indexes, trace_key, trace):
    rows = [row for row, _ in batch]
    duration = np.asarray([row.duration_s for row in rows])
    original = np.asarray([(row.req_cpus, row.req_mem) for row in rows])
    actual = np.asarray([(row.avg_cpus, row.avg_mem) for row in rows])
    history = np.zeros((len(batch), len(lookbacks), len(PERCENTILES), 2))
    ready = np.zeros((len(batch), len(lookbacks)), dtype=bool)
    for row_index, (_, features) in enumerate(batch):
        for lookback, quantiles in features.items():
            index = quantile_indexes[lookback]
            history[row_index, index] = quantiles
            ready[row_index, index] = True

    advice = np.broadcast_to(original[:, None, :], (len(batch), len(policies), 2)).copy()
    warmup = np.zeros((len(batch), len(policies)), dtype=bool)
    dynamic_indexes = [i for i, policy in enumerate(policies) if policy.mode == "trailing"]
    fixed_indexes = [i for i, policy in enumerate(policies) if policy.mode == "fixed"]
    if fixed_indexes:
        advice[:, fixed_indexes, :] = original[:, None, :] * 0.75
    if dynamic_indexes:
        dynamic = [policies[i] for i in dynamic_indexes]
        lookback_index = [quantile_indexes[policy.lookback] for policy in dynamic]
        percentile_index = [PERCENTILES.index(policy.percentile) for policy in dynamic]
        headroom = 1 + np.asarray([(policy.cpu_headroom_pct, policy.mem_headroom_pct) for policy in dynamic]) / 100
        active = ready[:, lookback_index]
        projections = np.minimum(original[:, None, :], history[:, lookback_index, percentile_index, :] * headroom[None, :, :])
        advice[:, dynamic_indexes, :] = np.where(active[:, :, None], projections, original[:, None, :])
        warmup[:, dynamic_indexes] = ~active

    if trace_key is not None and len(trace) < TIMELINE_LIMIT:
        for row_index, row in enumerate(rows):
            if (row.collection_id, row.instance_index, row.episode_id) == trace_key:
                trace.append((row.start_time, row.end_time, *actual[row_index], *advice[row_index].ravel()))
                if len(trace) == TIMELINE_LIMIT:
                    break

    weights = duration[:, None, None]
    increase = np.maximum(actual[:, None, :] - advice, 0)
    exceedance = increase > 0
    savings = (original[:, None, :] - advice) * weights
    return (
        np.sum(original * duration[:, None], axis=0),
        int(len(batch)),
        float(duration.sum()),
        np.sum(savings, axis=0),
        np.sum(exceedance, axis=0),
        np.sum(exceedance * weights, axis=0),
        np.sum(increase, axis=0),
        np.sum(increase * weights, axis=0),
        np.max(increase, axis=0),
        np.sum(warmup, axis=0),
        np.sum(warmup * duration[:, None], axis=0),
    )


def _merge(left, right):
    if left is None:
        return right
    return tuple(np.maximum(previous, new) if index == 8 else previous + new
                 for index, (previous, new) in enumerate(zip(left, right)))


def _score_partition(rows, policies, trace_key):
    from itertools import islice

    lookbacks = sorted({policy.lookback for policy in policies if policy.lookback is not None})
    indexes = {lookback: index for index, lookback in enumerate(lookbacks)}
    replay = _replay_features(rows, lookbacks)
    totals, trace = None, []
    while batch := list(islice(replay, 1024)):
        totals = _merge(totals, _project_batch(batch, policies, lookbacks, indexes, trace_key, trace))
    if totals is not None:
        yield totals, trace


def _metrics(totals, policies):
    denom, count, duration, saved, exceeds, exceed_time, over, over_time, max_over, warmup, warmup_time = totals
    records = []
    for index, policy in enumerate(policies):
        record = {
            **asdict(policy),
            "windows": count,
            "duration_s": duration,
            "warmup_windows": int(warmup[index]),
            "warmup_rate": float(warmup[index] / count),
            "warmup_duration_fraction": float(warmup_time[index] / duration),
        }
        for resource_index, resource in enumerate(("cpu", "mem")):
            coordinates = (index, resource_index)
            exceed_count = int(exceeds[coordinates])
            record.update({
                f"{resource}_original_request_seconds": float(denom[resource_index]),
                f"{resource}_saved_request_seconds": float(saved[coordinates]),
                f"{resource}_savings": float(saved[coordinates] / denom[resource_index]),
                f"{resource}_exceedances": exceed_count,
                f"{resource}_exceedance_rate": exceed_count / count,
                f"{resource}_duration_weighted_exceedance_rate": float(exceed_time[coordinates] / duration),
                f"{resource}_mean_positive_exceedance": float(over[coordinates] / exceed_count) if exceed_count else 0.0,
                f"{resource}_max_exceedance": float(max_over[coordinates]),
                f"{resource}_exceedance_usage_seconds": float(over_time[coordinates]),
            })
        record["objective"] = (record["cpu_savings"] + record["mem_savings"]) / 2
        records.append(record)
    baseline = records[0]
    for record in records:
        record["cpu_excess_rate"] = (record["cpu_exceedances"] - baseline["cpu_exceedances"]) / count
        record["mem_excess_rate"] = (record["mem_exceedances"] - baseline["mem_exceedances"]) / count
        record["feasible"] = _violation(record, baseline) == 0
    return records


def _violation(record, baseline):
    # Exactly one percentage point of excess: compare integer window counts.
    return sum(max(0, 100 * (record[f"{resource}_exceedances"] - baseline[f"{resource}_exceedances"]) - baseline["windows"])
               for resource in ("cpu", "mem"))


def _score(frame, policies, trace_key=None):
    partitions = max(2, min(16, frame.sparkSession.sparkContext.defaultParallelism * 2))
    ordered = frame.repartition(partitions, *EPISODE).sortWithinPartitions(*EPISODE, "start_time", "end_time", "machine_id")
    totals, trace = None, []
    for partition_totals, partition_trace in ordered.rdd.mapPartitions(
        lambda rows: _score_partition(rows, policies, trace_key)
    ).collect():
        totals = _merge(totals, partition_totals)
        trace.extend(partition_trace)
    if totals is None:
        raise ValueError("Resource replay requires at least one window in each evaluation split")
    return _metrics(totals, policies), sorted(trace)


def _ranking(record, baseline):
    return (_violation(record, baseline), -record["objective"],
            record["cpu_exceedances"] + record["mem_exceedances"], record["code"])


def _genetic_search(scores, baseline, seed):
    rng = random.Random(seed)
    population = rng.sample(sorted(scores), POPULATION)
    visited, history = set(), []

    def fitness(code):
        return _ranking(scores[code], baseline)

    def mutate(code):
        for bit in range(CHROMOSOME_BITS):
            if rng.random() < MUTATION_PROBABILITY:
                code ^= 1 << bit
        return code

    for generation in range(GENERATIONS + 1):
        visited.update(population)
        elite = min(population, key=fitness)
        history.append({"seed": seed, "generation": generation, "best_code": elite,
                        "best_objective": scores[elite]["objective"], "best_feasible": scores[elite]["feasible"],
                        "unique_candidates_seen": len(visited)})
        if generation == GENERATIONS:
            return elite, history

        children = [elite]
        while len(children) < POPULATION:
            first = min(rng.sample(population, 3), key=fitness)
            second = min(rng.sample(population, 3), key=fitness)
            if rng.random() < CROSSOVER_PROBABILITY:
                mask = (1 << rng.randrange(1, CHROMOSOME_BITS)) - 1
                first, second = (first & ~mask) | (second & mask), (second & ~mask) | (first & mask)
            children.extend((mutate(first), mutate(second)))
        population = children[:POPULATION]


def _write_csv(path, records):
    if records:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)


def _write_timeline(out, trace_key, trace, policies):
    if not trace:
        return None

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    columns = ["start_time_us", "end_time_us", "actual_cpu", "actual_mem"]
    for policy in policies:
        columns.extend((f"{policy.name}_cpu", f"{policy.name}_mem"))
    _write_csv(out / "timeline.csv", [dict(zip(columns, row)) for row in trace])

    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
    labels = ("Original request", "Fixed 75% of request", "Trailing P95, 25% headroom", "GA policy")
    colors = ("#6b7280", "#a06800", "#047857", "#2563eb")
    origin = trace[0][0]
    starts = [(row[0] - origin) / 60_000_000 for row in trace]
    ends = [(row[1] - origin) / 60_000_000 for row in trace]
    for resource, axis in enumerate(axes):
        title = ("CPU", "RAM")[resource]
        axis.set_ylabel(f"{title} (trace units)")
        axis.grid(axis="y", color="#e5e7eb")
        series = [(2, "Observed usage", "#151b2a", 2)]
        series.extend((4 + 2 * i, label, color, 1.3) for i, (label, color) in enumerate(zip(labels, colors)))
        for index, label, color, width in series:
            x, y = [], []
            for row, start, end in zip(trace, starts, ends):
                if x and start > x[-1]:
                    x.append(float("nan"))
                    y.append(float("nan"))
                x.extend((start, end))
                y.extend((row[index + resource],) * 2)
            axis.plot(x, y, label=label, color=color, linewidth=width)
    axes[0].legend(loc="upper center", bbox_to_anchor=(0.5, 1.33), ncol=3, frameon=False)
    axes[1].set_xlabel("Minutes into shown test windows")
    fig.suptitle(f"Task {trace_key[0]} / {trace_key[1]}, episode {trace_key[2]}")
    fig.savefig(out / "task_timeline.png", dpi=160)
    plt.close(fig)
    return dict(zip(EPISODE, trace_key)) | {"windows_shown": len(trace)}


def run(spark, data, out):
    from endsem.runtime import read
    from pyspark.sql import functions as F

    out.mkdir(parents=True, exist_ok=True)
    windows = read(spark, data / "task_windows")
    candidates = tuple(_decode(code) for code in range(1 << CHROMOSOME_BITS))

    start = perf_counter()
    validation_scores, _ = _score(windows.where(F.col("split") == "validation"), BASELINES + candidates)
    validation_seconds = perf_counter() - start
    baseline = validation_scores[0]
    scores = {record["code"]: record for record in validation_scores[len(BASELINES):]}
    feasible = [record for record in scores.values() if record["feasible"]]
    exhaustive = min(feasible, key=lambda record: _ranking(record, baseline)) if feasible else baseline

    start = perf_counter()
    histories, winners = [], []
    for seed in GA_SEEDS:
        code, history = _genetic_search(scores, baseline, seed)
        histories.extend(history)
        winners.append({"seed": seed, "candidate_code": code, "unique_candidates_seen": history[-1]["unique_candidates_seen"],
                        "validation_feasible": scores[code]["feasible"], "validation_objective": scores[code]["objective"]})
    best_ga = min((scores[winner["candidate_code"]] for winner in winners), key=lambda score: _ranking(score, baseline))
    validation_winner = best_ga if best_ga["feasible"] else baseline
    best_policy = _decode(validation_winner["code"]) if validation_winner["code"] is not None else ORIGINAL
    selected = replace(best_policy, name="ga_selected")
    search_seconds = perf_counter() - start

    start = perf_counter()
    test = windows.where(F.col("split") == "test")
    sample = test.groupBy(*EPISODE).count().orderBy(F.desc("count"), *EPISODE).first()
    if sample is None:
        raise ValueError("Resource replay requires at least one test window")
    trace_key = tuple(sample[key] for key in EPISODE)
    test_scores, trace = _score(test, BASELINES + (selected,), trace_key)
    test_seconds = perf_counter() - start

    _write_csv(out / "validation_policies.csv", validation_scores)
    _write_csv(out / "ga_generations.csv", histories)
    _write_csv(out / "test_policies.csv", test_scores)
    timeline = _write_timeline(out, trace_key, trace, BASELINES + (selected,))
    summary = {
        "validation_windows": baseline["windows"],
        "test_windows": test_scores[0]["windows"],
        "candidate_count": len(candidates),
        "feasible_candidates": len(feasible),
        "policy_grid": {"lookbacks": LOOKBACKS, "percentiles": PERCENTILES, "cpu_headroom_pct": HEADROOMS, "mem_headroom_pct": HEADROOMS},
        "genetic_search": {"seeds": GA_SEEDS, "chromosome_bits": CHROMOSOME_BITS, "population": POPULATION,
                           "generations": GENERATIONS, "tournament_size": 3, "crossover_probability": CROSSOVER_PROBABILITY,
                           "bit_mutation_probability": MUTATION_PROBABILITY, "elite_count": 1, "winners": winners},
        "selection": asdict(selected),
        "fallback_to_original": not best_ga["feasible"],
        "validation_selected": validation_winner,
        "validation_exhaustive_optimum": exhaustive,
        "validation_objective_gap": exhaustive["objective"] - validation_winner["objective"],
        "test": test_scores,
        "timeline": timeline,
        "timings_s": {"validation_batch": validation_seconds, "ga_search": search_seconds, "test_batch_and_sample_selection": test_seconds},
        "replay_method": "Policies see completed, contiguous windows from the same episode, machine and split. Trailing policies use the original request until their full history is available. Percentiles use linear interpolation; recommendations are capped at the original request. Each policy replays identical observed usage windows. The replay assumes recommendations do not change the observed usage.",
        "objective_definition": "Mean of CPU and RAM saved request-seconds divided by their respective original request-seconds. An exceedance is a window with observed average usage strictly above its recommended request. A feasible policy may add at most one percentage point above original exceedance frequency on each resource.",
        "ga_scoring": "All 256 chromosomes are batch-scored in Spark on validation. Each GA accesses the score of its population members; the exhaustive comparison reads all scores. The selected policy is frozen before test replay.",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
