"""Mine job baskets with distributed vertical ECLAT and Spark ML FP-Growth."""

import csv
import json
import math
from collections import Counter
from time import perf_counter


SUPPORT_PERCENTAGES = (10, 5, 2, 1)
CHECKPOINTS = {10: 478, 5: 624, 2: 1104, 1: 1460}
CHECKPOINT_BASKETS = 25_746


def _singleton_bits(record):
    items, transaction_id = record
    bit = 1 << transaction_id
    return ((item, bit) for item in items)


def _mine_prefix(prefix, extensions, minimum, maximum_length):
    for index, (item, transactions) in enumerate(extensions):
        itemset = (*prefix, item)
        yield itemset, transactions.bit_count()
        if maximum_length is not None and len(itemset) >= maximum_length:
            continue
        children = []
        for other, other_transactions in extensions[index + 1:]:
            intersection = transactions & other_transactions
            if intersection.bit_count() >= minimum:
                children.append((other, intersection))
        yield from _mine_prefix(itemset, children, minimum, maximum_length)


def _mine_root(index, postings, minimum, maximum_length):
    item, transactions = postings[index]
    yield (item,), transactions.bit_count()
    if maximum_length == 1:
        return
    extensions = []
    for other, other_transactions in postings[index + 1:]:
        intersection = transactions & other_transactions
        if intersection.bit_count() >= minimum:
            extensions.append((other, intersection))
    yield from _mine_prefix((item,), extensions, minimum, maximum_length)


def _eclat(transactions, minimum, maximum_length, partitions):
    import operator

    postings = sorted(
        transactions.zipWithUniqueId()
        .flatMap(_singleton_bits)
        .reduceByKey(operator.or_, numPartitions=partitions)
        .filter(lambda entry: entry[1].bit_count() >= minimum)
        .collect()
    )
    if not postings:
        return {}

    context = transactions.context
    index = context.broadcast(postings)
    try:
        return dict(
            context.parallelize(range(len(postings)), min(partitions, len(postings)))
            .flatMap(lambda root: _mine_root(root, index.value, minimum, maximum_length))
            .collect()
        )
    finally:
        index.destroy()


def _fp_growth(baskets, basket_count, minimum, maximum_length, partitions):
    from pyspark.ml.fpm import FPGrowth
    from pyspark.sql import functions as F

    # Spark computes ceil(minSupport * basket_count); leave half a count of margin.
    support = (minimum - 0.5) / basket_count
    itemsets = FPGrowth(itemsCol="items", minSupport=support, numPartitions=partitions).fit(baskets).freqItemsets
    if maximum_length is not None:
        itemsets = itemsets.where(F.size("items") <= maximum_length)
    result = {tuple(sorted(row.items)): row.freq for row in itemsets.collect()}
    if any(count < minimum for count in result.values()):
        raise AssertionError("Spark FP-Growth returned a pattern below the integer support threshold")
    return result


def _require_parity(eclat, fp_growth):
    if eclat == fp_growth:
        return
    missing = sorted(eclat.keys() - fp_growth.keys())[:5]
    extra = sorted(fp_growth.keys() - eclat.keys())[:5]
    changed = [key for key in eclat.keys() & fp_growth.keys() if eclat[key] != fp_growth[key]]
    raise AssertionError(f"Integer support parity failed. ECLAT only {missing}, FP-Growth only {extra}, support differs for {sorted(changed)[:5]}")


def _condensed(patterns):
    nonclosed, nonmaximal = set(), set()
    for itemset, count in patterns.items():
        if len(itemset) == 1:
            continue
        for index in range(len(itemset)):
            subset = (*itemset[:index], *itemset[index + 1:])
            nonmaximal.add(subset)
            if patterns[subset] == count:
                nonclosed.add(subset)
    return patterns.keys() - nonclosed, patterns.keys() - nonmaximal


