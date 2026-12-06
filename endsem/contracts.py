"""Endsem interface v1. All four shared datasets are Parquet, sorted only on explicit reads."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "endsem_results" / "data"
RESULTS = ROOT / "endsem_results"
SEED = 42
FEATURES = [
    "priority",
    "scheduling_class",
    "scheduler",
    "vertical_scaling",
    "is_child_job",
    "has_machine_limit",
]
PROFILE = ["cpu_ratio_mean", "cpu_ratio_std", "mem_ratio_mean", "mem_ratio_std"]
SCHEMAS = {
    "job_baskets": "collection_id long, items array<string>",
    "job_examples": "collection_id long, submit_time long, terminal_time long, split string, label double, outcome string, user string, "
    + ", ".join(f"{c} double" for c in FEATURES),
    "task_windows": "collection_id long, instance_index long, machine_id long, start_time long, end_time long, duration_s double, avg_cpus double, avg_mem double, req_cpus double, req_mem double, episode_id long, split string",
    "task_profiles": "collection_id long, instance_index long, episode_id long, cutoff_time long, split string, "
    + ", ".join(f"{c} double" for c in PROFILE),
}


def fixture_rows():
    """Small deterministic, typed examples for contract consumers."""
    examples, windows, profiles = [], [], []
    for i in range(90):
        split = "train" if i < 54 else "validation" if i < 72 else "test"
        positive = i % 3 == 0
        stamp = 600_000_000 + i * 4_000_000_000
        examples.append(
            (
                i,
                stamp,
                stamp + 100,
                split,
                float(positive),
                "KILL" if positive else "FINISH",
                str(i % 7),
                float(i % 3),
                1.0,
                0.0,
                1.0,
                float(positive),
                0.0,
            )
        )
        cpu, mem = (i % 7 + 1) / 10, (i % 5 + 1) / 10
        for j in range(10):
            t = stamp + j * 300_000_000
            windows.append(
                (i, 0, 1, t, t + 300_000_000, 300.0, cpu, mem, 1.0, 1.0, 1, split)
            )
        profiles.append((i, 0, 1, stamp + 900_000_000, split, cpu, 0.0, mem, 0.0))
    return {
        "job_baskets": [(i, ["A", "B"] if i % 2 else ["A", "C"]) for i in range(90)],
        "job_examples": examples,
        "task_windows": windows,
        "task_profiles": profiles,
    }
