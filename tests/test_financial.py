"""Tests du moteur financier."""

from __future__ import annotations

import pytest

from carbonledger.calculations import financial


def _inputs(**overrides):
    values = {
        "name": "Option A",
        "purchase_price": 100_000,
        "lifetime_years": 10,
        "annual_energy_kwh": 0,
        "energy_price": 0,
        "annual_maintenance": 5_000,
        "annual_operating_other": 0,
        "other_costs": 0,
        "residual_value": 0,
        "emissions_use_kg_per_year": 0,
        "emissions_manufacturing_kg": 0,
    }
    values.update(overrides)
    return financial.InvestmentInputs(**values)


def test_tco_simple():
    result = financial.compute_option(_inputs(), years=5)
    assert result.acquisition_cost == pytest.approx(100_000)
    assert result.opex_per_year == pytest.approx(5_000)
    assert result.opex_total == pytest.approx(25_000)
    assert result.tco_undiscounted == pytest.approx(125_000)
    assert result.annualized_undiscounted == pytest.approx(25_000)


def test_tco_energy_and_other_costs():
    result = financial.compute_option(
        _inputs(annual_energy_kwh=10_000, energy_price=1.2, other_costs=2_000), years=4
    )
    assert result.energy_cost_per_year == pytest.approx(12_000)
    assert result.opex_per_year == pytest.approx(17_000)
    assert result.acquisition_cost == pytest.approx(102_000)
    assert result.tco_undiscounted == pytest.approx(102_000 + 17_000 * 4)


def test_residual_value_is_deducted():
    result = financial.compute_option(_inputs(residual_value=20_000), years=5)
    assert result.tco_undiscounted == pytest.approx(105_000)


def test_discounted_tco_equals_undiscounted_at_zero_rate():
    result = financial.compute_option(_inputs(), years=5, discount_rate_pct=0)
    assert result.tco_discounted == pytest.approx(result.tco_undiscounted)


def test_discounted_tco_lower_with_positive_rate():
    result = financial.compute_option(_inputs(), years=5, discount_rate_pct=10)
    assert result.tco_discounted < result.tco_undiscounted
    assert result.tco_discounted > 0


def test_replacements_over_horizon():
    result = financial.compute_option(
        _inputs(purchase_price=10_000, annual_maintenance=0, lifetime_years=5), years=12
    )
    assert result.replacements == 2
    assert result.replacement_cost == pytest.approx(20_000)
    assert result.tco_undiscounted == pytest.approx(10_000 + 20_000)


def test_emissions_use_and_manufacturing():
    result = financial.compute_option(
        _inputs(
            purchase_price=10_000,
            annual_maintenance=0,
            lifetime_years=5,
            emissions_use_kg_per_year=2_000,
            emissions_manufacturing_kg=15_000,
        ),
        years=12,
    )
    assert result.emissions_use_total_kg == pytest.approx(24_000)
    assert result.emissions_manufacturing_kg == pytest.approx(45_000)
    assert result.emissions_total_kg == pytest.approx(69_000)


def test_npv_known_value():
    assert financial.npv(0.10, [-100, 110]) == pytest.approx(0.0, abs=1e-9)


def test_irr_known_value():
    assert financial.irr([-100, 110]) == pytest.approx(0.10, abs=1e-6)


def test_irr_none_when_all_positive():
    assert financial.irr([100, 50]) is None


def test_simple_payback():
    assert financial.simple_payback(10_000, 2_500) == pytest.approx(4.0)
    assert financial.simple_payback(10_000, 0) is None
    assert financial.simple_payback(-10_000, 2_500) is None


def test_roi():
    assert financial.roi(10_000, 2_500) == pytest.approx(25.0)
    assert financial.roi(0, 2_500) is None


def test_abatement_cost():
    assert financial.abatement_cost(1_000, 500) == pytest.approx(2_000)
    assert financial.abatement_cost(1_000, 0) is None


def test_variance_directions():
    cost = financial.variance(100, 120, "cost")
    assert cost["status"] == "Défavorable"
    assert cost["absolute"] == pytest.approx(20)
    assert cost["relative_pct"] == pytest.approx(20)

    saving = financial.variance(100, 120, "saving")
    assert saving["status"] == "Favorable"

    emission = financial.variance(100, 90, "emission")
    assert emission["status"] == "Favorable"


def test_variance_zero_forecast():
    result = financial.variance(0, 10, "cost")
    assert result["relative_pct"] is None
    assert result["status"] == "Défavorable"


def test_compare_options_marks_deltas():
    results = financial.compare_options(
        [_inputs(name="A", purchase_price=100_000), _inputs(name="B", purchase_price=80_000)],
        years=5,
    )
    assert len(results) == 2
    cheapest = min(results, key=lambda item: item.tco_undiscounted)
    assert cheapest.name == "B"
    assert cheapest.extra["delta_tco_vs_min"] == pytest.approx(0)
    assert max(result.extra["delta_tco_vs_min"] for result in results) == pytest.approx(20_000)
