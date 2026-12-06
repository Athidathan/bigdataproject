"""
Phase 4: Descriptive Analytics, Outlier Mining & OLAP (KDD Step 5a & Course Phase 4)
Course: CS5002 Theory & CS5004 Lab Practice
Instructor: Dr. B. Sivaselvan
"""
import sys
import os
import time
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
    DATA_DIR, TABLES_DIR, FIGURES_DIR,
    WINDOW_START_US, INF_TIME,
    TYPE_MAP, PRIORITY_TIERS_ORDER
)

# Plot styling for academic publication
plt.rcParams.update({
    "font.size": 11,
    "axes.labelsize": 12,
    "axes.titlesize": 13,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "legend.fontsize": 10,
    "figure.titlesize": 14,
    "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
})

def run_descriptive_stats():
    print("=" * 70)
    print("PHASE 4: Descriptive Analytics, Outlier Mining & Slack Analysis")
    print("=" * 70)

    # 1. Load analytical tables
    jl = pd.read_csv(TABLES_DIR / "02_job_level_features.csv")
    tl = pd.read_csv(TABLES_DIR / "02_task_level_features.csv")

    # 2. Five-number summary + Skewness + 1.5xIQR Outlier Audit
    metrics = [
        ("Job task_count", jl["task_count"]),
        ("Job sched_delay_s", jl.loc[jl["sched_delay_s"] > 0, "sched_delay_s"]),
        ("Job mean_req_cpus", jl["mean_req_cpus"]),
        ("Job mean_req_mem", jl["mean_req_mem"]),
        ("Task req_cpus", tl["req_cpus"]),
        ("Task avg_cpus", tl["avg_cpus"]),
        ("Task cpu_slack", tl["cpu_slack"]),
        ("Task req_mem", tl["req_mem"]),
        ("Task avg_mem", tl["avg_mem"]),
        ("Task mem_slack", tl["mem_slack"]),
    ]

    summary_rows = []
    for name, series in metrics:
        s = series.dropna()
        n = len(s)
        q1 = np.percentile(s, 25)
        median = np.median(s)
        q3 = np.percentile(s, 75)
        iqr = q3 - q1
        mean = np.mean(s)
        skew = s.skew()
        lower_fence = q1 - 1.5 * iqr
        upper_fence = q3 + 1.5 * iqr
        outliers = ((s < lower_fence) | (s > upper_fence)).sum()
        outlier_pct = (outliers / n) * 100 if n > 0 else 0

        summary_rows.append({
            "Metric": name,
            "Count": n,
            "Min": round(s.min(), 5),
            "Q1": round(q1, 5),
            "Median": round(median, 5),
            "Mean": round(mean, 5),
            "Q3": round(q3, 5),
            "Max": round(s.max(), 5),
            "IQR": round(iqr, 5),
            "Skewness": round(skew, 2),
            "Outliers_Count": outliers,
            "Outliers_Pct": round(outlier_pct, 2)
        })

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(TABLES_DIR / "03_five_number_summary.csv", index=False)
    print("[+] Saved five-number summary to outputs/tables/03_five_number_summary.csv")
    print(summary_df[["Metric", "Q1", "Median", "Mean", "Q3", "Skewness", "Outliers_Pct"]].to_string(index=False))

    # 3. Request-vs-Reality Slack Analysis
    print("\n--- Request-vs-Reality Slack Analysis (Telemetric Core Tasks) ---")
    tot_req_cpus = tl["req_cpus"].sum()
    tot_used_cpus = tl["avg_cpus"].sum()
    tot_cpu_slack = tl["cpu_slack"].sum()
    cpu_slack_pct = (tot_cpu_slack / tot_req_cpus) * 100

    tot_req_mem = tl["req_mem"].sum()
    tot_used_mem = tl["avg_mem"].sum()
    tot_mem_slack = tl["mem_slack"].sum()
    mem_slack_pct = (tot_mem_slack / tot_req_mem) * 100

    slack_hogs = tl["is_slack_hog"].sum()
    slack_hog_pct = (slack_hogs / len(tl)) * 100

    slack_summary = pd.DataFrame([
        {"Resource Dimension": "CPU (Normalized GCU)", "Total Requested": round(tot_req_cpus, 2), "Total Consumed": round(tot_used_cpus, 2), "Stranded Slack": round(tot_cpu_slack, 2), "Slack % (Over-provisioned)": round(cpu_slack_pct, 2)},
        {"Resource Dimension": "Memory (Normalized RAM)", "Total Requested": round(tot_req_mem, 2), "Total Consumed": round(tot_used_mem, 2), "Stranded Slack": round(tot_mem_slack, 2), "Slack % (Over-provisioned)": round(mem_slack_pct, 2)},
        {"Resource Dimension": "Task Slack Hogs (<20% util)", "Total Requested": len(tl), "Total Consumed": slack_hogs, "Stranded Slack": len(tl)-slack_hogs, "Slack % (Over-provisioned)": round(slack_hog_pct, 2)},
    ])
    slack_summary.to_csv(TABLES_DIR / "03_resource_slack_summary.csv", index=False)
    print(slack_summary.to_string(index=False))
    print(f"\n[!] Severe Over-Provisioning Confirmed: {slack_hog_pct:.1f}% of tasks utilize <20% of their requested resources!")

    # 4. Generate Visualizations: Boxplots with IQR Fences
    fig, axes = plt.subplots(2, 2, figsize=(13, 10))
    sns.boxplot(y=jl["task_count"], ax=axes[0, 0], color="#4C72B0")
    axes[0, 0].set_title("Job Task Count (Extreme Outliers)")
    axes[0, 0].set_yscale("log")
    axes[0, 0].set_ylabel("Tasks per Collection (Log Scale)")

    sns.boxplot(y=tl["cpu_slack"], ax=axes[0, 1], color="#55A868")
    axes[0, 1].set_title("Task CPU Slack (Requested - Consumed)")
    axes[0, 1].set_ylabel("Unused GCU Slack")

    sns.boxplot(y=tl["mem_slack"], ax=axes[1, 0], color="#C44E52")
    axes[1, 0].set_title("Task Memory Slack (Requested - Consumed)")
    axes[1, 0].set_ylabel("Unused RAM Slack")

    sns.boxplot(y=jl.loc[jl["sched_delay_s"] > 0, "sched_delay_s"], ax=axes[1, 1], color="#8172B2")
    axes[1, 1].set_title("Scheduling Delay (Scheduled Collections)")
    axes[1, 1].set_yscale("log")
    axes[1, 1].set_ylabel("Delay in Seconds (Log Scale)")

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "03_boxplots_iqr_outliers.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved boxplots to outputs/figures/03_boxplots_iqr_outliers.png")

    # 5. Scatter Plot: Request vs Reality
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    sample_tl = tl.sample(min(5000, len(tl)), random_state=42)

    # CPU scatter
    axes[0].scatter(sample_tl["req_cpus"], sample_tl["avg_cpus"], alpha=0.3, color="#1f77b4", s=15)
    max_c = max(sample_tl["req_cpus"].max(), sample_tl["avg_cpus"].max())
    axes[0].plot([0, max_c], [0, max_c], "r--", label="100% Ideal Utilization")
    axes[0].fill_between([0, max_c], 0, [max_c * 0.2, max_c * 0.2], color="red", alpha=0.1, label="Slack Hog (<20% util)")
    axes[0].set_title("CPU: Requested vs Actual Consumed")
    axes[0].set_xlabel("Requested CPU (Normalized GCU)")
    axes[0].set_ylabel("Actual Avg CPU Consumed")
    axes[0].legend()

    # Memory scatter
    axes[1].scatter(sample_tl["req_mem"], sample_tl["avg_mem"], alpha=0.3, color="#2ca02c", s=15)
    max_m = max(sample_tl["req_mem"].max(), sample_tl["avg_mem"].max())
    axes[1].plot([0, max_m], [0, max_m], "r--", label="100% Ideal Utilization")
    axes[1].fill_between([0, max_m], 0, [max_m * 0.2, max_m * 0.2], color="red", alpha=0.1, label="Slack Hog (<20% util)")
    axes[1].set_title("Memory: Requested vs Actual Consumed")
    axes[1].set_xlabel("Requested RAM (Normalized)")
    axes[1].set_ylabel("Actual Avg RAM Consumed")
    axes[1].legend()

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "03_resource_slack_analysis.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved slack scatter analysis to outputs/figures/03_resource_slack_analysis.png")

    return jl, tl


