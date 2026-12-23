"""Household situation builder for the enacted NJ CTC increase calculator.

This module builds PolicyEngine household situations used by the
household calculator view. Current law (post policyengine-us PR #8971)
already contains the enacted 25% increase, so the calculator contrasts
the ``prior_law`` counterfactual (baseline) with plain current law
(reform); ``impact = reform - baseline``.
"""

from typing import Any, Dict, List, Optional
import numpy as np

from .number_inputs import read_number_inputs


GROUP_UNITS = ["families", "spm_units", "tax_units", "households"]


def _add_member_to_units(
    situation: Dict[str, Any], member_id: str
) -> None:
    """Add a member to all group units in the situation."""
    for unit in GROUP_UNITS:
        unit_dict = situation[unit]
        first_key = next(iter(unit_dict))
        unit_dict[first_key]["members"].append(member_id)


def build_household_situation(
    age_head: int,
    age_spouse: Optional[int],
    dependent_ages: List[int],
    income: float,
    year: int,
    max_earnings: float,
    state_code: str = "NJ",
    include_axes: bool = True,
) -> Dict[str, Any]:
    """
    Build a PolicyEngine household situation dictionary.

    Args:
        age_head: Age of the primary filer
        age_spouse: Age of spouse (None if single)
        dependent_ages: List of ages for each dependent
        income: Employment income
        year: Tax year
        max_earnings: Maximum earnings for axis calculation
        state_code: Two-letter state code (default: "NJ")
        include_axes: Whether to include axes for parametric calculation

    Returns:
        A household situation dictionary for the PolicyEngine API.
    """
    year_str = str(year)
    axis_max = max(max_earnings, income)

    situation: Dict[str, Any] = {
        "people": {
            "you": {
                "age": {year_str: age_head},
                "employment_income": {year_str: income if not include_axes else None},
            },
        },
        "families": {"your family": {"members": ["you"]}},
        "marital_units": {"your marital unit": {"members": ["you"]}},
        "spm_units": {"your household": {"members": ["you"]}},
        "tax_units": {
            "your tax unit": {
                "members": ["you"],
                "adjusted_gross_income": {year_str: None},
            },
        },
        "households": {
            "your household": {
                "members": ["you"],
                "state_code": {year_str: state_code},
                "household_net_income": {year_str: None},
            },
        },
    }

    if include_axes:
        # The NJ CTC only varies below the $80k ceiling, so a coarse grid
        # captures the full shape; 401 points keeps a two-sim sweep under
        # a minute on Modal.
        count = min(401, max(101, int(axis_max / 500)))
        situation["axes"] = [
            [
                {
                    "name": "employment_income",
                    "min": 0,
                    "max": axis_max,
                    "count": count,
                    "period": year_str,
                    "target": "person",
                },
            ],
        ]

    # Add spouse if married
    if age_spouse is not None:
        situation["people"]["your partner"] = {"age": {year_str: age_spouse}}
        _add_member_to_units(situation, "your partner")
        situation["marital_units"]["your marital unit"]["members"].append("your partner")

    # Add dependents
    for i, age in enumerate(dependent_ages):
        if i == 0:
            child_id = "your first dependent"
        elif i == 1:
            child_id = "your second dependent"
        else:
            child_id = f"dependent_{i + 1}"

        situation["people"][child_id] = {"age": {year_str: age}}
        _add_member_to_units(situation, child_id)
        situation["marital_units"][f"{child_id}'s marital unit"] = {
            "members": [child_id],
        }

    return situation