def _verify_condensed(patterns, closed, maximal):
    if not maximal <= closed:
        raise AssertionError("Every maximal itemset must be closed")
    closed_sets = [(frozenset(items), patterns[items]) for items in closed]
    maximal_sets = [frozenset(items) for items in maximal]
    for items, count in patterns.items():
        as_set = frozenset(items)
        matching = [superset_count for superset, superset_count in closed_sets if as_set <= superset]
        if not matching or max(matching) != count:
            raise AssertionError(f"Closed itemsets do not recover support for {items}")
        if not any(as_set <= superset for superset in maximal_sets):
            raise AssertionError(f"Maximal itemsets do not cover {items}")
        if items in maximal and any(superset > as_set for superset, _ in closed_sets):
            raise AssertionError(f"Maximal itemset has a proper frequent superset: {items}")
        if items in closed and any(superset > as_set and superset_count == count for superset, superset_count in closed_sets):
            raise AssertionError(f"Closed itemset has a proper equal-support superset: {items}")


def _outcome_rule(patterns, basket_count):
    candidates = []
    for items, joint_count in patterns.items():
        outcomes = [item for item in items if item.startswith("Outcome=")]
        if len(outcomes) != 1 or len(items) < 2 or outcomes[0] not in {"Outcome=KILL", "Outcome=FAIL"}:
            continue
        outcome = outcomes[0]
        antecedent = tuple(item for item in items if item != outcome)
        antecedent_count = patterns[antecedent]
        outcome_count = patterns[(outcome,)]
        confidence = joint_count / antecedent_count
        outcome_prevalence = outcome_count / basket_count
        candidates.append({
            "antecedent": antecedent,
            "consequent": outcome,
            "basket_count": basket_count,
            "joint_count": joint_count,
            "antecedent_count": antecedent_count,
            "consequent_count": outcome_count,
            "support": joint_count / basket_count,
            "confidence": confidence,
            "consequent_prevalence": outcome_prevalence,
            "lift": confidence / outcome_prevalence,
        })

    if candidates:
        return min(candidates, key=lambda rule: (-rule["lift"], -rule["joint_count"], rule["antecedent"], rule["consequent"]))
    return None


def _write_csv(path, columns, records):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(records)


def _write_patterns(path, patterns, basket_count, closed=None, maximal=None):
    columns = ["items", "length", "support_count", "support"]
    if closed is not None:
        columns.extend(("closed", "maximal"))

    def entries():
        for items in sorted(patterns, key=lambda key: (len(key), key)):
            count = patterns[items]
            record = dict(items=json.dumps(items), length=len(items), support_count=count, support=count / basket_count)
            if closed is not None:
                record.update(closed=items in closed, maximal=items in maximal)
            yield record

    _write_csv(path, columns, entries())


def _timed(method, *args):
    start = perf_counter()
    result = method(*args)
    return result, perf_counter() - start