def run_olap_analytics():
    print("\n" + "=" * 70)
    print("PHASE 4: OLAP Analytics (Roll-Up & Drill-Down)")
    print("=" * 70)

    # 1. OLAP Roll-Up: Microseconds -> Hourly Cluster Workload & Machine Churn
    print("Executing OLAP Roll-Up (event-level -> hour -> day)...")
    ce = pd.read_csv(DATA_DIR / "collection_events_s.csv", usecols=["time", "type"])
    me = pd.read_csv(DATA_DIR / "machine_events_s.csv", usecols=["time", "type"])

    # Filter in-window events (>= 600 seconds)
    ce_window = ce[(ce["time"] >= WINDOW_START_US) & (ce["time"] < INF_TIME)].copy()
    me_window = me[(me["time"] >= WINDOW_START_US) & (me["time"] < INF_TIME)].copy()

    # Convert microseconds to hours relative to window start
    ce_window["hour"] = ((ce_window["time"] - WINDOW_START_US) // (3600 * 1_000_000)).astype(int)
    me_window["hour"] = ((me_window["time"] - WINDOW_START_US) // (3600 * 1_000_000)).astype(int)

    # Job event counts per hour
    ce_hourly = ce_window.groupby("hour").agg(
        total_events=("type", "count"),
        submits=("type", lambda s: (s == 0).sum()),
        schedules=("type", lambda s: (s == 3).sum()),
        kills=("type", lambda s: (s == 7).sum()),
        finishes=("type", lambda s: (s == 6).sum()),
        fails=("type", lambda s: (s == 5).sum()),
    )

    # Machine churn per hour (ADD=1, REMOVE=2)
    me_hourly = me_window.groupby("hour").agg(
        machines_added=("type", lambda s: (s == 1).sum()),
        machines_removed=("type", lambda s: (s == 2).sum()),
    )

    olap_hourly = ce_hourly.join(me_hourly, how="outer").fillna(0).reset_index()
    olap_hourly.to_csv(TABLES_DIR / "03_olap_rollup_hourly.csv", index=False)
    print("[+] Saved OLAP Roll-Up table to outputs/tables/03_olap_rollup_hourly.csv")

    # Plot OLAP Roll-Up Curves
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 9), sharex=True)

    ax1.plot(olap_hourly["hour"], olap_hourly["schedules"], label="Task/Job SCHEDULE", color="#1f77b4", lw=1.5)
    ax1.plot(olap_hourly["hour"], olap_hourly["kills"], label="Job KILL", color="#d62728", lw=1.5)
    ax1.plot(olap_hourly["hour"], olap_hourly["finishes"], label="Job FINISH", color="#2ca02c", lw=1.5)
    ax1.set_title("OLAP Roll-Up: Hourly Workload Dynamics (31 Days Trace Window)")
    ax1.set_ylabel("Hourly Event Volume")
    ax1.legend(loc="upper left")
    ax1.grid(True, linestyle=":", alpha=0.6)

    ax2.plot(olap_hourly["hour"], olap_hourly["machines_added"], label="Machine ADD (Capacity Expansion)", color="#3399e6", lw=1.2)
    ax2.plot(olap_hourly["hour"], olap_hourly["machines_removed"], label="Machine REMOVE (Downtime/Maintenance)", color="#ff7f0e", lw=1.2)
    ax2.set_title("Physical Infrastructure Churn (Machine ADD vs REMOVE)")
    ax2.set_xlabel("Elapsed Time (Hours since May 1, 2019)")
    ax2.set_ylabel("Machine Events / Hour")
    ax2.legend(loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.6)

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "03_olap_rollup_hourly.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved OLAP roll-up figure to outputs/figures/03_olap_rollup_hourly.png")

    # 2. OLAP Drill-Down: Priority Tier -> Tier x Scheduling Class -> Tier x SchedClass x Autoscaling Mode
    print("\nExecuting OLAP Drill-Down (Priority Tier x Scheduling Class x Autoscaling)...")
    jl = pd.read_csv(TABLES_DIR / "02_job_level_features.csv")

    drilldown = jl.groupby(["priority_tier", "scheduling_class", "vertical_scaling"]).agg(
        collections=("collection_id", "count"),
        finishes=("outcome", lambda s: (s == "FINISH").sum()),
        kills=("outcome", lambda s: (s == "KILL").sum()),
        fails=("outcome", lambda s: (s == "FAIL").sum()),
        abnormal_rate=("is_abnormal", "mean"),
        mean_tasks=("task_count", "mean"),
        mean_delay_s=("sched_delay_s", "mean"),
    ).reset_index()

    drilldown.to_csv(TABLES_DIR / "03_olap_drilldown_tier_sched_vs.csv", index=False)
    print("[+] Saved OLAP drill-down table to outputs/tables/03_olap_drilldown_tier_sched_vs.csv")

    # Heatmap of Abnormal Rate across Tier x Scheduling Class
    pivot_abnormal = jl.pivot_table(
        index="priority_tier", columns="scheduling_class", values="is_abnormal", aggfunc="mean"
    ).reindex(PRIORITY_TIERS_ORDER)

    fig, ax = plt.subplots(figsize=(8, 6))
    sns.heatmap(pivot_abnormal, annot=True, fmt=".3f", cmap="YlOrRd", cbar_kws={"label": "Abnormal Termination Rate (KILL / FAIL)"}, ax=ax)
    ax.set_title("OLAP Drill-Down: Failure/Kill Rate across Tier × Scheduling Class")
    ax.set_xlabel("Scheduling Class (Latency Sensitivity: 0=Batch -> 3=Revenue Service)")
    ax.set_ylabel("Borg Priority Tier")
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "03_olap_drilldown_heatmap.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved OLAP drill-down heatmap to outputs/figures/03_olap_drilldown_heatmap.png")

    print("\n[✓] Phase 4 completed successfully.")

if __name__ == "__main__":
    run_descriptive_stats()
    run_olap_analytics()
