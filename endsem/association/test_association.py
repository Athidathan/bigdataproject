import itertools
import unittest

from endsem.association import _condensed, _mine_root, _outcome_rule, _verify_condensed


class ExactPatternTests(unittest.TestCase):
    def test_prefix_search_matches_brute_force_at_every_length(self):
        baskets = [set("abcd"), set("abc"), set("abc"), set("ad"), set("bd"), set()]
        universe = sorted(set.union(*baskets))
        all_postings = [(item, sum(1 << i for i, basket in enumerate(baskets) if item in basket)) for item in universe]
        for minimum in (1, 2, 3, 4, 5):
            postings = [(item, bits) for item, bits in all_postings if bits.bit_count() >= minimum]
            for cap in (1, 2, 3, None):
                with self.subTest(minimum=minimum, cap=cap):
                    found = dict(itertools.chain.from_iterable(
                        _mine_root(root, postings, minimum, cap) for root in range(len(postings))
                    ))
                    expected = {}
                    for length in range(1, (cap or len(universe)) + 1):
                        for items in itertools.combinations(universe, length):
                            count = sum(set(items) <= basket for basket in baskets)
                            if count >= minimum:
                                expected[items] = count
                    self.assertEqual(found, expected)

    def test_closed_preserves_counts_but_maximal_only_covers(self):
        patterns = {("A",): 4, ("B",): 3, ("C",): 2, ("A", "B"): 3, ("A", "C"): 2, ("B", "C"): 2, ("A", "B", "C"): 2}
        closed, maximal = _condensed(patterns)
        self.assertEqual(closed, {("A",), ("A", "B"), ("A", "B", "C")})
        self.assertEqual(maximal, {("A", "B", "C")})
        _verify_condensed(patterns, closed, maximal)

    def test_rule_uses_a_single_outcome_and_integer_supports(self):
        patterns = {
            ("A",): 10, ("Outcome=KILL",): 5, ("A", "Outcome=KILL"): 4,
            ("Outcome=FAIL",): 5, ("Outcome=FAIL", "Outcome=KILL"): 1,
        }
        rule = _outcome_rule(patterns, 100)
        self.assertEqual(rule["antecedent"], ("A",))
        self.assertEqual(rule["consequent"], "Outcome=KILL")
        self.assertEqual(rule["joint_count"], 4)
        self.assertEqual(rule["support"], 0.04)
        self.assertEqual(rule["confidence"], 0.4)
        self.assertEqual(rule["lift"], 8)
