"""Tests d'intégration : base, démonstration, contexte, rapports."""

from __future__ import annotations

import re
from io import BytesIO

import pytest
from openpyxl import load_workbook

from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import demo_data, insights_service, report_service


def test_password_hash_and_verify():
    hashed = repo.hash_password("motdepasse123")
    assert hashed.startswith("pbkdf2_sha256$")
    assert repo.verify_password("motdepasse123", hashed)
    assert not repo.verify_password("mauvais", hashed)


def test_password_minimum_length():
    with pytest.raises(ValueError):
        repo.hash_password("court")


def test_reset_token_flow():
    with session_scope() as session:
        user = repo.create_user(session, "reset@example.com", "password123", "Reset User")
        token = repo.create_reset_token(session, user.email)
        assert token
        assert repo.consume_reset_token(session, user.email, token, "nouveaupass123")
        assert repo.authenticate(session, user.email, "nouveaupass123")
        assert not repo.consume_reset_token(session, user.email, token, "autrepass123")


def test_demo_company_creation_and_context():
    with session_scope() as session:
        user = repo.create_user(session, "demo@example.com", "password123", "Demo User")
        company = demo_data.create_demo_company(session, user.id)
        company_id = company.id
        assert company.is_demo is True

        operations = repo.list_operations(session, company_id)
        assert len(operations) == 85
        assert all(operation.emissions_kg is not None for operation in operations)

        context = insights_service.build_context(session, company)
        assert context["entreprise"]["jeu_de_demonstration"] is True
        assert context["perimetre"]["operations"] == 85
        assert context["synthese"]["emissions_t"] > 0
        assert context["investissements"]
        assert context["plan_action"]
        assert context["facteurs_utilises"]

        answer = insights_service.local_answer("Quels sont mes principaux postes d'émissions ?", context)
        assert "Faits calculés" in answer["answer"]
        assert answer["mode"] == "local"


def test_demo_company_is_reused_for_same_user():
    with session_scope() as session:
        user = repo.create_user(session, "demo2@example.com", "password123", "Demo User")
        first = demo_data.create_demo_company(session, user.id)
        second = demo_data.create_demo_company(session, user.id)
        assert first.id == second.id


def test_delete_demo_company_only_for_demo():
    with session_scope() as session:
        user = repo.create_user(session, "demo3@example.com", "password123", "Demo User")
        company = demo_data.create_demo_company(session, user.id)
        demo_data.delete_demo_company(session, company)
        assert repo.get_company(session, company.id) is None

        real = repo.create_company(session, "Réelle")
        with pytest.raises(ValueError):
            demo_data.delete_demo_company(session, real)


def test_pdf_and_excel_generation():
    with session_scope() as session:
        user = repo.create_user(session, "report@example.com", "password123", "Report User")
        company = demo_data.create_demo_company(session, user.id)
        bundle = report_service.build_bundle(session, company)
        pdf = report_service.render_pdf(bundle)
        excel = report_service.export_excel(bundle)

    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 10_000
    pages = len(re.findall(rb"/Type\s*/Page\b", pdf))
    assert pages >= 6

    workbook = load_workbook(BytesIO(excel), read_only=True)
    assert {
        "Entreprise",
        "Synthèse",
        "Opérations",
        "Facteurs utilisés",
        "Investissements",
        "Simulations",
        "Écarts",
        "Plan d'action",
    }.issubset(set(workbook.sheetnames))


def test_local_answer_without_operations():
    with session_scope() as session:
        user = repo.create_user(session, "empty@example.com", "password123", "Empty User")
        company = repo.create_company(session, "Entreprise vide", currency="MAD")
        repo.add_member(session, company.id, user.id, "Administrateur")
        context = insights_service.build_context(session, company)
        answer = insights_service.local_answer("Combien je dépense ?", context)
        assert "Aucune opération" in answer["answer"]
        assert answer["recommendations"]


def test_audit_log_recording():
    with session_scope() as session:
        user = repo.create_user(session, "audit@example.com", "password123", "Audit User")
        company = repo.create_company(session, "Audit SARL")
        repo.log_action(session, "action de test", company_id=company.id, user_id=user.id, detail="détail")
        logs = repo.list_audit_logs(session, company.id)
        assert logs
        assert logs[0].action == "action de test"


def test_pdf_includes_company_logo_when_present(tmp_path):
    import base64

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    logo_file = tmp_path / "logo.png"
    logo_file.write_bytes(png)

    with session_scope() as session:
        user = repo.create_user(session, "logo@example.com", "password123", "Logo User")
        company = demo_data.create_demo_company(session, user.id)
        repo.update_company(session, company.id, {"logo_path": str(logo_file)})
        company = repo.get_company(session, company.id)
        context = insights_service.build_context(session, company)
        assert context["entreprise"]["logo_path"] == str(logo_file)
        bundle = report_service.build_bundle(session, company)
        pdf = report_service.render_pdf(bundle)

    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 10_000
