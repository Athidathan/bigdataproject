"""Build Spark cohorts from the original Midsem export. Times are integer microseconds."""

import json
from pyspark.sql import functions as F
from pyspark.sql.window import Window
from .contracts import ROOT, FEATURES, SCHEMAS
from .runtime import save, read

FIRST = 600_000_000
INF = 2**63 - 1
KEY = ["collection_id", "instance_index"]
RAW = ROOT / "BigQueryExports"
TYPES = {
    "long": "collection_id time instance_index start_time end_time machine_id parent_collection_id hash_bucket",
    "double": "priority scheduling_class scheduler vertical_scaling max_per_machine req_cpus req_mem avg_cpus avg_mem assigned_memory weight_job weight_usage",
    "int": "type",
}


def csv(s, path):
    df = s.read.option("header", True).csv(path.resolve().as_posix())
    lookup = {c: t for t, cs in TYPES.items() for c in cs.split()}
    return df.select(
        *[F.col(c).cast(lookup.get(c, "string")).alias(c) for c in df.columns]
    )


def cuts(df, field):
    return [int(v) for v in df.approxQuantile(field, [0.6, 0.8], 0.0001)]


def split(field, bounds):
    return (
        F.when(field < bounds[0], "train")
        .when(field < bounds[1], "validation")
        .otherwise("test")
    )


