"""Tests des règles métier du registre (création, traçabilité, recalcul)."""

from __future__ import annotations

from datetime import date

import pytest

from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ledger_service


def _factor(session, company_id, *, value=0.5, unit="kgCO2e/kWh", category="Électricité"):
    return repo.create_factor(
        session,
        {
            "company_id": company_id,
            "category": category,
            "name": f"Facteur test {unit}",
            "value": value,
            "unit": unit,
            "source": "Source de test",
            "reference_year": 2025,
            "quality": "Moyenne",
            "uncertainty_pct": 10,
            "is_custom": True,
        },
    )


def _payload(**overrides):
    values = {
        "designation": "Consommation test",
        "category": "Électricité",
        "amount": 1_000.0,
        "currency": "MAD",
        "fx_rate": 1.0,
        "quantity": 2_000.0,
        "unit": "kWh",
        "period": date(2025, 1, 15),
        "supplier": "Fournisseur",
        "method": "physique",
        "notes": None,
    }
    values.update(overrides)
    return values


def test_create_physical_operation():
    with session_scope() as session:
        company = repo.create_company(session, "Registre SARL", currency="MAD")
        factor = _factor(session, company.id)
        operation = ledger_service.create_operation(session, company, factor, _payload(), None)
        assert operation.emissions_kg == pytest.approx(1_000.0)
        assert operation.factor_name == factor.name
        assert operation.factor_source == "Source de test"
        assert operation.amount_company == pytest.approx(1_000.0)


def test_create_monetary_operation():
    with session_scope() as session:
        company = repo.create_company(session, "Registre monétaire", currency="MAD")
        factor = _factor(
            session,
            company.id,
            value=0.03,
            unit="kgCO2e/MAD",
            category="Équipements",
        )
        operation = ledger_service.create_operation(
            session,
            company,
            factor,
            _payload(category="Équipements", method="monétaire", quantity=None, unit=None),
            None,
        )
        assert operation.emissions_kg == pytest.approx(30.0)
        assert operation.quantity is None


def test_foreign_currency_is_converted_before_carbon():
    with session_scope() as session:
        company = repo.create_company(session, "Registre devise", currency="MAD")
        factor = _factor(session, company.id)
        operation = ledger_service.create_operation(
            session,
            company,
            factor,
            _payload(currency="EUR", fx_rate=10.0),
            None,
        )
        assert operation.amount_company == pytest.approx(10_000.0)
        assert operation.emissions_kg == pytest.approx(1_000.0)


def test_monetary_factor_in_other_currency_is_rejected():
    with session_scope() as session:
        company = repo.create_company(session, "Registre devise 2", currency="MAD")
        factor = _factor(
            session,
            company.id,
            value=0.03,
            unit="kgCO2e/EUR",
            category="Équipements",
        )
        with pytest.raises(ledger_service.LedgerError):
            ledger_service.create_operation(
                session,
                company,
                factor,
                _payload(category="Équipements", method="monétaire", quantity=None, unit=None),
                None,
            )


def test_negative_amount_is_rejected():
    with session_scope() as session:
        company = repo.create_company(session, "Registre négatif", currency="MAD")
        factor = _factor(session, company.id)
        with pytest.raises(ledger_service.LedgerError):
            ledger_service.create_operation(session, company, factor, _payload(amount=-10), None)


def test_physical_method_requires_quantity_and_unit():
    with session_scope() as session:
        company = repo.create_company(session, "Registre physique", currency="MAD")
        factor = _factor(session, company.id)
        with pytest.raises(ledger_service.LedgerError):
            ledger_service.create_operation(session, company, factor, _payload(quantity=None), None)
        with pytest.raises(ledger_service.LedgerError):
            ledger_service.create_operation(session, company, factor, _payload(unit=None), None)


def test_factor_snapshot_is_preserved_until_explicit_recalculation():
    with session_scope() as session:
        company = repo.create_company(session, "Registre historique", currency="MAD")
        factor = _factor(session, company.id, value=0.5)
        operation = ledger_service.create_operation(session, company, factor, _payload(), None)
        assert operation.emissions_kg == pytest.approx(1_000.0)

        repo.update_factor(session, factor.id, {"value": 1.0}, user_id=None)
        session.refresh(operation)
        assert operation.factor_value == pytest.approx(0.5)
        assert operation.emissions_kg == pytest.approx(1_000.0)

        updated, errors = ledger_service.recalculate_operations(session, company)
        session.flush()
        session.refresh(operation)
        assert updated == 1
        assert errors == []
        assert operation.factor_value == pytest.approx(1.0)
        assert operation.emissions_kg == pytest.approx(2_000.0)
