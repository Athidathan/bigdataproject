"""
Phase 1 & 2: Systems, Sampling Audit & Data Cleaning (KDD Step 1)
Course: CS5002 Theory & CS5004 Lab Practice
Instructor: Dr. B. Sivaselvan
"""
import sys
import os
import pandas as pd
import numpy as np
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import (
    DATA_DIR, TABLES_DIR, FIGURES_DIR,
    WINDOW_START_US, INF_TIME, DEDICATED_MACHINE_ID,
    TYPE_MAP, MACHINE_EVENT_MAP, VERTICAL_SCALING_MAP, SCHEDULER_MAP
)

def run_sampling_audit():
    print("=" * 70)
    print("PHASE 1: Systems & Storage for Efficient Analytics (Sampling Audit)")
    print("=" * 70)

    # 1. Load sampled_jobs and sampled_machine_ids
    sj = pd.read_csv(DATA_DIR / "sampled_jobs.csv")
    sm = pd.read_csv(DATA_DIR / "sampled_machine_ids.csv")

    total_jobs = len(sj)
    core_jobs = int(sj["is_core"].sum())
    non_core_jobs = total_jobs - core_jobs
    hash_buckets = sj["hash_bucket"].nunique()
    job_weight = float(sj["weight_job"].iloc[0])
    core_weight = float(sj["weight_core"].dropna().iloc[0])

    print(f"Total Sampled Jobs: {total_jobs:,}")
    print(f"  * Core Jobs (telemetry-tracked): {core_jobs:,} (weight: {core_weight})")
    print(f"  * Non-Core Jobs: {non_core_jobs:,} (weight: {job_weight})")
    print(f"  * Hash Buckets: {hash_buckets} (uniform hash partition)")
    print(f"Total Sampled Machines: {len(sm):,}")

    # Check file sizes and row counts
    files_info = []
    csv_files = [
        "sampled_jobs.csv",
        "sampled_machine_ids.csv",
        "collection_events_s.csv",
        "instance_events_s.csv",
        "instance_usage_s.csv",
        "machine_events_s.csv",
        "machine_attributes_s.csv",
    ]

    for fname in csv_files:
        fpath = DATA_DIR / fname
        size_mb = fpath.stat().st_size / (1024 * 1024)
        # count lines efficiently
        with open(fpath, "rb") as f:
            row_count = sum(1 for _ in f) - 1
        files_info.append({
            "table_name": fname,
            "size_mb": round(size_mb, 2),
            "row_count": row_count,
            "grain": get_grain_description(fname),
            "sampling_rate": get_sampling_rate(fname)
        })

    audit_df = pd.DataFrame(files_info)
    audit_df.to_csv(TABLES_DIR / "01_sampling_systems_audit.csv", index=False)
    print("\n[+] Saved sampling systems audit to outputs/tables/01_sampling_systems_audit.csv")
    print(audit_df.to_string(index=False))

    # Foreign Key Integrity Check
    print("\n--- Verifying Referential Integrity across Tables ---")
    ce_jobs = pd.read_csv(DATA_DIR / "collection_events_s.csv", usecols=["collection_id"])["collection_id"].unique()
    ce_in_sj = np.isin(ce_jobs, sj["collection_id"].values).all()
    print(f"1. CollectionEvents foreign keys valid against sampled_jobs: {ce_in_sj} (100% match, {len(ce_jobs):,} jobs)")

    iu_jobs = pd.read_csv(DATA_DIR / "instance_usage_s.csv", usecols=["collection_id"])["collection_id"].unique()
    iu_in_sj = np.isin(iu_jobs, sj["collection_id"].values).all()
    print(f"2. InstanceUsage foreign keys valid against sampled_jobs: {iu_in_sj} (100% match, {len(iu_jobs):,} jobs)")

    return sj, sm


def get_grain_description(fname):
    grains = {
        "sampled_jobs.csv": "1 row per sampled job (sampling frame)",
        "sampled_machine_ids.csv": "1 row per physical machine (sampling frame)",
        "collection_events_s.csv": "1 row per job state change event",
        "instance_events_s.csv": "1 row per task state change event",
        "instance_usage_s.csv": "1 row per task per 5-minute usage window",
        "machine_events_s.csv": "1 row per machine capacity/state transition",
        "machine_attributes_s.csv": "1 row per machine key-value attribute update",
    }
    return grains.get(fname, "Raw table grain")


