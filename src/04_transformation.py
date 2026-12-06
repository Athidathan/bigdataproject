"""
Phase 5: Data Transformation (KDD Step 4 & Course Phase 5)
1. Concept hierarchy binning (Quantile discretization for CPU, RAM, Slack)
2. Normalization comparison: Min-Max [0, 1] vs Z-Score (mean=0, std=1)
"""
import sys
import os
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import (
    TABLES_DIR, FIGURES_DIR,
    PRIORITY_TIERS_ORDER
)

def run_transformation():
    print("=" * 70)
    print("PHASE 5: Data Transformation (Discretization & Normalization)")
    print("=" * 70)

    # 1. Load analytical tables
    jl = pd.read_csv(TABLES_DIR / "02_job_level_features.csv")
    tl = pd.read_csv(TABLES_DIR / "02_task_level_features.csv")

    # 2. Normalization: Min-Max vs Z-Score comparison
    print("Evaluating Min-Max Normalization vs Z-Score Standardization...")
    features_to_norm = [
        ("priority", jl["priority"]),
        ("scheduling_class", jl["scheduling_class"]),
        ("task_count", jl["task_count"]),
        ("mean_req_cpus", jl["mean_req_cpus"]),
        ("mean_req_mem", jl["mean_req_mem"]),
        ("sched_delay_s", jl["sched_delay_s"]),
        ("task_avg_cpus", tl["avg_cpus"]),
        ("task_avg_mem", tl["avg_mem"]),
    ]

    norm_rows = []
    norm_dict = {}

    for name, series in features_to_norm:
        s = series.astype(float).values
        raw_min = np.min(s)
        raw_max = np.max(s)
        raw_range = raw_max - raw_min

        # Min-Max: (x - min) / (max - min)
        if raw_range > 0:
            minmax = (s - raw_min) / raw_range
        else:
            minmax = np.zeros_like(s)

        # Z-Score: (x - mean) / std
        s_std = np.std(s)
        if s_std > 0:
            zscore = (s - np.mean(s)) / s_std
        else:
            zscore = np.zeros_like(s)

        norm_dict[name] = {"raw": s, "minmax": minmax, "zscore": zscore}

        norm_rows.append({
            "Feature": name,
            "raw_min": round(raw_min, 4),
            "raw_max": round(raw_max, 4),
            "minmax_min": round(float(np.min(minmax)), 4),
            "minmax_max": round(float(np.max(minmax)), 4),
            "z_mean": round(float(np.mean(zscore)), 4),
            "z_std": round(float(np.std(zscore)), 4),
            "z_min": round(float(np.min(zscore)), 4),
            "z_max": round(float(np.max(zscore)), 4),
        })

    norm_df = pd.DataFrame(norm_rows)
    norm_df.to_csv(TABLES_DIR / "04_normalization_comparison.csv", index=False)
    print("[+] Saved normalization comparison to outputs/tables/04_normalization_comparison.csv")
    print(norm_df.to_string(index=False))

    # 3. Discretization into Concept Hierarchies (Low, Medium, High)
    print("\n--- Discretizing Continuous Attributes into Quantile Bins for Mining ---")
    bins_records = []

    # Binning Job Task Count (using explicit domain thresholds since 75%+ have task_count == 1)
    jl["task_count_bin"] = pd.cut(
        jl["task_count"],
        bins=[0, 1, 10, 100000],
        labels=["SingleTask", "SmallFleet", "LargeFleet"]
    )
    for b, count in jl["task_count_bin"].value_counts().items():
        bins_records.append({"Feature": "Job task_count", "Bin": b, "Count": count, "Pct": round(count/len(jl)*100, 2)})

    # Binning CPU Request using rank-based quantiles to prevent duplicate edge collapse
    jl["cpu_req_bin"] = pd.qcut(jl["mean_req_cpus"].rank(method="first"), q=3, labels=["LowCPU", "MedCPU", "HighCPU"])
    for b, count in jl["cpu_req_bin"].value_counts().items():
        bins_records.append({"Feature": "Job mean_req_cpus", "Bin": b, "Count": count, "Pct": round(count/len(jl)*100, 2)})

    # Binning Memory Request
    jl["mem_req_bin"] = pd.qcut(jl["mean_req_mem"].rank(method="first"), q=3, labels=["LowMem", "MedMem", "HighMem"])
    for b, count in jl["mem_req_bin"].value_counts().items():
        bins_records.append({"Feature": "Job mean_req_mem", "Bin": b, "Count": count, "Pct": round(count/len(jl)*100, 2)})

    # Binning Task CPU Slack Ratio
    tl["cpu_util_bin"] = pd.cut(
        tl["cpu_util_ratio"],
        bins=[-0.01, 0.20, 0.70, 100.0],
        labels=["SlackHog_Under20pct", "Moderate_20to70pct", "Efficient_Over70pct"]
    )
    for b, count in tl["cpu_util_bin"].value_counts().items():
        bins_records.append({"Feature": "Task CPU Util Ratio", "Bin": b, "Count": count, "Pct": round(count/len(tl)*100, 2)})

    bins_df = pd.DataFrame(bins_records)
    bins_df.to_csv(TABLES_DIR / "04_discretization_bins.csv", index=False)
    print("[+] Saved discretization bins to outputs/tables/04_discretization_bins.csv")
    print(bins_df.to_string(index=False))

    # Save transformed data back
    jl.to_csv(TABLES_DIR / "02_job_level_features.csv", index=False)
    tl.to_csv(TABLES_DIR / "02_task_level_features.csv", index=False)

    # 4. Visualization: Normalization Comparison (Raw vs Min-Max vs Z-Score)
    fig, axes = plt.subplots(3, 2, figsize=(14, 11))
    
    # Feature 1: Sched Delay
    raw_sd = norm_dict["sched_delay_s"]["raw"]
    mm_sd = norm_dict["sched_delay_s"]["minmax"]
    z_sd = norm_dict["sched_delay_s"]["zscore"]

    axes[0, 0].hist(raw_sd[raw_sd > 0], bins=40, color="#1f77b4", edgecolor="black")
    axes[0, 0].set_title("Raw Scheduling Delay (s)")
    axes[0, 0].set_yscale("log")

    axes[1, 0].hist(mm_sd[raw_sd > 0], bins=40, color="#2ca02c", edgecolor="black")
    axes[1, 0].set_title("Min-Max Scaled Delay [0, 1]")
    axes[1, 0].set_yscale("log")

    axes[2, 0].hist(z_sd[raw_sd > 0], bins=40, color="#d62728", edgecolor="black")
    axes[2, 0].set_title("Z-Score Standardized Delay (μ=0, σ=1)")
    axes[2, 0].set_yscale("log")

    # Feature 2: Task Count
    raw_tc = norm_dict["task_count"]["raw"]
    mm_tc = norm_dict["task_count"]["minmax"]
    z_tc = norm_dict["task_count"]["zscore"]

    axes[0, 1].hist(raw_tc, bins=40, color="#1f77b4", edgecolor="black")
    axes[0, 1].set_title("Raw Task Count per Job")
    axes[0, 1].set_yscale("log")

    axes[1, 1].hist(mm_tc, bins=40, color="#2ca02c", edgecolor="black")
    axes[1, 1].set_title("Min-Max Scaled Task Count [0, 1]")
    axes[1, 1].set_yscale("log")

    axes[2, 1].hist(z_tc, bins=40, color="#d62728", edgecolor="black")
    axes[2, 1].set_title("Z-Score Standardized Task Count (μ=0, σ=1)")
    axes[2, 1].set_yscale("log")

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "04_normalization_comparison.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved normalization comparison figure to outputs/figures/04_normalization_comparison.png")

    print("\n[✓] Phase 5 completed successfully.")

if __name__ == "__main__":
    run_transformation()
