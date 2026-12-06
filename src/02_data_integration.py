"""
Phase 3: Data Integration & Selection (KDD Steps 2 & 3)
Builds two analytical tables avoiding grain explosions:
1. Job-Level Analytical Table (25,746 rows, 1 row per collection_id)
2. Task-Level Analytical Table (28,509 rows, 1 row per task across 1,533 core jobs)
"""
import sys
import os
import time
import pandas as pd
import numpy as np
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import (
    DATA_DIR, TABLES_DIR,
    WINDOW_START_US, INF_TIME,
    TYPE_MAP, get_priority_tier
)

def build_job_level_table():
    print("=" * 70)
    print("PHASE 3: Building Job-Level Analytical Table (1 row per collection)")
    print("=" * 70)
    t0 = time.time()

    # 1. Load sampled_jobs metadata
    sj = pd.read_csv(DATA_DIR / "sampled_jobs.csv")
    print(f"Loaded sampled_jobs: {len(sj):,} rows")

    # 2. Load collection_events and derive job-level lifecycle features
    print("Processing collection_events_s.csv...")
    ce = pd.read_csv(DATA_DIR / "collection_events_s.csv")
    
    # Sort chronologically
    ce = ce.sort_values(["collection_id", "time"])

    # Identify terminal events
    terminal_types = [5, 6, 7, 8]  # FAIL, FINISH, KILL, LOST
    term_mask = ce["type"].isin(terminal_types)

    # Job lifecycle metrics
    print("Computing job lifecycle and scheduling delays...")
    first_events = ce.groupby("collection_id").first()
    last_events = ce.groupby("collection_id").last()

    # Scheduling delay: time from first SUBMIT/ENABLE/QUEUE to first SCHEDULE
    sched_events = ce[ce["type"] == 3].groupby("collection_id")["time"].min()
    sub_events = ce[ce["type"].isin([0, 1, 2])].groupby("collection_id")["time"].min()

    sched_delay = (sched_events - sub_events) / 1_000_000.0  # seconds
    sched_delay = sched_delay.clip(lower=0.0)

    # Number of events per collection
    event_counts = ce.groupby("collection_id")["type"].count()
    was_queued = (ce.groupby("collection_id")["type"].apply(lambda s: (s == 1).any())).astype(int)
    was_scheduled = (ce.groupby("collection_id")["type"].apply(lambda s: (s == 3).any())).astype(int)

    # Base configuration from terminal or last event
    job_df = last_events[["scheduling_class", "priority", "user", "vertical_scaling", "scheduler"]].copy()
    job_df["parent_collection_id"] = last_events["parent_collection_id"]
    job_df["max_per_machine"] = last_events["max_per_machine"]

    # Derive domain flags
    job_df["is_child_job"] = job_df["parent_collection_id"].notna().astype(int)
    job_df["has_machine_limit"] = job_df["max_per_machine"].notna().astype(int)
    job_df["priority_tier"] = job_df["priority"].apply(get_priority_tier)

    # Lifecycle attributes
    job_df["n_job_events"] = event_counts
    job_df["was_queued"] = was_queued
    job_df["was_scheduled"] = was_scheduled
    job_df["sched_delay_s"] = sched_delay.fillna(0.0)

    # Outcome
    last_type = last_events["type"].map(TYPE_MAP)
    job_df["outcome"] = last_type
    job_df["is_abnormal"] = last_events["type"].isin([5, 7, 8]).astype(int)

    # Merge sampled_jobs weights
    job_df = job_df.reset_index().merge(sj[["collection_id", "is_core", "weight_job", "hash_bucket"]], on="collection_id", how="left")

    print(f"Base job features extracted in {time.time()-t0:.2f}s")

    # 3. Aggregate task-level statistics from instance_events_s.csv
    print("\nReading and aggregating instance_events_s.csv (5.4M rows)...")
    t1 = time.time()
    cols = ["collection_id", "instance_index", "type", "req_cpus", "req_mem"]
    ie = pd.read_csv(DATA_DIR / "instance_events_s.csv", usecols=cols)

    # Vectorized indicator columns for ultra-fast aggregation
    ie["is_evict"] = (ie["type"] == 4).astype(np.int32)
    ie["is_fail"] = (ie["type"] == 5).astype(np.int32)
    ie["is_kill"] = (ie["type"] == 7).astype(np.int32)
    ie["is_finish"] = (ie["type"] == 6).astype(np.int32)

    ie_agg = ie.groupby("collection_id").agg(
        task_count=("instance_index", "nunique"),
        mean_req_cpus=("req_cpus", "mean"),
        max_req_cpus=("req_cpus", "max"),
        mean_req_mem=("req_mem", "mean"),
        max_req_mem=("req_mem", "max"),
        task_evictions=("is_evict", "sum"),
        task_fails=("is_fail", "sum"),
        task_kills=("is_kill", "sum"),
        task_finishes=("is_finish", "sum"),
    ).reset_index()

    print(f"Instance events aggregated in {time.time()-t1:.2f}s")

    # Merge with job_df
    job_level = job_df.merge(ie_agg, on="collection_id", how="left")
    
    # Fill defaults for collections without instance events (if any)
    job_level["task_count"] = job_level["task_count"].fillna(1).astype(int)
    for c in ["mean_req_cpus", "max_req_cpus", "mean_req_mem", "max_req_mem"]:
        job_level[c] = job_level[c].fillna(0.0)
    for c in ["task_evictions", "task_fails", "task_kills", "task_finishes"]:
        job_level[c] = job_level[c].fillna(0).astype(int)

    job_level["has_task_eviction"] = (job_level["task_evictions"] > 0).astype(int)
    job_level["has_task_fail"] = (job_level["task_fails"] > 0).astype(int)

    output_path = TABLES_DIR / "02_job_level_features.csv"
    job_level.to_csv(output_path, index=False)
    print(f"[+] Saved Job-Level table ({len(job_level):,} rows, {job_level.shape[1]} cols) to {output_path}")

    return job_level


