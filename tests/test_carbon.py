"""Tests du moteur carbone."""

from __future__ import annotations

import pytest

from carbonledger.calculations import carbon


def test_physical_emissions_kg():
    result = carbon.compute_physical_emissions(1000, "kWh", 0.68, "kgCO2e/kWh")
    assert result.emissions_kg == pytest.approx(680.0)
    assert result.emissions_t == pytest.approx(0.68)
    assert result.method == "physique"


def test_physical_conversion_mwh_to_kwh():
    result = carbon.compute_physical_emissions(1, "MWh", 0.68, "kgCO2e/kWh")
    assert result.emissions_kg == pytest.approx(680.0)
    assert result.quantity_reference == pytest.approx(1000.0)


def test_physical_conversion_tonnes_to_kg():
    result = carbon.compute_physical_emissions(2, "t", 1.9, "kgCO2e/kg")
    assert result.emissions_kg == pytest.approx(3800.0)


def test_physical_unit_mismatch_rejected():
    with pytest.raises(carbon.CarbonCalculationError):
        carbon.compute_physical_emissions(10, "L", 0.68, "kgCO2e/kWh")


def test_factor_in_tonnes_is_converted():
    result = carbon.compute_physical_emissions(1000, "kWh", 0.00068, "tCO2e/kWh")
    assert result.emissions_kg == pytest.approx(680.0)


def test_monetary_emissions_same_currency():
    result = carbon.compute_monetary_emissions(10_000, "MAD", 0.03, "kgCO2e/MAD")
    assert result.emissions_kg == pytest.approx(300.0)
    assert result.method == "monétaire"


def test_monetary_emissions_with_fx_rate():
    result = carbon.compute_monetary_emissions(1000, "EUR", 0.03, "kgCO2e/MAD", fx_rate=10)
    assert result.emissions_kg == pytest.approx(300.0)


def test_monetary_requires_fx_between_currencies():
    with pytest.raises(carbon.CarbonCalculationError):
        carbon.compute_monetary_emissions(1000, "EUR", 0.03, "kgCO2e/MAD")


def test_uncertainty_bounds():
    result = carbon.compute_physical_emissions(100, "kWh", 1.0, "kgCO2e/kWh", uncertainty_pct=20)
    assert result.low_kg == pytest.approx(80.0)
    assert result.high_kg == pytest.approx(120.0)


def test_uncertainty_summary():
    rows = [
        {"emissions_kg": 100.0, "factor_uncertainty_pct": 10.0},
        {"emissions_kg": 50.0, "factor_uncertainty_pct": None},
        {"emissions_kg": None, "factor_uncertainty_pct": 5.0},
    ]
    summary = carbon.uncertainty_summary(rows)
    assert summary["total_kg"] == pytest.approx(150.0)
    assert summary["low_kg"] == pytest.approx(90.0)
    assert summary["high_kg"] == pytest.approx(110.0)
    assert summary["covered_rows"] == 1
    assert summary["rows"] == 3


def test_aggregate_by_category():
    rows = [
        {"category": "A", "emissions_kg": 10.0},
        {"category": "A", "emissions_kg": 5.0},
        {"category": "B", "emissions_kg": 2.0},
    ]
    result = carbon.aggregate_by(rows, "category")
    assert result == {"A": 15.0, "B": 2.0}
