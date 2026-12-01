"""Tests du moteur de scénarios."""

from __future__ import annotations

import pytest

from carbonledger.calculations import scenarios


def _baseline() -> scenarios.Baseline:
    return scenarios.Baseline(
        cost_energy=1_000.0,
        cost_fuel=500.0,
        cost_materials=2_000.0,
        cost_transport=300.0,
        cost_other=200.0,
        emissions_energy_kg=500.0,
        emissions_fuel_kg=250.0,
        emissions_transport_kg=100.0,
        emissions_other_kg=150.0,
        months=12,
    )


def test_baseline_totals():
    baseline = _baseline()
    assert baseline.cost_total == pytest.approx(4_000.0)
    assert baseline.emissions_total_kg == pytest.approx(1_000.0)


def test_annualization():
    baseline = scenarios.Baseline(cost_energy=500.0, emissions_energy_kg=100.0, months=6)
    annual = baseline.annualized()
    assert annual.cost_energy == pytest.approx(1_000.0)
    assert annual.emissions_energy_kg == pytest.approx(200.0)
    assert annual.months == 12


def test_zero_assumptions_no_change():
    baseline = _baseline()
    result = scenarios.run_scenario(baseline, scenarios.ScenarioAssumptions(duration_years=3))
    assert result.cost_with_carbon == pytest.approx(12_000.0)
    assert result.delta_cost == pytest.approx(0.0)
    assert result.delta_emissions_kg == pytest.approx(0.0)
    assert result.emissions_total_kg == pytest.approx(3_000.0)


def test_energy_price_increase_only():
    baseline = scenarios.Baseline(cost_energy=1_000.0, emissions_energy_kg=500.0, months=12)
    assumptions = scenarios.ScenarioAssumptions(energy_price_pct=10, duration_years=1)
    result = scenarios.run_scenario(baseline, assumptions)
    assert result.cost_total == pytest.approx(1_100.0)
    assert result.emissions_total_kg == pytest.approx(500.0)
    assert result.delta_cost == pytest.approx(100.0)
    assert result.delta_cost_pct == pytest.approx(10.0)


def test_volume_and_consumption_affect_emissions():
    baseline = scenarios.Baseline(cost_energy=1_000.0, emissions_energy_kg=500.0, months=12)
    assumptions = scenarios.ScenarioAssumptions(
        production_volume_pct=10, energy_consumption_pct=10, duration_years=1
    )
    result = scenarios.run_scenario(baseline, assumptions)
    assert result.emissions_total_kg == pytest.approx(500.0 * 1.1 * 1.1)
    assert result.cost_total == pytest.approx(1_000.0 * 1.1 * 1.1)


def test_carbon_price_adds_cost_without_changing_emissions():
    baseline = scenarios.Baseline(cost_energy=1_000.0, emissions_energy_kg=1_000.0, months=12)
    without = scenarios.run_scenario(
        baseline, scenarios.ScenarioAssumptions(duration_years=2)
    )
    with_carbon = scenarios.run_scenario(
        baseline, scenarios.ScenarioAssumptions(duration_years=2, carbon_price_per_t=100)
    )
    assert with_carbon.emissions_total_kg == pytest.approx(without.emissions_total_kg)
    assert with_carbon.carbon_cost == pytest.approx(200.0)
    assert with_carbon.cost_with_carbon - without.cost_with_carbon == pytest.approx(200.0)


def test_negative_duration_is_bounded():
    result = scenarios.run_scenario(_baseline(), scenarios.ScenarioAssumptions(duration_years=0))
    assert result.years == pytest.approx(1.0)


def test_assumptions_roundtrip():
    original = scenarios.ScenarioAssumptions(energy_price_pct=12.5, duration_years=4)
    restored = scenarios.ScenarioAssumptions.from_dict(original.as_dict())
    assert restored == original