def calculate_household_impact(
    age_head: int,
    age_spouse: Optional[int],
    dependent_ages: List[int],
    income: float,
    year: int,
    max_earnings: float,
    state_code: str = "NJ",
    variant: str = "prior_law",
) -> Dict[str, Any]:
    """Calculate household impact of the enacted NJ CTC increase.

    Baseline applies the prior-law counterfactual (pre-increase bracket
    amounts restored for 2026-2028); reform is plain current law, which
    includes the enacted increase. Returns ``impact = reform - baseline``
    (positive = the household gains from the enacted increase).

    Args:
        age_head: Age of the primary filer
        age_spouse: Age of spouse (None if single)
        dependent_ages: List of ages for each dependent
        income: Employment income
        year: Tax year
        max_earnings: Maximum earnings for chart x-axis
        state_code: Two-letter state code (default: "NJ")
        variant: Counterfactual applied to the baseline sim (currently
            only ``"prior_law"``).

    Returns:
        Impact analysis results including income_range, net_income_change,
        nj_income_tax_change, and income_tax_change (federal), plus
        point values for both scenarios at ``income``.
    """
    # Import here so the module can be imported without policyengine_us
    try:
        from policyengine_us import Simulation
    except ImportError:
        raise ImportError(
            "policyengine_us is required for calculate_household_impact. "
            "Install it with: pip install policyengine-us"
        )

    from .reforms import create_nj_reform

    situation = build_household_situation(
        age_head=age_head,
        age_spouse=age_spouse,
        dependent_ages=dependent_ages,
        income=income,
        year=year,
        max_earnings=max_earnings,
        state_code=state_code,
        include_axes=True,
    )
    situation = read_number_inputs(
        situation, Simulation.default_tax_benefit_system_instance
    )

    # Baseline = prior law counterfactual. Reform = current law (enacted).
    baseline_sim = Simulation(
        situation=situation, reform=create_nj_reform(variant)
    )
    baseline_net_income = baseline_sim.calculate("household_net_income", year)
    baseline_nj_income_tax = baseline_sim.calculate("nj_income_tax", year)
    baseline_income_tax = baseline_sim.calculate("income_tax", year)
    # map_to="household" — the raw person-level array interleaves every
    # member (dependents contribute $0), which breaks interpolation over
    # the axis; summing to household level recovers the swept income.
    income_range = baseline_sim.calculate(
        "employment_income", year, map_to="household"
    )

    reform_sim = Simulation(situation=situation)
    reform_net_income = reform_sim.calculate("household_net_income", year)
    reform_nj_income_tax = reform_sim.calculate("nj_income_tax", year)
    reform_income_tax = reform_sim.calculate("income_tax", year)

    net_income_change = reform_net_income - baseline_net_income
    nj_income_tax_change = reform_nj_income_tax - baseline_nj_income_tax
    income_tax_change = reform_income_tax - baseline_income_tax

    def interpolate(xs: np.ndarray, ys: np.ndarray, x: float) -> float:
        if x <= xs[0]:
            return float(ys[0])
        if x >= xs[-1]:
            return float(ys[-1])
        return float(np.interp(x, xs, ys))

    baseline_at_income = interpolate(income_range, baseline_net_income, income)
    reform_at_income = interpolate(income_range, reform_net_income, income)

    return {
        "income_range": income_range.tolist(),
        "net_income_change": net_income_change.tolist(),
        "nj_income_tax_change": nj_income_tax_change.tolist(),
        "income_tax_change": income_tax_change.tolist(),
        "benefit_at_income": {
            "baseline": baseline_at_income,
            "reform": reform_at_income,
            "difference": reform_at_income - baseline_at_income,
            "federal_tax_change": interpolate(
                income_range, reform_income_tax, income
            ) - interpolate(income_range, baseline_income_tax, income),
            "state_tax_change": interpolate(
                income_range, reform_nj_income_tax, income
            ) - interpolate(income_range, baseline_nj_income_tax, income),
        },
        "point": {
            "baseline": {
                "household_net_income": baseline_at_income,
                "nj_income_tax": interpolate(
                    income_range, baseline_nj_income_tax, income
                ),
                "income_tax": interpolate(
                    income_range, baseline_income_tax, income
                ),
            },
            "reform": {
                "household_net_income": reform_at_income,
                "nj_income_tax": interpolate(
                    income_range, reform_nj_income_tax, income
                ),
                "income_tax": interpolate(
                    income_range, reform_income_tax, income
                ),
            },
        },
        "x_axis_max": max_earnings,
    }
