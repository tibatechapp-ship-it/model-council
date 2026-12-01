"""Contract tests for the frozen B/C/D adapter specification.

These tests validate the source-task fixture and its conservative admission
status. They do NOT claim semantic equivalence with Popper.
"""

import json
import os
import unittest


FIXTURE = (
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "benchmarks",
        "popper_adapter",
        "bcd_source_cases.json",
    )
)


class PopperAdapterSpecificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIXTURE, encoding="utf-8") as fixture_file:
            cls.data = json.load(fixture_file)

    def test_schema_and_source_identity_are_pinned(self):
        self.assertEqual(self.data["schema_version"], "0.1.0")
        self.assertEqual(self.data["source"]["version"], "2.3.1")
        self.assertEqual(self.data["source"]["relation"], {"name": "E", "arity": 2})
        self.assertEqual(self.data["source"]["variables"], ["x", "y", "z"])

    def test_source_search_bounds_are_explicit(self):
        grammar = self.data["source"]["candidate_grammar"]
        self.assertEqual(grammar["body_literals_min"], 1)
        self.assertEqual(grammar["body_literals_max"], 2)
        self.assertEqual(grammar["head_literals"], 1)
        self.assertEqual(grammar["polarity"], "positive_only")
        self.assertFalse(grammar["functions"])
        self.assertFalse(grammar["constants"])
        self.assertFalse(grammar["recursion"])
        bounds = self.data["source"]["model_bounds"]
        self.assertEqual(bounds["primary_domain_sizes"], [1, 2, 3])
        self.assertEqual(bounds["independent_recheck_domain_sizes"], [4])

    def test_b_c_d_premises_match_the_source_definitions(self):
        cases = {case["id"]: case for case in self.data["cases"]}
        self.assertEqual(set(cases), {"B", "C", "D"})
        self.assertEqual(cases["B"]["label"], "trans")
        self.assertEqual(
            cases["B"]["premises"],
            [{"body": [["x", "y"], ["y", "z"]], "head": ["x", "z"]}],
        )
        self.assertEqual(cases["C"]["label"], "sym")
        self.assertEqual(
            cases["C"]["premises"],
            [{"body": [["x", "y"]], "head": ["y", "x"]}],
        )
        self.assertEqual(cases["D"]["label"], "cyclic")
        self.assertEqual(
            cases["D"]["premises"],
            [{"body": [["x", "y"], ["y", "z"]], "head": ["z", "x"]}],
        )

    def test_bounded_reference_sizes_are_not_misreported(self):
        cases = {case["id"]: case for case in self.data["cases"]}
        self.assertEqual(
            {key: cases[key]["bounded_reference_size"] for key in ("B", "C", "D")},
            {"B": 1, "C": 0, "D": 5},
        )
        self.assertIsNone(cases["C"]["recall"])
        self.assertIn("empty bounded reference", cases["C"]["note"])

    def test_direct_translation_is_not_comparable_until_equivalence_is_proven(self):
        for case in self.data["cases"]:
            self.assertEqual(case["popper_direct_translation"], "not_comparable")

    def test_prior_simulation_is_not_a_popper_comparison(self):
        boundary = self.data["evidence_boundary"]
        self.assertTrue(boundary["reference_is_bounded_not_unbounded_truth"])
        self.assertEqual(boundary["proposer_in_prior_run"], "SimulatedProposer")
        self.assertFalse(boundary["prior_run_is_popper_comparison"])


if __name__ == "__main__":
    unittest.main()