def build_task_level_table(job_level_df):
    print("\n" + "=" * 70)
    print("PHASE 3: Building Task-Level Analytical Table (for 1,533 Core Telemetry Jobs)")
    print("=" * 70)
    t0 = time.time()

    # 1. Load instance_usage_s.csv (920k rows)
    print("Processing instance_usage_s.csv...")
    iu = pd.read_csv(DATA_DIR / "instance_usage_s.csv")

    # Aggregate by (collection_id, instance_index)
    task_usage = iu.groupby(["collection_id", "instance_index"]).agg(
        usage_windows_count=("avg_cpus", "count"),
        avg_cpus=("avg_cpus", "mean"),
        max_cpus=("avg_cpus", "max"),
        avg_mem=("avg_mem", "mean"),
        max_mem=("avg_mem", "max"),
        assigned_mem=("assigned_memory", "mean"),
        machine_id=("machine_id", "last")
    ).reset_index()

    print(f"Extracted {len(task_usage):,} tasks across {task_usage['collection_id'].nunique():,} collections in {time.time()-t0:.2f}s")

    # 2. Get task requests and final status from instance_events_s.csv
    print("Matching task resource requests from instance_events_s.csv...")
    t1 = time.time()
    core_job_ids = set(task_usage["collection_id"].unique())
    
    # Read instance events filtered to core jobs
    cols = ["collection_id", "instance_index", "type", "req_cpus", "req_mem"]
    ie = pd.read_csv(DATA_DIR / "instance_events_s.csv", usecols=cols)
    ie_core = ie[ie["collection_id"].isin(core_job_ids)]

    task_reqs = ie_core.groupby(["collection_id", "instance_index"]).agg(
        req_cpus=("req_cpus", "max"),
        req_mem=("req_mem", "max"),
        last_event_type=("type", "last")
    ).reset_index()

    # 3. Get machine physical capacities from machine_events_s.csv
    print("Matching machine capacities from machine_events_s.csv...")
    me = pd.read_csv(DATA_DIR / "machine_events_s.csv")
    me_latest = me.groupby("machine_id").last()[["cap_cpus", "cap_mem"]].reset_index()

    # 4. Integrate task tables
    task_df = task_usage.merge(task_reqs, on=["collection_id", "instance_index"], how="left")
    task_df = task_df.merge(me_latest, on="machine_id", how="left")

    # Impute missing requests with usage if null
    task_df["req_cpus"] = task_df["req_cpus"].fillna(task_df["max_cpus"]).clip(lower=1e-5)
    task_df["req_mem"] = task_df["req_mem"].fillna(task_df["max_mem"]).clip(lower=1e-5)
    task_df["cap_cpus"] = task_df["cap_cpus"].fillna(task_df["cap_cpus"].median())
    task_df["cap_mem"] = task_df["cap_mem"].fillna(task_df["cap_mem"].median())

    # Map job-level configuration
    job_meta = job_level_df[[
        "collection_id", "user", "priority", "priority_tier", "scheduling_class",
        "vertical_scaling", "scheduler", "is_child_job", "sched_delay_s"
    ]]
    task_df = task_df.merge(job_meta, on="collection_id", how="left")

    # 5. Compute Resource Slack and Slack Hog Labels
    task_df["cpu_slack"] = task_df["req_cpus"] - task_df["avg_cpus"]
    task_df["mem_slack"] = task_df["req_mem"] - task_df["avg_mem"]
    
    # Slack ratios (actual / requested)
    task_df["cpu_util_ratio"] = task_df["avg_cpus"] / task_df["req_cpus"]
    task_df["mem_util_ratio"] = task_df["avg_mem"] / task_df["req_mem"]

    # Slack Hog definition: Task uses < 20% of requested CPU or Memory
    task_df["is_slack_hog"] = (
        (task_df["cpu_util_ratio"] < 0.20) | (task_df["mem_util_ratio"] < 0.20)
    ).astype(int)

    # Task reliability label
    task_df["task_outcome"] = task_df["last_event_type"].map(TYPE_MAP)
    task_df["is_evict_or_fail"] = task_df["last_event_type"].isin([4, 5]).astype(int)

    output_path = TABLES_DIR / "02_task_level_features.csv"
    task_df.to_csv(output_path, index=False)
    print(f"[+] Saved Task-Level table ({len(task_df):,} rows, {task_df.shape[1]} cols) to {output_path}")

    # Summary table
    summary = pd.DataFrame([
        {"Table": "Job-Level Table", "Rows": len(job_level_df), "Distinct Jobs": job_level_df["collection_id"].nunique(), "Grain": "1 row per job", "Target Use Cases": "RQ2 Apriori/FP-Growth, RQ3 Reliability"},
        {"Table": "Task-Level Table", "Rows": len(task_df), "Distinct Jobs": task_df["collection_id"].nunique(), "Grain": "1 row per task attempt", "Target Use Cases": "RQ1 Slack Analysis, RQ3 Slack Hog ML, RQ4 Prescriptive"},
    ])
    summary.to_csv(TABLES_DIR / "02_integration_summary.csv", index=False)
    print("[+] Saved integration summary to outputs/tables/02_integration_summary.csv")
    print(summary.to_string(index=False))

    return task_df

if __name__ == "__main__":
    jl = build_job_level_table()
    tl = build_task_level_table(jl)
    print("\n[✓] Phase 3 completed successfully.")
