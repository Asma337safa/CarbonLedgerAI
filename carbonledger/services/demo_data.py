"""Jeu de démonstration clairement identifié.

Il crée une entreprise distincte marquée `is_demo=True`, avec des facteurs
monétaires propres à la démonstration (devise MAD) et des données cohérentes
entre les modules. Aucune donnée de démonstration n'est injectée dans
l'espace de travail réel de l'utilisateur.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from carbonledger.calculations import scenarios
from carbonledger.config import (
    CATEGORY_ENERGY,
    CATEGORY_EQUIPMENT,
    CATEGORY_FUEL,
    CATEGORY_MAINTENANCE,
    CATEGORY_MATERIALS,
    CATEGORY_OTHER,
    CATEGORY_TRANSPORT,
    CATEGORY_TRAVEL,
    CATEGORY_WASTE,
)
from carbonledger.database import operations as repo
from carbonledger.database.models import Company, EmissionFactor, Membership
from carbonledger.services import ledger_service

DEMO_COMPANY_NAME = "Atelier Mécanique Atlas (démo)"
DEMO_EMAIL_MARKER = "[démo]"

ELECTRICITY_KWH = [58_000, 56_000, 54_000, 52_000, 51_000, 55_000, 62_000, 65_000, 60_000, 56_000, 59_000, 63_000]
FUEL_LITRES = [2_800, 2_700, 3_000, 2_900, 3_100, 3_200, 3_000, 2_900, 3_100, 3_050, 2_950, 2_850]
MATERIALS_KG = [18_000, 17_500, 19_000, 18_500, 18_000, 17_000, 16_500, 16_000, 18_500, 19_500, 19_000, 17_000]
TRANSPORT_TKM = [60_000, 58_000, 62_000, 61_000, 59_000, 57_000, 55_000, 56_000, 61_000, 63_000, 60_000, 58_000]
MAINTENANCE_MAD = [18_000, 18_000, 22_000, 19_000, 21_000, 24_000, 20_000, 19_000, 23_000, 26_000, 22_000, 20_000]
TRAVEL_KM = [1_800, 1_200, 2_400, 1_600, 2_000, 2_600, 900, 700, 2_100, 2_300, 1_700, 1_500]
WASTE_KG = [1_800, 1_700, 1_900, 1_850, 1_800, 1_750, 1_650, 1_600, 1_850, 1_950, 1_900, 1_700]
ENERGY_PRICE = 1.25
FUEL_PRICE = 12.5
MATERIAL_PRICE = 14.0
TRANSPORT_PRICE = 0.85
TRAVEL_PRICE = 2.2
WASTE_PRICE = 2.2

DEMO_FACTORS = [
    {
        "category": CATEGORY_EQUIPMENT,
        "name": "Ratio monétaire démo – biens d'équipement (MAD)",
        "value": 0.03,
        "unit": "kgCO2e/MAD",
        "source": "Jeu de démonstration – ratio monétaire indicatif",
        "reference_year": 2025,
        "geography": "Maroc",
        "scope": "Approche monétaire de démonstration",
        "quality": "Faible",
        "uncertainty_pct": 60,
        "verification": "Donnée de démonstration – ne pas utiliser hors démonstration",
        "is_custom": True,
    },
    {
        "category": CATEGORY_MAINTENANCE,
        "name": "Ratio monétaire démo – maintenance (MAD)",
        "value": 0.015,
        "unit": "kgCO2e/MAD",
        "source": "Jeu de démonstration – ratio monétaire indicatif",
        "reference_year": 2025,
        "geography": "Maroc",
        "scope": "Approche monétaire de démonstration",
        "quality": "Faible",
        "uncertainty_pct": 60,
        "verification": "Donnée de démonstration – ne pas utiliser hors démonstration",
        "is_custom": True,
    },
]


def _factor_by_name(session: Session, company_id: int, name: str) -> EmissionFactor:
    factor = session.scalar(
        select(EmissionFactor).where(
            EmissionFactor.name == name,
            or_(EmissionFactor.company_id.is_(None), EmissionFactor.company_id == company_id),
        )
    )
    if not factor:
        raise RuntimeError(f"Facteur de démonstration introuvable : {name}")
    return factor


def create_demo_company(session: Session, user_id: int) -> Company:
    existing = session.scalar(
        select(Company)
        .join(Membership, Membership.company_id == Company.id)
        .where(Membership.user_id == user_id, Company.is_demo.is_(True))
        .limit(1)
    )
    if existing:
        return existing

    company = Company(
        name=DEMO_COMPANY_NAME,
        sector="Industrie manufacturière",
        country="Maroc",
        currency="MAD",
        size="PME (10 à 249 salariés)",
        main_activity=(
            "Usinage de pièces mécaniques et assemblage de sous-ensembles pour l'industrie "
            "automobile et ferroviaire."
        ),
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        financial_goal=(
            "Réduire le coût total de possession de la ligne d'usinage de 8 % sur cinq ans "
            "et sécuriser 150 000 MAD d'économies annuelles."
        ),
        environmental_goal=(
            "Réduire les émissions de 12 % d'ici 2027 par rapport à 2025, en priorité sur "
            "l'électricité et les matières premières."
        ),
        is_demo=True,
    )
    session.add(company)
    session.flush()
    session.add(Membership(user_id=user_id, company_id=company.id, role="Administrateur"))
    session.flush()

    for payload in DEMO_FACTORS:
        repo.create_factor(session, {"company_id": company.id, **payload}, user_id)

    factor_electricity = _factor_by_name(session, company.id, "Électricité – réseau Maroc")
    factor_fuel = _factor_by_name(session, company.id, "Gazole / diesel – combustion")
    factor_steel = _factor_by_name(session, company.id, "Acier – production primaire (moyenne mondiale)")
    factor_freight = _factor_by_name(session, company.id, "Fret routier – camion articulé 40 t")
    factor_car = _factor_by_name(session, company.id, "Voiture thermique – déplacement professionnel")
    factor_waste = _factor_by_name(session, company.id, "Déchets – enfouissement (ordures ménagères résiduelles)")
    factor_equipment = _factor_by_name(session, company.id, "Ratio monétaire démo – biens d'équipement (MAD)")
    factor_maintenance = _factor_by_name(session, company.id, "Ratio monétaire démo – maintenance (MAD)")

    suppliers = {
        "energy": "Taqa Énergie",
        "fuel": "Station Atlas Carburants",
        "materials": "Sidérurgie du Nord",
        "transport": "TransLog Maroc",
        "maintenance": "Maintenance Industrielle 2000",
        "travel": "Déplacements collaborateurs",
        "waste": "ÉcoValorisation Casablanca",
        "equipment": "Atlas Machines",
    }

    for index in range(12):
        month = date(2025, index + 1, 15)

        _add(
            session, company, factor_electricity, user_id,
            designation="Consommation électrique du site",
            category=CATEGORY_ENERGY,
            amount=round(ELECTRICITY_KWH[index] * ENERGY_PRICE, 2),
            quantity=ELECTRICITY_KWH[index],
            unit="kWh",
            period=month,
            supplier=suppliers["energy"],
            notes="Relevé mensuel du compteur principal.",
        )
        _add(
            session, company, factor_fuel, user_id,
            designation="Gazole engins de manutention",
            category=CATEGORY_FUEL,
            amount=round(FUEL_LITRES[index] * FUEL_PRICE, 2),
            quantity=FUEL_LITRES[index],
            unit="L",
            period=month,
            supplier=suppliers["fuel"],
        )
        _add(
            session, company, factor_steel, user_id,
            designation="Acier structural S235",
            category=CATEGORY_MATERIALS,
            amount=round(MATERIALS_KG[index] * MATERIAL_PRICE, 2),
            quantity=MATERIALS_KG[index],
            unit="kg",
            period=month,
            supplier=suppliers["materials"],
        )
        _add(
            session, company, factor_freight, user_id,
            designation="Transport de pièces finies",
            category=CATEGORY_TRANSPORT,
            amount=round(TRANSPORT_TKM[index] * TRANSPORT_PRICE, 2),
            quantity=TRANSPORT_TKM[index],
            unit="t.km",
            period=month,
            supplier=suppliers["transport"],
        )
        _add(
            session, company, factor_maintenance, user_id,
            designation="Maintenance préventive des machines",
            category=CATEGORY_MAINTENANCE,
            amount=MAINTENANCE_MAD[index],
            method="monétaire",
            period=month,
            supplier=suppliers["maintenance"],
            notes="Prestations et pièces de maintenance.",
        )
        _add(
            session, company, factor_car, user_id,
            designation="Déplacements professionnels en voiture",
            category=CATEGORY_TRAVEL,
            amount=round(TRAVEL_KM[index] * TRAVEL_PRICE, 2),
            quantity=TRAVEL_KM[index],
            unit="km",
            period=month,
            supplier=suppliers["travel"],
        )
        _add(
            session, company, factor_waste, user_id,
            designation="Déchets industriels non valorisés",
            category=CATEGORY_WASTE,
            amount=round(WASTE_KG[index] * WASTE_PRICE, 2),
            quantity=WASTE_KG[index],
            unit="kg",
            period=month,
            supplier=suppliers["waste"],
        )

    _add(
        session, company, factor_equipment, user_id,
        designation="Acquisition d'une rectifieuse CNC",
        category=CATEGORY_EQUIPMENT,
        amount=240_000,
        method="monétaire",
        period=date(2025, 3, 20),
        supplier=suppliers["equipment"],
        notes="Investissement de démonstration saisi en approche monétaire.",
    )

    project = repo.create_project(
        session, company.id, "Renouvellement de la ligne d'usinage", analysis_years=5, discount_rate=8.0,
        description=(
            "Trois options de presse hydraulique étudiées sur un horizon commun de cinq ans. "
            "L'objectif est de comparer coût total de possession et émissions, sans désigner "
            "automatiquement une option gagnante."
        ),
    )
    repo.add_option(
        session, project.id,
        {
            "name": "Presse hydraulique — Atlas Press",
            "supplier": "Atlas Press",
            "purchase_price": 850_000,
            "lifetime_years": 10,
            "annual_energy_kwh": 120_000,
            "energy_price": ENERGY_PRICE,
            "annual_maintenance": 45_000,
            "annual_operating_other": 8_000,
            "other_costs": 25_000,
            "residual_value": 80_000,
            "emissions_use_kg_per_year": 81_600,
            "emissions_manufacturing_kg": 45_000,
            "notes": "Équipement robuste, consommation élevée, durée de vie longue.",
        },
    )
    repo.add_option(
        session, project.id,
        {
            "name": "Presse servo — GreenMach",
            "supplier": "GreenMach",
            "purchase_price": 1_250_000,
            "lifetime_years": 12,
            "annual_energy_kwh": 78_000,
            "energy_price": ENERGY_PRICE,
            "annual_maintenance": 26_000,
            "annual_operating_other": 6_000,
            "other_costs": 30_000,
            "residual_value": 180_000,
            "emissions_use_kg_per_year": 53_040,
            "emissions_manufacturing_kg": 62_000,
            "notes": "Surcoût d'acquisition compensé par une consommation et une maintenance plus faibles.",
        },
    )
    repo.add_option(
        session, project.id,
        {
            "name": "Presse reconditionnée — Revalo",
            "supplier": "Revalo",
            "purchase_price": 520_000,
            "lifetime_years": 6,
            "annual_energy_kwh": 145_000,
            "energy_price": ENERGY_PRICE,
            "annual_maintenance": 62_000,
            "annual_operating_other": 10_000,
            "other_costs": 15_000,
            "residual_value": 20_000,
            "emissions_use_kg_per_year": 98_600,
            "emissions_manufacturing_kg": 12_000,
            "notes": "Coût d'entrée faible, émissions d'usage et maintenance plus élevées, durée de vie plus courte.",
        },
    )

    actions = [
        ("Remplacer l'éclairage du atelier par des LED basse consommation", CATEGORY_ENERGY, 45_000, 38_000, 12_000, "Haute", "En cours", "Responsable maintenance", date(2026, 3, 31)),
        ("Optimiser la pression du réseau d'air comprimé", CATEGORY_ENERGY, 25_000, 30_000, 18_000, "Haute", "À faire", "Responsable production", date(2026, 4, 30)),
        ("Contractualiser une part d'électricité renouvelable", CATEGORY_ENERGY, 0, 15_000, 120_000, "Moyenne", "À faire", "Direction", date(2026, 9, 30)),
        ("Réduire les chutes d'acier et structurer le recyclage", CATEGORY_MATERIALS, 12_000, 22_000, 25_000, "Haute", "Réalisée", "Responsable achats", date(2025, 11, 30)),
        ("Remplacer deux véhicules par des hybrides", CATEGORY_TRAVEL, 320_000, 28_000, 9_000, "Basse", "À faire", "Responsable logistique", date(2027, 6, 30)),
    ]
    for description, category, cost, saving, reduction, priority, status, owner, due in actions:
        repo.create_action(
            session, company.id,
            {
                "description": description,
                "category": category,
                "est_cost": cost,
                "fin_savings": saving,
                "carbon_reduction_kg": reduction,
                "priority": priority,
                "due_date": due,
                "owner": owner,
                "status": status,
                "origin": "Jeu de démonstration",
            },
        )

    session.flush()
    operations = repo.list_operations(session, company.id)
    baseline = ledger_service.scenario_baseline(company, operations)
    assumptions = scenarios.ScenarioAssumptions.from_dict(scenarios.SCENARIO_PRESETS["Initial"])
    result = scenarios.run_scenario(baseline, assumptions)
    repo.save_scenario(
        session, company.id, "Scénario initial 2025", "Initial",
        assumptions.as_dict(), result.as_dict(), user_id,
    )

    monthly = ledger_service.monthly_series(ledger_service.operations_as_dicts(operations))
    for row in monthly:
        energy_cost = row["cost"] * 0.36
        repo.upsert_performance_record(
            session, company.id, row["month"], "Coût énergétique",
            unit="currency", forecast=round(energy_cost, 2),
            actual=round(energy_cost * (1.04 if row["month"].endswith(("03", "06", "09", "12")) else 0.98), 2),
        )
        repo.upsert_performance_record(
            session, company.id, row["month"], "Émissions",
            unit="tCO2e", forecast=round(row["emissions_kg"] / 1000 * 0.96, 2),
            actual=round(row["emissions_kg"] / 1000, 2),
        )
        repo.upsert_performance_record(
            session, company.id, row["month"], "Économies",
            unit="currency", forecast=5_000,
            actual=round(4_200 + (row["month"][-2:] in {"03", "07", "11"}) * 1_600, 2),
        )

    return company


def _add(
    session: Session,
    company: Company,
    factor: EmissionFactor,
    user_id: int,
    *,
    designation: str,
    category: str,
    amount: float,
    period: date,
    supplier: str,
    quantity: float | None = None,
    unit: str | None = None,
    method: str = "physique",
    notes: str | None = None,
) -> None:
    payload = ledger_service.build_operation_payload(
        company,
        factor,
        designation=designation,
        category=category,
        amount=amount,
        currency=company.currency,
        fx_rate=1.0,
        quantity=quantity,
        unit=unit,
        period=period,
        supplier=supplier,
        method=method,
        notes=notes,
    )
    repo.add_operation(session, company.id, payload, user_id)


def delete_demo_company(session: Session, company: Company) -> None:
    if not company.is_demo:
        raise ValueError("Seules les entreprises de démonstration peuvent être supprimées ici.")
    session.delete(company)
    session.flush()
