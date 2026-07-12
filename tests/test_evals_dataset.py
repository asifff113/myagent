"""Phase 8 checks: the eval dataset loads and is well-formed (offline)."""

from evals.run import load_dataset

VALID_TYPES = {"RESEARCH", "BUILD", "REVIEW", "CREATIVE", "MIXED"}
VALID_COMPLEXITY = {"LOW", "MEDIUM", "HIGH"}


def test_dataset_loads_with_cases():
    ds = load_dataset()
    assert len(ds.cases) >= 8


def test_every_case_has_valid_expectations():
    for case in load_dataset().cases:
        expected = case.expected_output
        assert expected["task_type"] in VALID_TYPES, case.name
        assert expected["complexity"] in VALID_COMPLEXITY, case.name
        assert isinstance(case.inputs, str) and case.inputs, case.name