def prepare(s, dest):
    audit = {}

    def emit(name, df):
        schema = s.createDataFrame([], SCHEMAS[name]).schema
        df = df.select(*[F.col(f.name).cast(f.dataType).alias(f.name) for f in schema])
        save(df, dest / name)
        table = read(s, dest / name)
        audit[name] = {"rows": table.count()}
        if "split" in table.columns:
            audit[name]["split"] = {
                r.split: r["count"] for r in table.groupBy("split").count().collect()
            }
        print(name, audit[name], flush=True)
        return table

    jobs = csv(s, ROOT / "outputs/tables/02_job_level_features.csv")

    def item(prefix, value):
        return F.concat(F.lit(prefix + "="), value)

    fields = [
        item("Tier", F.col("priority_tier")),
        item("SchedClass", F.col("scheduling_class").cast("int")),
        item(
            "AutoScale",
            F.when(F.col("vertical_scaling") == 1, "OFF")
            .when(F.col("vertical_scaling") == 2, "CONSTRAINED")
            .when(F.col("vertical_scaling") == 3, "FULLY_AUTOMATED")
            .otherwise("Unknown"),
        ),
        item(
            "Scheduler", F.when(F.col("scheduler") == 1, "Batch").otherwise("Default")
        ),
        item(
            "Hierarchy", F.when(F.col("is_child_job") == 1, "Child").otherwise("Root")
        ),
        item(
            "Limit",
            F.when(F.col("has_machine_limit") == 1, "MachineLimit").otherwise(
                "NoLimit"
            ),
        ),
        item("Fleet", F.col("task_count_bin")),
        item("CPUReq", F.col("cpu_req_bin")),
        item("MemReq", F.col("mem_req_bin")),
        F.when(F.col("has_task_eviction") == 1, "Symptom=TaskEviction"),
        F.when(F.col("has_task_fail") == 1, "Symptom=TaskFailure"),
        item("Outcome", F.col("outcome")),
    ]
    emit(
        "job_baskets",
        jobs.select(
            "collection_id",
            F.array_sort(F.array_distinct(F.array_compact(F.array(*fields)))).alias(
                "items"
            ),
        ),
    )

    ce = csv(s, RAW / "collection_events_s.csv").dropDuplicates()
    first = (
        ce.where("type = 0")
        .groupBy("collection_id")
        .agg(F.min("time").alias("submit_time"))
    )
    sub = (
        ce.where("type=0")
        .join(first, "collection_id")
        .where(
            (F.col("time") == F.col("submit_time"))
            & F.col("time").between(FIRST, INF - 1)
        )
    )
    sub = sub.select(
        "collection_id",
        "submit_time",
        "user",
        "priority",
        "scheduling_class",
        "scheduler",
        "vertical_scaling",
        F.col("parent_collection_id").isNotNull().cast("double").alias("is_child_job"),
        F.col("max_per_machine").isNotNull().cast("double").alias("has_machine_limit"),
    ).distinct()
    sub = (
        sub.withColumn("n", F.count("*").over(Window.partitionBy("collection_id")))
        .where("n=1")
        .drop("n")
    )
    # Latest observed state must resolve to one terminal type. Handle simultaneous schedule/finish.
    last = ce.groupBy("collection_id").agg(F.max("time").alias("terminal_time"))
    terminal = (
        ce.join(last, "collection_id")
        .where("time=terminal_time AND type IN (5,6,7,8)")
        .groupBy("collection_id", "terminal_time")
        .agg(F.collect_set("type").alias("types"))
        .where(F.size("types") == 1)
    )
    outcome = F.element_at("types", 1)
    j = (
        sub.join(terminal, "collection_id")
        .where(
            (F.col("terminal_time") >= F.col("submit_time"))
            & (F.col("terminal_time") < INF)
        )
        .dropna(subset=FEATURES + ["user"])
    )
    j = (
        j.withColumn(
            "outcome",
            F.create_map(
                *[F.lit(x) for x in (5, "FAIL", 6, "FINISH", 7, "KILL", 8, "LOST")]
            )[outcome],
        )
        .withColumn("label", (outcome != 6).cast("double"))
        .cache()
    )
    jb = cuts(j, "submit_time")
    audit["job_boundaries_us"] = jb
    audit["job_before_boundary_purge"] = j.count()
    emit(
        "job_examples",
        j.withColumn("split", split(F.col("submit_time"), jb)).where(
            split(F.col("terminal_time"), jb) == F.col("split")
        ),
    )
    j.unpersist()

    w, u = align_usage(
        csv(s, RAW / "instance_usage_s.csv"),
        csv(s, RAW / "instance_events_s.csv"),
        audit,
    )
    w0 = Window.partitionBy(*KEY).orderBy("start_time")
    wb = cuts(w, "start_time")
    audit["window_boundaries_us"] = wb
    windows = emit(
        "task_windows",
        w.withColumn("split", split(F.col("start_time"), wb)).where(
            split(F.col("end_time") - 1, wb) == F.col("split")
        ),
    )
    w.unpersist()
    u.unpersist()
    # Split gaps induce additional episode breaks when a boundary-straddling row was removed.
    continuity = Window.partitionBy(*KEY, "episode_id").orderBy("start_time")
    prior_end = F.lag("end_time").over(continuity)
    revised = windows.withColumn(
        "restart", F.when(prior_end == F.col("start_time"), 0).otherwise(1)
    )
    revised = revised.withColumn("episode_id", F.sum("restart").over(w0))
    windows = emit("task_windows", revised)
    first3 = windows.withColumn(
        "rn",
        F.row_number().over(
            Window.partitionBy(*KEY, "episode_id").orderBy("start_time")
        ),
    ).where("rn<=3")
    aggregates = [F.max("end_time").alias("cutoff_time"), F.count("*").alias("n")]
    for rawcol, reqcol, prefix in [
        ("avg_cpus", "req_cpus", "cpu"),
        ("avg_mem", "req_mem", "mem"),
    ]:
        ratio = F.col(rawcol) / F.col(reqcol)
        aggregates += [
            F.avg(ratio).alias(prefix + "_ratio_mean"),
            F.stddev_pop(ratio).alias(prefix + "_ratio_std"),
        ]
    profiles = (
        first3.groupBy(*KEY, "episode_id")
        .agg(*aggregates)
        .where("n=3")
        .withColumn(
            "position",
            F.row_number().over(Window.partitionBy(*KEY).orderBy("cutoff_time")),
        )
        .where("position=1")
    )
    # Independent observation-count chronological boundaries for the clustering experiment.
    pb = cuts(profiles, "cutoff_time")
    audit["profile_boundaries_us"] = pb
    emit("task_profiles", profiles.withColumn("split", split(F.col("cutoff_time"), pb)))
    (dest / "audit.json").write_text(json.dumps(audit, indent=2))


