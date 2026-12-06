import unittest
from types import SimpleNamespace

from endsem.optimization import (
    BASELINES,
    _decode,
    _genetic_search,
    _metrics,
    _replay_features,
    _score_partition,
    _violation,
)


def _window(start, usage=0.2, episode=1, split="validation", duration=1, machine=1):
    return SimpleNamespace(collection_id=3, instance_index=2, episode_id=episode, machine_id=machine,
                           split=split, start_time=start, end_time=start + duration, duration_s=float(duration),
                           avg_cpus=usage, avg_mem=usage, req_cpus=1.0, req_mem=1.0)


class ReplayTests(unittest.TestCase):
    def test_replay_uses_preceding_windows_and_restarts_after_split_gap_or_machine(self):
        first = [_window(0, 0.1), _window(1, 0.2), _window(2, 0.3), _window(3, 0.9)]
        features = list(_replay_features(first + [_window(4, split="test"), _window(6), _window(7, machine=2)], (3,)))
        self.assertEqual([bool(values) for _, values in features], [False, False, False, True, False, False, False])
        self.assertAlmostEqual(features[3][1][3][0][0], 0.25)
        self.assertEqual(features[3][1][3][3], (0.3, 0.3))

    def test_duration_weighting_warmup_and_exceedance_metrics(self):
        policies = BASELINES + (_decode(0),)
        rows = [_window(0), _window(1), _window(2), _window(3, 0.8, duration=2)]
        [(totals, trace)] = _score_partition(iter(rows), policies, (3, 2, 1))
        original, fixed, trailing, dynamic = _metrics(totals, policies)
        self.assertEqual(len(trace), len(rows))
        self.assertEqual(original["cpu_exceedances"], 0)
        self.assertEqual(fixed["cpu_exceedances"], 1)
        self.assertEqual(fixed["cpu_duration_weighted_exceedance_rate"], 0.4)
        self.assertEqual(fixed["cpu_savings"], 0.25)
        self.assertEqual(trailing["warmup_windows"], 4)
        self.assertEqual(dynamic["warmup_windows"], 3)
        self.assertEqual(dynamic["warmup_duration_fraction"], 0.6)
        self.assertAlmostEqual(dynamic["cpu_savings"], 0.32)
        self.assertAlmostEqual(dynamic["cpu_exceedance_usage_seconds"], 1.2)

    def test_request_capped_at_original(self):
        rows = [_window(0, 1.1), _window(1, 1.2), _window(2, 1.3), _window(3, 1.0)]
        policies = (BASELINES[0], _decode(63))
        [(totals, trace)] = _score_partition(iter(rows), policies, (3, 2, 1))
        self.assertEqual(trace[-1][-2:], (1.0, 1.0))
        self.assertEqual(_metrics(totals, policies)[1]["objective"], 0.0)

    def test_integer_constraint_and_reproducible_elitism(self):
        baseline = dict(windows=200, cpu_exceedances=10, mem_exceedances=5)
        self.assertEqual(_violation(dict(cpu_exceedances=12, mem_exceedances=7), baseline), 0)
        self.assertEqual(_violation(dict(cpu_exceedances=13, mem_exceedances=7), baseline), 100)
        scores = {code: dict(code=code, objective=code / 256, cpu_exceedances=10, mem_exceedances=5, feasible=True)
                  for code in range(256)}
        winner, history = _genetic_search(scores, baseline, 42)
        self.assertEqual((winner, history), _genetic_search(scores, baseline, 42))
        self.assertEqual(winner, 255)
        self.assertEqual(len(history), 21)
        objectives = [step["best_objective"] for step in history]
        self.assertEqual(objectives, sorted(objectives))
