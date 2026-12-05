"""Focused regression tests for Phase 3.3-A benchmark scoring.

All inputs are neutral synthetic values. No routing engine is imported and no
repository source is read, so a failure here is a scorer defect rather than a
router regression.
"""
import unittest

from benchmarks.benchmark_scoring import (
    BenchmarkInputError,
    aggregate_scores,
    budget_result,
    latency_summary,
    merge_ranges,
    normalize_repo_path,
    percentile_nearest_rank,
    score_scenario,
)


def route_with(*paths, symbols=None, **extra):
    entries = []
    for path in paths:
        entry = {"path": path}
        if symbols and path in symbols:
            entry["symbols"] = symbols[path]
        entries.append(entry)
    route = {"selected_files": entries}
    route.update(extra)
    return route


class CompleteAndPartialRetrievalTests(unittest.TestCase):
    def test_complete_retrieval_scores_every_dimension_at_one(self):
        scenario = {
            "id": "complete",
            "files": [
                {"path": "src/ui.ts", "label": "critical"},
                {"path": "src/api.ts", "label": "supporting"},
            ],
            "symbols": [
                {"path": "src/api.ts", "qualified_identity": "Demo.Api.Save", "line": 10},
            ],
            "execution_hops": [
                {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API_ENDPOINT"},
            ],
            "confidence_ceiling": "high",
            "implementation_ready": True,
        }
        route = route_with(
            "src/ui.ts", "src/api.ts",
            symbols={"src/api.ts": [{"name": "Save", "line": 10}]},
            observed_execution_hops=[
                {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API_ENDPOINT"},
            ],
            route_confidence={"level": "high"},
            readiness={
                "implementation_ready": True,
                "readiness_coverage": 1.0,
                "readiness_coverage_dimensions": {
                    "retrieval": True, "execution_path": True,
                    "implementation": True, "verification": True,
                },
            },
        )
        score = score_scenario(scenario, route)
        for key in (
            "critical_file_recall", "critical_symbol_recall", "labeled_precision",
            "applicable_execution_hop_completeness",
        ):
            self.assertEqual(score[key]["value"], 1.0, key)
        self.assertEqual(score["readiness_coverage"]["value"], 1.0)
        self.assertEqual(score["false_confidence"]["count"], 0)
        self.assertEqual(score["false_implementation_ready"]["count"], 0)

    def test_partial_retrieval_preserves_raw_numerator_and_denominator(self):
        scenario = {"files": [
            {"path": "a.py", "label": "critical"},
            {"path": "b.py", "label": "critical"},
        ]}
        score = score_scenario(scenario, route_with("a.py"))
        self.assertEqual(score["critical_file_recall"], {
            "numerator": 1, "denominator": 2, "value": 0.5,
        })

    def test_zero_retrieval_is_zero_recall_and_undefined_precision(self):
        score = score_scenario(
            {"files": [{"path": "expected.ts", "label": "critical"}]},
            route_with(),
        )
        self.assertEqual(score["critical_file_recall"]["value"], 0.0)
        self.assertIsNone(score["labeled_precision"]["value"])


class DuplicateAndRangeTests(unittest.TestCase):
    def test_duplicate_files_and_symbols_do_not_inflate_scores(self):
        scenario = {
            "files": [{"path": "src/a.ts", "label": "critical"}],
            "symbols": [
                {"path": "src/a.ts", "qualified_identity": "A.save", "label": "critical"},
            ],
        }
        route = route_with(
            "src/a.ts", "SRC\\A.TS",
            symbols={"src/a.ts": [
                {"qualified_name": "A.save"},
                {"qualified_name": "A.save"},
            ]},
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["counts"]["selected_files"], 1)
        self.assertEqual(score["critical_symbol_recall"]["numerator"], 1)
        self.assertEqual(score["critical_symbol_recall"]["denominator"], 1)
        self.assertLessEqual(score["critical_symbol_recall"]["value"], 1.0)

    def test_duplicate_reference_entries_never_exceed_one(self):
        scenario = {"files": [
            {"path": "src/a.ts", "label": "critical"},
            {"path": "SRC\\A.TS", "label": "critical"},
        ]}
        score = score_scenario(scenario, route_with("src/a.ts", "src/a.ts"))
        self.assertEqual(score["critical_file_recall"]["numerator"], 1)
        self.assertEqual(score["critical_file_recall"]["denominator"], 1)
        self.assertLessEqual(score["critical_file_recall"]["value"], 1.0)

    def test_overlapping_ranges_merge_and_do_not_create_symbol_evidence(self):
        self.assertEqual(
            merge_ranges([[1, 8], [4, 12], [13, 14], [30, 31]]),
            [[1, 14], [30, 31]],
        )
        route = {
            "selected_files": [{
                "path": "src/a.cs",
                "line_ranges": [[1, 8], [4, 12]],
                "symbols": [{"name": "Outside", "line": 50}],
            }],
        }
        score = score_scenario(
            {"symbols": [{"path": "src/a.cs", "qualified_identity": "A.Outside", "line": 50}]},
            route,
        )
        self.assertEqual(score["critical_symbol_recall"]["value"], 0.0)
        self.assertEqual(score["counts"]["selected_symbol_evidence"], 0)

    def test_symbol_inside_merged_overlap_is_counted_once(self):
        route = {
            "selected_files": [{
                "path": "src/a.cs",
                "line_ranges": [[1, 8], [4, 12]],
                "symbols": [{"name": "Save", "line": 6}, {"name": "Save", "line": 6}],
            }],
        }
        score = score_scenario(
            {"symbols": [{"path": "src/a.cs", "qualified_identity": "A.Save", "line": 6}]},
            route,
        )
        self.assertEqual(score["critical_symbol_recall"], {
            "numerator": 1, "denominator": 1, "value": 1.0,
        })


class PrecisionAndIrrelevanceTests(unittest.TestCase):
    def test_irrelevant_files_reduce_precision_and_unjudged_are_excluded(self):
        scenario = {"files": [
            {"path": "critical.py", "label": "critical"},
            {"path": "support.py", "label": "supporting"},
            {"path": "noise.py", "label": "irrelevant"},
        ]}
        score = score_scenario(
            scenario,
            route_with("critical.py", "support.py", "noise.py", "unjudged.py"),
        )
        self.assertEqual(score["critical_file_recall"]["value"], 1.0)
        self.assertEqual(score["labeled_precision"], {
            "numerator": 2, "denominator": 3, "value": round(2 / 3, 8),
        })
        self.assertEqual(score["counts"]["unjudged_selected_files"], 1)
        self.assertEqual(score["unjudged_selected_files"], ["unjudged.py"])

    def test_only_unjudged_selected_files_gives_undefined_precision(self):
        score = score_scenario(
            {"files": [{"path": "known.py", "label": "critical"}]},
            route_with("unknown.py"),
        )
        self.assertIsNone(score["labeled_precision"]["value"])
        self.assertEqual(score["labeled_precision"]["denominator"], 0)


class ExecutionHopTests(unittest.TestCase):
    def test_missing_relationship_and_wrong_direction_are_not_matched(self):
        scenario = {"execution_hops": [
            {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API"},
            {"from": "src/api.ts", "to": "src/db.cs", "relation": "PERSISTS"},
        ]}
        route = route_with(
            "src/ui.ts", "src/api.ts", "src/db.cs",
            observed_execution_hops=[
                {"from": "src/api.ts", "to": "src/ui.ts", "relation": "CALLS_API"},
            ],
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"], {
            "numerator": 0, "denominator": 2, "value": 0.0,
        })
        self.assertEqual(len(score["missing_execution_hops"]), 2)

    def test_non_applicable_hops_do_not_enter_the_denominator(self):
        scenario = {"execution_hops": [
            {"from": "src/ui.ts", "to": "src/api.ts", "applicable": True},
            {"from": "src/worker.ts", "to": "src/db.ts", "applicable": False},
        ]}
        route = route_with(
            "src/ui.ts", "src/api.ts", "src/worker.ts", "src/db.ts",
            observed_execution_hops=[{"from": "src/ui.ts", "to": "src/api.ts"}],
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["denominator"], 1)
        self.assertEqual(score["non_applicable_execution_hops"], 1)
        self.assertEqual(score["counts"]["non_applicable_hops"], 1)

    def test_hop_with_unselected_endpoint_is_not_credited(self):
        scenario = {"execution_hops": [
            {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API"},
        ]}
        route = route_with(
            "src/ui.ts",
            observed_execution_hops=[
                {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API"},
            ],
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["numerator"], 0)
        self.assertEqual(score["counts"]["rejected_hop_evidence"], 1)

    def test_extra_unreferenced_hop_does_not_change_completeness(self):
        scenario = {"execution_hops": [
            {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API"},
        ]}
        route = route_with(
            "src/ui.ts", "src/api.ts", "src/extra.ts",
            observed_execution_hops=[
                {"from": "src/ui.ts", "to": "src/api.ts", "relation": "CALLS_API"},
                {"from": "src/api.ts", "to": "src/extra.ts", "relation": "CALLS_API"},
            ],
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"], {
            "numerator": 1, "denominator": 1, "value": 1.0,
        })


class ConfidenceAndReadinessTests(unittest.TestCase):
    def test_false_readiness_and_false_confidence_are_counted(self):
        scenario = {"confidence_ceiling": "low", "implementation_ready": False}
        route = {
            "route_confidence": {"level": "high"},
            "readiness": {"implementation_ready": True},
        }
        score = score_scenario(scenario, route)
        self.assertEqual(score["false_confidence"]["count"], 1)
        self.assertEqual(score["false_implementation_ready"]["count"], 1)

    def test_false_negative_readiness_is_reported_separately(self):
        scenario = {"implementation_ready": True}
        route = {"readiness": {"implementation_ready": False}}
        score = score_scenario(scenario, route)
        self.assertEqual(score["false_implementation_ready"]["count"], 0)
        self.assertEqual(score["false_implementation_ready"]["missed"], 1)

    def test_all_incomplete_routes_at_high_confidence_are_false_confidence(self):
        scenarios = [
            {"id": "incomplete-1", "confidence_ceiling": "low", "implementation_ready": False},
            {"id": "incomplete-2", "confidence_ceiling": "low", "implementation_ready": False},
        ]
        scores = [
            score_scenario(case, {
                "route_confidence": {"level": "high"},
                "readiness": {"implementation_ready": False},
            })
            for case in scenarios
        ]
        aggregate = aggregate_scores(scores)
        self.assertEqual(aggregate["false_confidence_cases"], {"numerator": 2, "denominator": 2})
        self.assertEqual(aggregate["false_implementation_ready_cases"]["numerator"], 0)
        self.assertEqual(aggregate["false_implementation_ready_cases"]["denominator"], 2)

    def test_readiness_coverage_uses_assessed_dimensions(self):
        route = {"readiness": {
            "readiness_coverage": 0.75,
            "readiness_coverage_dimensions": {
                "retrieval": True, "execution_path": True,
                "implementation": False, "verification": True,
            },
        }}
        score = score_scenario({}, route)
        self.assertEqual(score["readiness_coverage"]["numerator"], 3)
        self.assertEqual(score["readiness_coverage"]["denominator"], 4)
        self.assertEqual(score["readiness_coverage"]["value"], 0.75)

    def test_missing_readiness_is_unassessable_not_a_pass(self):
        score = score_scenario({}, {})
        self.assertFalse(score["readiness_coverage"]["assessable"])
        self.assertIsNone(score["readiness_coverage"]["value"])
        self.assertFalse(score["false_implementation_ready"]["assessable"])


class RouteEmittedHopTests(unittest.TestCase):
    """Hops must be attributable to relationships the route actually emitted."""

    def test_handoff_integration_dependency_credits_directed_hop(self):
        scenario = {"execution_hops": [
            {"from": "src/api.ts", "to": "src/db.cs", "relation": "calls"},
        ]}
        route = route_with(
            "src/api.ts", "src/db.cs",
            handoff={"integration_dependencies": [
                {"from": "src/api.ts", "to": "src/db.cs",
                 "relation": "CALLS_TYPED_METHOD", "evidence": "save"},
            ]},
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["numerator"], 1)
        self.assertEqual(score["counts"]["rejected_hop_evidence"], 0)

    def test_selected_endpoints_without_emitted_relationship_are_not_a_hop(self):
        scenario = {"execution_hops": [
            {"from": "src/api.ts", "to": "src/db.cs", "relation": "calls"},
        ]}
        # Both files selected, but the route emitted no relationship evidence.
        route = route_with("src/api.ts", "src/db.cs")
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["numerator"], 0)
        self.assertEqual(score["counts"]["required_hops"], 1)

    def test_reversed_emitted_hop_does_not_match(self):
        scenario = {"execution_hops": [
            {"from": "src/api.ts", "to": "src/db.cs", "relation": "calls"},
        ]}
        route = route_with(
            "src/api.ts", "src/db.cs",
            handoff={"integration_dependencies": [
                {"from": "src/db.cs", "to": "src/api.ts", "relation": "CALLS_TYPED_METHOD"},
            ]},
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["numerator"], 0)

    def test_emitted_hop_with_unselected_endpoint_is_rejected(self):
        scenario = {"execution_hops": [
            {"from": "src/api.ts", "to": "src/db.cs", "relation": "calls"},
        ]}
        route = route_with(
            "src/api.ts",
            handoff={"integration_dependencies": [
                {"from": "src/api.ts", "to": "src/db.cs", "relation": "CALLS_TYPED_METHOD"},
            ]},
        )
        score = score_scenario(scenario, route)
        self.assertEqual(score["applicable_execution_hop_completeness"]["numerator"], 0)
        self.assertEqual(score["counts"]["rejected_hop_evidence"], 1)

    def test_relation_families_do_not_match_across_families(self):
        cases = [
            ("uses_type", "CALLS_API_ENDPOINT", False),
            ("imports", "CALLS_IMPORTED_SYMBOL", False),
            ("calls", "CALLS_TYPED_METHOD", True),
            ("uses_type", "REFERENCES_TYPE", True),
        ]
        for required, emitted, expected in cases:
            with self.subTest(required=required, emitted=emitted):
                scenario = {"execution_hops": [
                    {"from": "src/a.ts", "to": "src/b.ts", "relation": required},
                ]}
                route = route_with(
                    "src/a.ts", "src/b.ts",
                    handoff={"integration_dependencies": [
                        {"from": "src/a.ts", "to": "src/b.ts", "relation": emitted},
                    ]},
                )
                score = score_scenario(scenario, route)
                self.assertEqual(
                    score["applicable_execution_hop_completeness"]["numerator"],
                    1 if expected else 0,
                )


class ReadinessScopeTests(unittest.TestCase):
    def test_component_readiness_reports_dimensions_not_scenarios(self):
        route = {"readiness": {
            "implementation_ready": False,
            "retrieval": {"score": 0.1},
            "execution_path": {"score": 0.4},
            "implementation": {"score": 0.0},
            "verification": {"score": 0.2},
        }}
        score = score_scenario({}, route)
        coverage = score["readiness_coverage"]
        self.assertTrue(coverage["scenario_assessed"])
        self.assertEqual(coverage["numerator"], 4)
        self.assertEqual(coverage["denominator"], 4)
        self.assertEqual(coverage["dimension_basis"], "readiness_components")

    def test_aggregate_separates_assessed_dimensions_from_scenarios(self):
        route = {"readiness": {
            "retrieval": {"score": 0.1},
            "execution_path": {"score": 0.4},
            "implementation": {"score": 0.0},
            "verification": {"score": 0.2},
        }}
        scores = [score_scenario({"id": f"s{index}"}, route) for index in range(2)]
        aggregate = aggregate_scores(scores)
        self.assertEqual(aggregate["readiness_coverage"]["dimensions_assessed"], 8)
        self.assertEqual(aggregate["readiness_coverage"]["dimensions_total"], 8)
        self.assertEqual(aggregate["readiness_coverage"]["scenarios_assessed"], 2)
        self.assertEqual(aggregate["readiness_scenarios_assessed"], 2)

    def test_scalar_only_readiness_is_flagged_as_scalar(self):
        score = score_scenario({}, {"readiness": {"readiness_coverage": 1.0}})
        coverage = score["readiness_coverage"]
        self.assertEqual(coverage["dimension_basis"], "reported_scalar")
        self.assertEqual(coverage["dimensions"], {})


class BudgetAndLatencyTests(unittest.TestCase):
    def test_budget_violations_are_explicit(self):
        ok = score_scenario({}, {
            "token_plan": {"source_reading_tokens": 500, "available_source_budget": 600},
        }, requested_budget=1000)
        self.assertFalse(ok["budget"]["violation"])

        over_source = score_scenario({}, {
            "token_plan": {"source_reading_tokens": 700, "available_source_budget": 600},
        }, requested_budget=1000)
        self.assertTrue(over_source["budget"]["violation"])

        over_cap = score_scenario({}, {
            "token_plan": {"source_reading_tokens": 500, "available_source_budget": 700},
        }, requested_budget=1000)
        self.assertTrue(over_cap["budget"]["violation"])

    def test_unverified_budget_is_not_reported_as_a_violation(self):
        score = score_scenario({}, {})
        self.assertFalse(score["budget"]["verified"])
        self.assertIsNone(score["budget"]["violation"])

    def test_budget_can_be_verified_without_any_retrieval_labels(self):
        budget = budget_result({
            "token_plan": {"source_reading_tokens": 9_600, "available_source_budget": 9_600},
        }, 16_000)
        self.assertTrue(budget["verified"])
        self.assertFalse(budget["violation"])

    def test_latency_percentiles_are_nearest_rank(self):
        self.assertEqual(percentile_nearest_rank([1, 2, 3, 4, 5], 0.95), 5.0)
        self.assertEqual(percentile_nearest_rank([1, 2, 3, 4], 0.50), 2.0)
        self.assertIsNone(percentile_nearest_rank([], 0.95))
        self.assertEqual(latency_summary([3, 1, 2]), {
            "count": 3, "median": 2.0, "p95": 3.0, "max": 3.0,
        })


class PathNormalizationTests(unittest.TestCase):
    def test_windows_absolute_paths_normalize_against_the_repository_root(self):
        self.assertEqual(
            normalize_repo_path(r"C:\Work\Repo\src\A.cs", r"c:\work\repo"),
            "src/a.cs",
        )

    def test_absolute_and_escaping_paths_are_rejected(self):
        with self.assertRaises(BenchmarkInputError):
            normalize_repo_path(r"C:\outside\file.cs")
        with self.assertRaises(BenchmarkInputError):
            normalize_repo_path("../outside/file.cs")

    def test_conflicting_reference_labels_fail_closed(self):
        with self.assertRaises(BenchmarkInputError):
            score_scenario({"files": [
                {"path": "a.py", "label": "critical"},
                {"path": "A.PY", "label": "irrelevant"},
            ]}, {})


class AggregateTests(unittest.TestCase):
    def test_aggregate_uses_raw_counts_not_rounded_means(self):
        rows = [
            score_scenario(
                {"files": [{"path": "a", "label": "critical"}]},
                route_with("a"),
            ),
            score_scenario(
                {"files": [
                    {"path": "b", "label": "critical"},
                    {"path": "c", "label": "critical"},
                    {"path": "d", "label": "critical"},
                ]},
                route_with("b", "c"),
            ),
        ]
        aggregate = aggregate_scores(rows)
        self.assertEqual(aggregate["critical_file_recall"], {
            "numerator": 3, "denominator": 4, "value": 0.75,
        })
        self.assertEqual(aggregate["scenario_count"], 2)
        self.assertEqual(aggregate["zero_critical_file_recall_routes"], 0)


if __name__ == "__main__":
    unittest.main()