def align_usage(raw, event_input, audit):
    original = raw.count()
    # Different values for one task interval start indicate ambiguous telemetry.
    u = (
        raw.select(*KEY, "machine_id", "start_time", "end_time", "avg_cpus", "avg_mem")
        .distinct()
        .dropna()
    )
    good = u.where(
        (F.col("start_time") >= FIRST)
        & (F.col("end_time") < INF)
        & (F.col("end_time") > F.col("start_time"))
        & (F.col("machine_id") >= 0)
        & (F.col("avg_cpus") >= 0)
        & (F.col("avg_mem") >= 0)
    )
    w0 = Window.partitionBy(*KEY).orderBy("start_time")
    good = good.withColumn(
        "previous_max_end",
        F.max("end_time").over(w0.rowsBetween(Window.unboundedPreceding, -1)),
    ).withColumn("next_start", F.lead("start_time").over(w0))
    u = (
        good.where(
            "(previous_max_end IS NULL OR previous_max_end<=start_time) AND (next_start IS NULL OR next_start>=end_time)"
        )
        .drop("previous_max_end", "next_start")
        .cache()
    )
    audit["usage_raw_rows"] = original
    audit["usage_after_interval_checks"] = u.count()
    events = event_input.join(u.select(*KEY).distinct(), KEY, "left_semi")
    # One request state per event time. Disagreement invalidates state until a new observation.
    e = events.groupBy(*KEY, "time").agg(
        F.collect_set("req_cpus").alias("cpus"),
        F.collect_set("req_mem").alias("mem"),
        F.collect_set("type").alias("types"),
        F.collect_set(F.when(F.col("type").isin(3, 10), F.col("machine_id"))).alias(
            "hosts"
        ),
    )
    reset = (
        F.size(
            F.array_intersect(
                "types", F.array(*[F.lit(i) for i in (0, 3, 4, 5, 6, 7, 8)])
            )
        )
        > 0
    )
    e = e.select(
        *KEY,
        F.col("time").alias("t"),
        F.struct(
            F.when(F.size("cpus") == 1, F.element_at("cpus", 1)).alias("c"),
            F.when(F.size("mem") == 1, F.element_at("mem", 1)).alias("m"),
            F.expr(
                "arrays_overlap(types, array(3,10)) AND NOT arrays_overlap(types, array(4,5,6,7,8))"
            ).alias("active"),
            F.col("hosts").alias("hosts"),
        ).alias("request"),
        reset.cast("long").alias("reset"),
    )
    # Tie order applies events before a window starting at the same instant.
    timeline = e.withColumn("kind", F.lit(0)).unionByName(
        u.withColumn("t", F.col("start_time")).withColumn("kind", F.lit(1)),
        allowMissingColumns=True,
    )
    order = Window.partitionBy(*KEY).orderBy("t", "kind")
    prior = order.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    later = order.rowsBetween(1, Window.unboundedFollowing)
    timeline = (
        timeline.withColumn("state", F.last("request", ignorenulls=True).over(prior))
        .withColumn("lifecycle", F.sum("reset").over(prior))
        .withColumn(
            "next_event", F.min(F.when(F.col("kind") == 0, F.col("t"))).over(later)
        )
    )
    valid = (
        timeline.where(
            "kind=1 AND state.c>0 AND state.m>0 AND state.active "
            "AND (size(state.hosts)=0 OR (size(state.hosts)=1 AND array_contains(state.hosts,machine_id))) "
            "AND (next_event IS NULL OR next_event>=end_time)"
        )
        .withColumn("req_cpus", F.col("state.c"))
        .withColumn("req_mem", F.col("state.m"))
    )
    w = valid.withColumn(
        "continues",
        (F.lag("end_time").over(w0) == F.col("start_time"))
        & (F.lag("machine_id").over(w0) == F.col("machine_id"))
        & F.lag("lifecycle").over(w0).eqNullSafe(F.col("lifecycle")),
    )
    w = (
        w.withColumn(
            "episode_id", F.sum(F.when(F.col("continues"), 0).otherwise(1)).over(w0)
        )
        .withColumn("duration_s", (F.col("end_time") - F.col("start_time")) / 1e6)
        .cache()
    )
    return w, u