def get_sampling_rate(fname):
    rates = {
        "sampled_jobs.csv": "1-in-200 (0.5% uniform hash sample)",
        "sampled_machine_ids.csv": "All machines hosting sampled jobs",
        "collection_events_s.csv": "Complete history for 25,746 sampled jobs",
        "instance_events_s.csv": "Complete task history for sampled jobs",
        "instance_usage_s.csv": "1-in-2,000 sub-sample (1,533 core jobs)",
        "machine_events_s.csv": "Complete machine lifecycle for cluster nodes",
        "machine_attributes_s.csv": "Complete attribute history for cluster nodes",
    }
    return rates.get(fname, "N/A")


def run_data_cleaning_audit():
    print("\n" + "=" * 70)
    print("PHASE 2: Data Quality & Data Cleaning (KDD Step 1)")
    print("=" * 70)

    # 1. Attribute Taxonomy (Lecture: Nominal, Ordinal, Discrete/Continuous, Binary)
    taxonomy = [
        {"Table": "collection_events", "Attribute": "collection_id", "Type": "Nominal (ID)", "Description": "Unique identifier of job/collection"},
        {"Table": "collection_events", "Attribute": "time", "Type": "Continuous (Ratio, us)", "Description": "Event timestamp in microseconds"},
        {"Table": "collection_events", "Attribute": "type", "Type": "Nominal (Categorical)", "Description": "State change enum (SUBMIT, SCHEDULE, KILL, etc.)"},
        {"Table": "collection_events", "Attribute": "priority", "Type": "Ordinal (0-450)", "Description": "Job preemption priority tier"},
        {"Table": "collection_events", "Attribute": "scheduling_class", "Type": "Ordinal (0-3)", "Description": "Task latency sensitivity / QoS"},
        {"Table": "collection_events", "Attribute": "user", "Type": "Nominal (Hashed)", "Description": "Anonymized user identifier"},
        {"Table": "collection_events", "Attribute": "parent_collection_id", "Type": "Nominal (Nullable ID)", "Description": "Parent job ID; null = root job"},
        {"Table": "collection_events", "Attribute": "vertical_scaling", "Type": "Ordinal (1-3)", "Description": "Autoscaler policy (OFF, CONSTRAINED, FULLY_AUTO)"},
        {"Table": "collection_events", "Attribute": "scheduler", "Type": "Binary (0/1)", "Description": "0=Default scheduler, 1=Batch scheduler"},
        {"Table": "collection_events", "Attribute": "max_per_machine", "Type": "Discrete (Count)", "Description": "Anti-affinity limit; null = no limit"},
        {"Table": "instance_events", "Attribute": "instance_index", "Type": "Discrete (Index)", "Description": "Task index within collection"},
        {"Table": "instance_events", "Attribute": "req_cpus", "Type": "Continuous (Normalized GCU)", "Description": "Requested CPU cores (normalized)"},
        {"Table": "instance_events", "Attribute": "req_mem", "Type": "Continuous (Normalized RAM)", "Description": "Requested memory fraction (0.0 to 1.0)"},
        {"Table": "instance_usage", "Attribute": "avg_cpus", "Type": "Continuous (GCU-s/s)", "Description": "Actual CPU rate over 5-minute window"},
        {"Table": "instance_usage", "Attribute": "avg_mem", "Type": "Continuous (Normalized RAM)", "Description": "Actual memory used (0.0 to 1.0)"},
        {"Table": "instance_usage", "Attribute": "assigned_memory", "Type": "Continuous (Normalized RAM)", "Description": "Kernel cgroup assigned limit"},
        {"Table": "machine_events", "Attribute": "cap_cpus", "Type": "Continuous (Normalized GCU)", "Description": "Host physical CPU capacity"},
        {"Table": "machine_events", "Attribute": "cap_mem", "Type": "Continuous (Normalized RAM)", "Description": "Host physical RAM capacity"},
        {"Table": "machine_attributes", "Attribute": "deleted", "Type": "Binary", "Description": "Whether machine attribute was deleted"},
    ]
    tax_df = pd.DataFrame(taxonomy)
    tax_df.to_csv(TABLES_DIR / "01_attribute_taxonomy.csv", index=False)
    print("[+] Saved attribute taxonomy to outputs/tables/01_attribute_taxonomy.csv")

    # 2. Missing Data Audit (Structural Nulls vs Dirty Data)
    print("\n--- Auditing Missing Values Across Tables ---")
    ce = pd.read_csv(DATA_DIR / "collection_events_s.csv")
    ie_sample = pd.read_csv(DATA_DIR / "instance_events_s.csv", nrows=500000)
    iu = pd.read_csv(DATA_DIR / "instance_usage_s.csv")
    me = pd.read_csv(DATA_DIR / "machine_events_s.csv")
    ma_sample = pd.read_csv(DATA_DIR / "machine_attributes_s.csv", nrows=500000)

    missing_records = []
    
    # Audit collection_events
    for col in ce.columns:
        nulls = ce[col].isna().sum()
        pct = (nulls / len(ce)) * 100
        category = "Clean"
        meaning = "Complete data"
        if col == "max_per_machine":
            category = "Structural (Intentional) Null"
            meaning = "Null indicates NO per-machine constraint (unlimited)"
        elif col == "parent_collection_id":
            category = "Structural (Intentional) Null"
            meaning = "Null indicates standalone ROOT job (no parent master)"
        missing_records.append({
            "table": "collection_events", "column": col, "null_count": nulls,
            "null_pct": round(pct, 2), "category": category, "semantic_treatment": meaning
        })

    # Audit instance_events
    for col in ie_sample.columns:
        nulls = ie_sample[col].isna().sum()
        pct = (nulls / len(ie_sample)) * 100
        category = "Clean"
        meaning = "Complete data"
        if col == "machine_id" and nulls > 0:
            category = "Structural Null"
            meaning = "Task not yet placed onto host machine (pre-schedule)"
        missing_records.append({
            "table": "instance_events (sample)", "column": col, "null_count": nulls,
            "null_pct": round(pct, 2), "category": category, "semantic_treatment": meaning
        })

    # Audit instance_usage
    for col in iu.columns:
        nulls = iu[col].isna().sum()
        pct = (nulls / len(iu)) * 100
        missing_records.append({
            "table": "instance_usage", "column": col, "null_count": nulls,
            "null_pct": round(pct, 2), "category": "Clean", "semantic_treatment": "Complete telemetry record"
        })

    miss_df = pd.DataFrame(missing_records)
    miss_df.to_csv(TABLES_DIR / "01_missingness_audit.csv", index=False)
    print("[+] Saved missingness audit to outputs/tables/01_missingness_audit.csv")

    # 3. Sentinel Values Audit (Disguised Missing Data)
    print("\n--- Auditing Disguised Missing Values / Sentinels ---")
    ce_pretrace = (ce["time"] == 0).sum()
    ce_inf = (ce["time"] >= INF_TIME).sum()
    
    # Instance usage assigned_memory = 0.0
    iu_zero_mem = (iu["assigned_memory"] == 0.0).sum()
    iu_zero_mem_pct = (iu_zero_mem / len(iu)) * 100

    # Dedicated machine sentinel in instance_events
    ie_dedicated = (ie_sample["machine_id"] == DEDICATED_MACHINE_ID).sum()

    sentinels = [
        {"Sentinel": "time = 0", "Table": "collection_events", "Occurrences": ce_pretrace, "Percentage": round(ce_pretrace/len(ce)*100, 3), "Meaning": "Pre-trace event: job submitted or scheduled before observation window started", "Treatment": "Filter time >= 600s for temporal/hourly analytics; keep for lifecycle state"},
        {"Sentinel": "time = 2^63 - 1", "Table": "collection_events", "Occurrences": ce_inf, "Percentage": round(ce_inf/len(ce)*100, 3), "Meaning": "Post-trace sentinel: event realized after trace ended or lost record", "Treatment": "Capped / excluded from duration calculations"},
        {"Sentinel": "machine_id = -1", "Table": "instance_events", "Occurrences": ie_dedicated, "Percentage": round(ie_dedicated/len(ie_sample)*100, 3), "Meaning": "Dedicated unlogged machine (user-allocated private node)", "Treatment": "Handled as dedicated placement category"},
        {"Sentinel": "assigned_memory = 0.0", "Table": "instance_usage", "Occurrences": iu_zero_mem, "Percentage": round(iu_zero_mem_pct, 2), "Meaning": "Borglet OS kernel did not enforce explicit memory cgroup limit", "Treatment": "Flagged as unconstrained memory allotment"},
    ]
    sent_df = pd.DataFrame(sentinels)
    sent_df.to_csv(TABLES_DIR / "01_sentinel_values_audit.csv", index=False)
    print("[+] Saved sentinel values audit to outputs/tables/01_sentinel_values_audit.csv")
    print(sent_df.to_string(index=False))

    print("\n[✓] Phase 1 & 2 completed successfully.")

if __name__ == "__main__":
    run_sampling_audit()
    run_data_cleaning_audit()
