"""The household calculator gives the model numbers and refuses other text."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import policyengine_us
import pytest
from fastapi.testclient import TestClient

from nj_credit_calc import household
from nj_credit_calc.number_inputs import NumberInputError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import modal_household_endpoint as endpoint  # noqa: E402

PAYLOAD = {
    "age_head": 32,
    "age_spouse": 30,
    "dependent_ages": [2, 5],
    "income": 30_000,
    "year": 2026,
    "max_earnings": 100_000,
    "state_code": "NJ",
}
# The prior-law simulation and the current-law one get the same household.
HOUSEHOLDS = [household.build_household_situation(**PAYLOAD)] * 2
OTHER_TEXT = ["abc", "12 apples", "1,200", "nan", ""]


@pytest.fixture
def given_to_the_model(monkeypatch):
    """The households the calculator builds simulations from."""
    received = []

    class Simulation:
        default_tax_benefit_system_instance = (
            policyengine_us.Simulation.default_tax_benefit_system_instance
        )

        def __init__(self, situation, reform=None):
            received.append(situation)

        def calculate(self, variable, period, map_to=None):
            return np.array([0.0, 100_000.0])

    monkeypatch.setattr(policyengine_us, "Simulation", Simulation)
    return received


@pytest.fixture
def client(monkeypatch):
    """The web app, with jobs that run here when their result is asked for."""
    sweep = endpoint.compute_household_sweep
    jobs = {}

    class Job:
        def __init__(self, payload):
            self.payload = payload
            self.object_id = f"job-{len(jobs)}"
            jobs[self.object_id] = self

        def get(self, timeout):
            return sweep.local(self.payload)

    monkeypatch.setattr(
        endpoint, "compute_household_sweep", SimpleNamespace(spawn=Job)
    )
    monkeypatch.setattr(
        endpoint.modal, "FunctionCall", SimpleNamespace(from_id=jobs.get)
    )
    monkeypatch.setattr(endpoint, "results_cache", {})
    return TestClient(endpoint.web.local())


def start(client, payload):
    return client.post("/household/start", json=payload)


def finish(client, payload):
    """Start a calculation and return the answer to a request for its result."""
    started = start(client, payload)
    assert started.status_code == 200
    return client.get(f"/household/status/{started.json()['job_id']}")


def test_an_ordinary_household_is_unchanged(client, given_to_the_model):
    assert finish(client, PAYLOAD).json()["status"] == "ok"
    assert given_to_the_model == HOUSEHOLDS


@pytest.mark.parametrize(
    "changes",
    [
        {"age_head": "32"},
        {"age_spouse": "30"},
        {"dependent_ages": ["2", 5]},
        {"income": "30000"},
        {"year": "2026"},
        {"max_earnings": "100000"},
    ],
)
def test_number_text_reaches_the_model_as_a_number(
    client, given_to_the_model, changes
):
    answer = finish(client, PAYLOAD | changes)
    assert given_to_the_model == HOUSEHOLDS
    assert answer.json() == finish(client, PAYLOAD).json()


@pytest.mark.parametrize("text", OTHER_TEXT)
@pytest.mark.parametrize(
    ("field", "kind"),
    [
        ("age_head", "a whole number"),
        ("age_spouse", "a whole number"),
        ("dependent_ages", "a whole number"),
        ("income", "a number"),
        ("year", "a whole number"),
        ("max_earnings", "a number"),
    ],
)
def test_other_text_is_refused_before_the_model(
    client, given_to_the_model, field, kind, text
):
    value = [2, text] if field == "dependent_ages" else text
    response = start(client, PAYLOAD | {field: value})
    assert response.status_code == 400
    assert response.json() == {"detail": f"`{field}` must be {kind}."}
    assert given_to_the_model == []


@pytest.mark.parametrize("ages", ["1200", "", None, 5])
def test_dependent_ages_must_be_a_list(client, given_to_the_model, ages):
    response = start(client, PAYLOAD | {"dependent_ages": ages})
    assert response.status_code == 400
    assert response.json() == {"detail": "`dependent_ages` must be a list."}
    assert given_to_the_model == []


def test_the_calculator_gives_the_model_numbers(given_to_the_model):
    household.calculate_household_impact(**PAYLOAD | {"age_head": "32"})
    assert given_to_the_model == HOUSEHOLDS


@pytest.mark.parametrize("text", OTHER_TEXT)
def test_the_calculator_refuses_other_text(given_to_the_model, text):
    with pytest.raises(NumberInputError, match="people/you/age/2026` must be a number"):
        household.calculate_household_impact(**PAYLOAD | {"age_head": text})
    assert given_to_the_model == []


def test_a_household_the_calculator_refuses_is_explained(client, monkeypatch):
    def refuse(**_):
        raise NumberInputError("Value at `people/you/age/2026` must be a number.")

    monkeypatch.setattr(household, "calculate_household_impact", refuse)
    response = finish(client, PAYLOAD)
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Value at `people/you/age/2026` must be a number."
    }


def test_the_apps_own_errors_are_unchanged(client, monkeypatch):
    without_income = {k: v for k, v in PAYLOAD.items() if k != "income"}
    assert finish(client, without_income).json() == {
        "status": "error",
        "message": "'income'",
    }

    def fail(**_):
        raise ValueError("a detail of the calculation")

    monkeypatch.setattr(household, "calculate_household_impact", fail)
    assert finish(client, PAYLOAD).json() == {
        "status": "error",
        "message": "a detail of the calculation",
    }
