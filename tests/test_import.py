"""Tests de l'import Excel/CSV."""

from __future__ import annotations

import pandas as pd
import pytest

from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.database.models import Company, EmissionFactor
from carbonledger.services import import_service


def test_parse_number_french_formats():
    assert import_service.parse_number("1 234,56") == pytest.approx(1234.56)
    assert import_service.parse_number("1\u202f234,56") == pytest.approx(1234.56)
    assert import_service.parse_number("1234.56") == pytest.approx(1234.56)
    assert import_service.parse_number("(12,5)") == pytest.approx(-12.5)
    assert import_service.parse_number("") is None
    assert import_service.parse_number("abc") is None


def test_parse_date_formats():
    assert import_service.parse_date("2025-03-15").isoformat() == "2025-03-15"
    assert import_service.parse_date("15/03/2025").isoformat() == "2025-03-15"
    assert import_service.parse_date("15-03-2025").isoformat() == "2025-03-15"
    assert import_service.parse_date("") is None


def test_normalize_category_and_unit():
    assert import_service.normalize_category("electricite") == "Électricité"
    assert import_service.normalize_category("Électricité") == "Électricité"
    assert import_service.normalize_category("inconnue") is None
    assert import_service.normalize_unit("kwh") == "kWh"
    assert import_service.normalize_unit("m³") == "m3"
    assert import_service.normalize_unit("kg") == "kg"
    assert import_service.normalize_unit("inconnue") is None


def test_guess_mapping():
    mapping = import_service.guess_mapping(
        ["Date", "Libellé", "Catégorie", "Montant", "Quantité", "Unité"]
    )
    assert mapping["periode"] == "Date"
    assert mapping["designation"] == "Libellé"
    assert mapping["categorie"] == "Catégorie"
    assert mapping["montant"] == "Montant"


def test_validate_and_import_dataframe():
    with session_scope() as session:
        company = repo.create_company(session, "Test Import", currency="MAD")
        factor = repo.create_factor(
            session,
            {
                "company_id": None,
                "category": "Électricité",
                "name": "Facteur test électricité",
                "value": 0.5,
                "unit": "kgCO2e/kWh",
                "source": "Source de test",
                "reference_year": 2025,
                "quality": "Moyenne",
                "uncertainty_pct": 10,
                "is_custom": False,
            },
        )
        factors = [factor]
        frame = pd.DataFrame(
            [
                {
                    "designation": "Consommation test",
                    "categorie": "Électricité",
                    "montant": 1_000,
                    "devise": "MAD",
                    "quantite": 2_000,
                    "unite": "kWh",
                    "periode": "15/01/2025",
                    "fournisseur": "Fournisseur test",
                    "facteur": "",
                    "methode": "physique",
                    "notes": "",
                }
            ]
        )
        validation = import_service.validate_dataframe(frame, company, factors, [])
        assert validation.summary["rows"] == 1
        assert validation.summary["valid"] == 1
        assert validation.summary["errors"] == 0
        assert validation.summary["emissions_kg"] == pytest.approx(1_000.0)

        imported, errors = import_service.import_rows(
            session, company, validation, user_id=None, include_warnings=True
        )
        assert imported == 1
        assert errors == []
        operations = repo.list_operations(session, company.id)
        assert len(operations) == 1
        assert operations[0].emissions_kg == pytest.approx(1_000.0)
        assert operations[0].factor_name == "Facteur test électricité"


def test_validation_rejects_bad_category_and_missing_quantity():
    with session_scope() as session:
        company = repo.create_company(session, "Test Erreurs", currency="MAD")
        factor = repo.create_factor(
            session,
            {
                "company_id": None,
                "category": "Électricité",
                "name": "Facteur test",
                "value": 0.5,
                "unit": "kgCO2e/kWh",
                "source": "Source de test",
                "reference_year": 2025,
                "quality": "Moyenne",
                "is_custom": False,
            },
        )
        frame = pd.DataFrame(
            [
                {
                    "designation": "Ligne invalide",
                    "categorie": "Catégorie inconnue",
                    "montant": 100,
                    "quantite": None,
                    "unite": "kWh",
                    "periode": "2025-01-15",
                    "methode": "physique",
                }
            ]
        )
        validation = import_service.validate_dataframe(frame, company, [factor], [])
        assert validation.summary["errors"] == 1
        assert validation.frame.iloc[0]["_statut"] == "Erreur"


def test_duplicate_detection():
    with session_scope() as session:
        company = repo.create_company(session, "Test Doublons", currency="MAD")
        existing = [
            {
                "designation": "Ligne existante",
                "period": import_service.parse_date("2025-01-15"),
                "amount_company": 500.0,
            }
        ]
        frame = pd.DataFrame(
            [
                {
                    "designation": "Ligne existante",
                    "categorie": "Autres dépenses",
                    "montant": 500,
                    "quantite": None,
                    "unite": None,
                    "periode": "15/01/2025",
                    "methode": "monétaire",
                }
            ]
        )
        validation = import_service.validate_dataframe(frame, company, [], existing)
        assert validation.summary["duplicates"] == 1
        assert validation.frame.iloc[0]["_statut"] == "Doublon"


def test_template_excel_is_valid_zip():
    data = import_service.template_excel()
    assert data[:2] == b"PK"
    assert len(data) > 1_000
