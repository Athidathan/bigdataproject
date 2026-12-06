"""Independent contract checks over materialized inputs, using exact integer timestamps."""

import json
import numpy as np
import pandas as pd
from .contracts import RESULTS, FEATURES, PROFILE


def verify(data):
    jobs = pd.read_parquet(data / "job_examples")
    windows = pd.read_parquet(data / "task_windows").sort_values(
        ["collection_id", "instance_index", "start_time"]
    )
    profiles = pd.read_parquet(data / "task_profiles")
    baskets = pd.read_parquet(data / "job_baskets")
    assert jobs.collection_id.is_unique and baskets.collection_id.is_unique
    assert all(list(row) == sorted(set(row)) for row in baskets["items"])
    assert set(jobs.outcome) <= {"KILL", "LOST", "FAIL", "FINISH"}
    assert (jobs.outcome.ne("FINISH") == jobs.label).all()
    assert (jobs.terminal_time >= jobs.submit_time).all()
    assert jobs[FEATURES].notna().all().all()
    for early, late in [("train", "validation"), ("validation", "test")]:
        assert (
            jobs.loc[jobs.split == early, "terminal_time"].max()
            < jobs.loc[jobs.split == late, "submit_time"].min()
        )
    key = ["collection_id", "instance_index"]
    ek = key + ["episode_id"]
    assert not windows.duplicated(key + ["start_time"]).any()
    groups = windows.groupby(ek, sort=False)
    previous = groups.end_time.shift()
    assert (previous.isna() | previous.eq(windows.start_time)).all()
    assert groups.machine_id.nunique().max() == 1
    assert (windows.req_cpus.gt(0) & windows.req_mem.gt(0)).all()
    assert np.allclose(
        windows.duration_s, (windows.end_time - windows.start_time) / 1e6
    )
    assert not profiles.duplicated(key).any()
    first = groups.head(3).copy()
    for r in ["cpu", "mem"]:
        first[r] = (
            first["avg_cpus" if r == "cpu" else "avg_mem"]
            / first["req_cpus" if r == "cpu" else "req_mem"]
        )
    g = first.groupby(ek)
    reconstructed = (
        g[["cpu", "mem"]]
        .mean()
        .add_suffix("_ratio_mean")
        .join(g[["cpu", "mem"]].std(ddof=0).add_suffix("_ratio_std"))
    )
    reconstructed["cutoff_time"] = g.end_time.max()
    reconstructed = (
        reconstructed[g.size() == 3]
        .reset_index()
        .sort_values("cutoff_time")
        .drop_duplicates(key)
    )
    actual = profiles.set_index(key).sort_index()
    expect = reconstructed.set_index(key).sort_index()
    assert actual.index.equals(expect.index)
    assert (actual.cutoff_time == expect.cutoff_time).all() and np.allclose(
        actual[PROFILE], expect[PROFILE]
    )
    return {
        "unique_baskets": len(baskets),
        "eligible_jobs": len(jobs),
        "eligible_windows": len(windows),
        "independently_reconstructed_profiles": len(profiles),
        "outcomes": jobs.groupby(["split", "outcome"])
        .size()
        .unstack(fill_value=0)
        .to_dict("index"),
    }


if __name__ == "__main__":
    print(json.dumps(verify(RESULTS / "data"), indent=2))
