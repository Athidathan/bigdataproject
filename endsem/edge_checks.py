"""Targeted raw-event regression cases for the production Spark as-of join."""

from .runtime import session
from .prepare import align_usage, FIRST


def check(spark):
    step = 300_000_000

    def t(i):
        return FIRST + i * step

    events = [
        (1, 0, t(0), 3, 0.8, 0.6),
        (1, 0, t(2), 10, 0.5, 0.4),
        (1, 0, t(4) - 1, 4, 0.5, 0.4),
        (1, 0, t(4), 3, 0.5, 0.4),
        (1, 0, t(5), 10, 0.5, 0.4),
        (1, 0, t(6), 10, 0.2, 0.4),
        (1, 0, t(6), 10, 0.3, 0.4),
        (1, 0, t(7), 10, 0.7, 0.6),
        (1, 0, t(9) + 1, 10, 0.1, 0.1),
        (1, 0, t(10), 7, 0.2, 0.3),
        (1, 0, t(11), 3, 0.2, 0.3),
        (1, 0, t(11), 7, 0.2, 0.3),
        (1, 0, t(12), 3, 0.2, 0.3),
    ]
    events = [(*row, 1 if row[2] < t(5) or row[2] == t(12) else 2) for row in events]
    events = spark.createDataFrame(
        events,
        "collection_id long, instance_index long, time long, type int, req_cpus double, req_mem double, machine_id long",
    )
    use = [
        (1, 0, 1 if i < 5 else 2, t(i), t(i + 1), 0.1, 0.2)
        for i in (0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12)
    ]
    use.append((2, 0, 1, t(3), t(4), 0.1, 0.2))
    raw = spark.createDataFrame(
        use,
        "collection_id long, instance_index long, machine_id long, start_time long, end_time long, avg_cpus double, avg_mem double",
    )
    aligned, clean = align_usage(raw, events, {})
    rows = {int((r.start_time - FIRST) / step): r for r in aligned.collect()}
    assert list(sorted(rows)) == [
        0,
        1,
        2,
        4,
        5,
        7,
        8,
    ]  # Missing request, conflict, mid-window change.
    assert [rows[i].req_cpus for i in (0, 1, 2)] == [0.8, 0.8, 0.5]
    assert (
        rows[1].episode_id == rows[2].episode_id
        and rows[2].episode_id != rows[4].episode_id
    )
    assert (
        rows[4].episode_id != rows[5].episode_id
        and rows[5].episode_id != rows[7].episode_id
    )
    assert rows[7].req_cpus == 0.7 and rows[7].episode_id == rows[8].episode_id
    aligned.unpersist()
    clean.unpersist()


if __name__ == "__main__":
    session_ = session()
    try:
        check(session_)
        print("Raw-event edge checks passed")
    finally:
        session_.stop()