def run(spark, data, out):
    """Write benchmark and exact itemsets, plus one descriptive outcome rule."""
    from pyspark.sql import functions as F
    from endsem.runtime import read

    # Cached, canonical baskets are identical for both algorithms. Each row is one job.
    baskets = read(spark, data / "job_baskets").select(
        "collection_id", F.sort_array(F.array_distinct("items")).alias("items")
    ).persist()
    out.mkdir(parents=True, exist_ok=True)
    try:
        population = baskets.agg(
            F.count("*").alias("rows"),
            F.countDistinct("collection_id").alias("jobs"),
            F.sum(F.when(F.col("items").isNull() | F.exists("items", lambda item: item.isNull()), 1).otherwise(0)).alias("invalid"),
        ).first()
        basket_count = population.rows
        if not basket_count or population.jobs != basket_count or population.invalid:
            raise ValueError("Expected nonempty job_baskets with one row per job and nonnull items")
        transactions = baskets.select("items").rdd.map(lambda row: row.items)
        partitions = max(2, min(8, spark.sparkContext.defaultParallelism))
        benchmarks = []
        for index, percent in enumerate(SUPPORT_PERCENTAGES):
            minimum = (basket_count * percent + 99) // 100
            eclat_args = (transactions, minimum, 3, partitions)
            fp_args = (baskets, basket_count, minimum, 3, partitions)
            if index % 2 == 0:
                eclat, eclat_seconds = _timed(_eclat, *eclat_args)
                fp_growth, fp_seconds = _timed(_fp_growth, *fp_args)
            else:
                fp_growth, fp_seconds = _timed(_fp_growth, *fp_args)
                eclat, eclat_seconds = _timed(_eclat, *eclat_args)
            _require_parity(eclat, fp_growth)
            counts = Counter(map(len, eclat))
            expected = CHECKPOINTS[percent] if basket_count == CHECKPOINT_BASKETS else None
            matched = None if expected is None else len(eclat) == expected
            benchmarks.append({
                "min_support": percent / 100,
                "min_support_count": minimum,
                "maximum_length": 3,
                "itemsets": len(eclat),
                "singletons": counts[1],
                "pairs": counts[2],
                "triples": counts[3],
                "eclat_seconds": eclat_seconds,
                "fp_growth_seconds": fp_seconds,
                "first_algorithm": "ECLAT" if index % 2 == 0 else "FP-Growth",
                "identical_integer_supports": True,
                "midsem_itemsets": expected,
                "midsem_checkpoint_match": matched,
            })
            _write_patterns(out / f"itemsets_{percent:02d}pct_max3.csv", eclat, basket_count)

        minimum_ten = (basket_count + 9) // 10
        full, eclat_seconds = _timed(_eclat, transactions, minimum_ten, None, partitions)
        full_fp, fp_seconds = _timed(_fp_growth, baskets, basket_count, minimum_ten, None, partitions)
        _require_parity(full, full_fp)
        if sum(len(items) <= 3 for items in full) != benchmarks[0]["itemsets"]:
            raise AssertionError("The uncapped 10% search must recover the capped 10% search")
        closed, maximal = _condensed(full)
        _verify_condensed(full, closed, maximal)
        _write_patterns(out / "itemsets_10pct_uncapped.csv", full, basket_count, closed, maximal)
        _write_patterns(out / "closed_10pct.csv", {items: full[items] for items in closed}, basket_count)
        _write_patterns(out / "maximal_10pct.csv", {items: full[items] for items in maximal}, basket_count)

        rule = _outcome_rule(eclat, basket_count)
        if rule:
            _write_csv(out / "outcome_rule.csv", list(rule), [{**rule, "antecedent": json.dumps(rule["antecedent"])}])
        _write_csv(out / "benchmark.csv", list(benchmarks[0]), benchmarks)
        summary = {
            "basket_count": basket_count,
            "partitions": partitions,
            "spark_version": spark.version,
            "benchmark": benchmarks,
            "benchmark_method": "A single wall-clock run per algorithm and threshold with alternating order on one cached job basket table. Each timed run includes all algorithm stages and materializes its result on the driver. Spark ML FP-Growth enumerates all lengths and its outputs are then filtered to the benchmark cap; ECLAT stops recursion at the cap.",
            "uncapped_10pct": {
                "min_support_count": minimum_ten,
                "itemsets": len(full),
                "closed": len(closed),
                "maximal": len(maximal),
                "maximum_length": max(map(len, full), default=0),
                "identical_integer_supports": True,
                "closed_support_reconstruction_verified": True,
                "maximal_coverage_verified": True,
                "eclat_seconds": eclat_seconds,
                "fp_growth_seconds": fp_seconds,
            },
            "outcome_rule": rule,
            "outcome_rule_selection": "Highest lift with one KILL or FAIL consequent among itemsets of length at most three and at least 1% support, breaking ties by joint count and item order. Uses the full descriptive population of sampled jobs.",
        }
        (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary
    finally:
        baskets.unpersist()
