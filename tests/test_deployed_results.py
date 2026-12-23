"""Made-up households give the results the deployed server gave on 2026-12-23.

It runs the versions in scripts/modal_household_requirements.txt.
"""

import json
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from nj_credit_calc.household import calculate_household_impact

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import modal_household_endpoint as endpoint  # noqa: E402

CASES = json.loads(
    Path(__file__).with_name("deployed_results.json").read_text()
)


def test_the_model_is_the_deployed_one():
    assert version("policyengine-us") == "1.768.2"


def compare(result, expected, name="result"):
    """The saved charts hold every twentieth point."""
    if isinstance(expected, dict):
        assert result.keys() == expected.keys(), name
        for key, value in expected.items():
            compare(result[key], value, f"{name}.{key}")
    else:
        points = result[::20] if isinstance(result, list) else result
        # Differences between large 32-bit amounts can be off by two cents.
        assert points == pytest.approx(expected, rel=1e-6, abs=0.05), name


@pytest.mark.parametrize("case", CASES)
def test_results_match_the_deployed_server(case):
    result = calculate_household_impact(
        **endpoint.read_inputs(case["request"])
    )
    compare(result, case["response"])
