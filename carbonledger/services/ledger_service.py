"""Règles métier du registre financier et carbone.

Ce module fait le lien entre la base, les moteurs de calcul et l'interface.
Il ne dépend pas de Streamlit et peut être testé directement.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from carbonledger.calculations import carbon, financial, scenarios
from carbonledger.config import (
    CATEGORY_ENERGY,
    CATEGORY_FUEL,
    CATEGORY_MAINTENANCE,
    EXPENSE_CATEGORIES,
)
from carbonledger.database import operations as repo
from carbonledger.database.models import Company, EmissionFactor, Operation


class LedgerError(ValueError):
    """Erreur métier lisible par l'utilisateur."""


def _as_dict(operation: Operation) -> dict:
    return {
        "id": operation.id,
        "designation": operation.designation,
        "category": operation.category,
        "amount": operation.amount,
        "currency": operation.currency,
        "fx_rate": operation.fx_rate,
        "amount_company": operation.amount_company,
        "quantity": operation.quantity,
        "unit": operation.unit,
        "period": operation.period,
        "supplier": operation.supplier,
        "method": operation.method,
        "factor_id": operation.factor_id,
        "factor_name": operation.factor_name,
        "factor_value": operation.factor_value,
        "factor_unit": operation.factor_unit,
        "factor_source": operation.factor_source,
        "factor_uncertainty_pct": operation.factor_uncertainty_pct,
        "emissions_kg": operation.emissions_kg,
        "notes": operation.notes,
    }


def operations_as_dicts(operations: list[Operation]) -> list[dict]:
    return [_as_dict(operation) for operation in operations]


def analysis_months(company: Company, operations: list[Operation]) -> int:
    if company.period_start and company.period_end:
        delta = (company.period_end.year - company.period_start.year) * 12
        delta += company.period_end.month - company.period_start.month
        return max(1, delta + 1)
    if operations:
        periods = [operation.period for operation in operations if operation.period]
        if periods:
            start, end = min(periods), max(periods)
            delta = (end.year - start.year) * 12 + end.month - start.month
            return max(1, delta + 1)
    return 12


def resolve_factor(session: Session, company_id: int, factor_id: int | None) -> EmissionFactor | None:
    if not factor_id:
        return None
    factor = repo.get_factor(session, factor_id)
    if not factor:
        raise LedgerError("Facteur d'émission introuvable.")
    if factor.company_id not in (None, company_id):
        raise LedgerError("Ce facteur appartient à une autre entreprise.")
    return factor


def build_operation_payload(
    company: Company,
    factor: EmissionFactor | None,
    *,
    designation: str,
    category: str,
    amount: float,
    currency: str,
    fx_rate: float,
    quantity: float | None,
    unit: str | None,
    period: date,
    supplier: str | None,
    method: str,
    notes: str | None,
) -> dict:
    """Valide une saisie et calcule les émissions avec le moteur carbone."""
    designation = (designation or "").strip()
    if not designation:
        raise LedgerError("La désignation est obligatoire.")
    if category not in EXPENSE_CATEGORIES:
        raise LedgerError(f"Catégorie inconnue : « {category} ».")
    if amount is None or float(amount) < 0:
        raise LedgerError("Le montant doit être positif ou nul.")
    if not period:
        raise LedgerError("La période est obligatoire.")
    fx_rate = float(fx_rate or 1.0)
    if fx_rate <= 0:
        raise LedgerError("Le taux de conversion doit être strictement positif.")
    amount_company = float(amount) * fx_rate

    payload = {
        "designation": designation,
        "category": category,
        "amount": float(amount),
        "currency": currency,
        "fx_rate": fx_rate,
        "amount_company": amount_company,
        "quantity": None if quantity in (None, "") else float(quantity),
        "unit": unit,
        "period": period,
        "supplier": (supplier or "").strip() or None,
        "method": method,
        "factor_id": None,
        "factor_name": None,
        "factor_value": None,
        "factor_unit": None,
        "factor_source": None,
        "factor_uncertainty_pct": None,
        "emissions_kg": None,
        "notes": (notes or "").strip() or None,
    }

    if factor is None:
        return payload

    if method == "physique":
        if payload["quantity"] is None or payload["quantity"] <= 0:
            raise LedgerError("L'approche physique nécessite une quantité consommée strictement positive.")
        if not unit:
            raise LedgerError("L'approche physique nécessite une unité de mesure.")
    else:
        if amount_company <= 0:
            raise LedgerError("L'approche monétaire nécessite un montant strictement positif.")
        payload["quantity"] = None
        payload["unit"] = None

    factor_currency = factor.unit.split("/", 1)[1].strip() if "/" in factor.unit else None
    fx_to_factor = None
    if method == "monétaire" and factor_currency and factor_currency != company.currency:
        raise LedgerError(
            f"Ce facteur monétaire est exprimé en {factor_currency}, alors que l'entreprise comptabilise "
            f"en {company.currency}. Ajoutez un facteur monétaire dans la devise de l'entreprise "
            "ou utilisez un facteur physique."
        )

    try:
        result = carbon.compute_operation_emissions(
            {
                "method": method,
                "quantity": payload["quantity"],
                "unit": payload["unit"],
                "amount_company": amount_company,
            },
            {"value": factor.value, "unit": factor.unit, "uncertainty_pct": factor.uncertainty_pct},
            company.currency,
            fx_rate=fx_to_factor,
        )
    except carbon.CarbonCalculationError as exc:
        raise LedgerError(str(exc)) from exc

    payload.update(
        {
            "factor_id": factor.id,
            "factor_name": factor.name,
            "factor_value": factor.value,
            "factor_unit": factor.unit,
            "factor_source": factor.source,
            "factor_uncertainty_pct": factor.uncertainty_pct,
            "emissions_kg": result.emissions_kg,
        }
    )
    return payload


def create_operation(session: Session, company: Company, factor: EmissionFactor | None,
                     payload: dict, user_id: int | None) -> Operation:
    clean = build_operation_payload(
        company,
        factor,
        designation=payload.get("designation", ""),
        category=payload.get("category", ""),
        amount=payload.get("amount", 0.0),
        currency=payload.get("currency", company.currency),
        fx_rate=payload.get("fx_rate", 1.0),
        quantity=payload.get("quantity"),
        unit=payload.get("unit"),
        period=payload.get("period"),
        supplier=payload.get("supplier"),
        method=payload.get("method", "physique"),
        notes=payload.get("notes"),
    )
    return repo.add_operation(session, company.id, clean, user_id)


def recalculate_operations(session: Session, company: Company) -> tuple[int, list[str]]:
    """Recalcule les émissions avec les facteurs actuellement en base.

    Les opérations conservent sinon le facteur « photographié » au moment de la
    saisie, ce qui garantit la traçabilité des rapports déjà produits.
    """
    updated = 0
    errors: list[str] = []
    for operation in repo.list_operations(session, company.id):
        if not operation.factor_id:
            continue
        factor = repo.get_factor(session, operation.factor_id)
        if not factor:
            errors.append(f"Facteur supprimé pour « {operation.designation} » : non recalculée.")
            continue
        try:
            result = carbon.compute_operation_emissions(
                {
                    "method": operation.method,
                    "quantity": operation.quantity,
                    "unit": operation.unit,
                    "amount_company": operation.amount_company,
                },
                {"value": factor.value, "unit": factor.unit, "uncertainty_pct": factor.uncertainty_pct},
                company.currency,
            )
        except carbon.CarbonCalculationError as exc:
            errors.append(f"{operation.designation} : {exc}")
            continue
        operation.factor_value = factor.value
        operation.factor_unit = factor.unit
        operation.factor_source = factor.source
        operation.factor_name = factor.name
        operation.factor_uncertainty_pct = factor.uncertainty_pct
        operation.emissions_kg = result.emissions_kg
        updated += 1
    return updated, errors


# ---------------------------------------------------------------------------
# Agrégations
# ---------------------------------------------------------------------------

def monthly_series(operations: list[dict]) -> list[dict]:
    buckets: dict[str, dict] = {}
    for operation in operations:
        period = operation.get("period")
        if not period:
            continue
        key = period.strftime("%Y-%m")
        bucket = buckets.setdefault(key, {"month": key, "cost": 0.0, "emissions_kg": 0.0})
        bucket["cost"] += float(operation.get("amount_company") or 0.0)
        bucket["emissions_kg"] += float(operation.get("emissions_kg") or 0.0)
    return [buckets[key] for key in sorted(buckets)]


def category_breakdown(operations: list[dict]) -> list[dict]:
    buckets: dict[str, dict] = {}
    for operation in operations:
        category = operation.get("category") or "Non renseigné"
        bucket = buckets.setdefault(
            category, {"category": category, "cost": 0.0, "emissions_kg": 0.0, "count": 0}
        )
        bucket["cost"] += float(operation.get("amount_company") or 0.0)
        bucket["emissions_kg"] += float(operation.get("emissions_kg") or 0.0)
        bucket["count"] += 1
    return sorted(buckets.values(), key=lambda row: row["cost"], reverse=True)


def data_quality(operations: list[dict]) -> dict:
    total = len(operations)
    with_factor = sum(1 for op in operations if op.get("factor_id"))
    physical = sum(1 for op in operations if op.get("method") == "physique" and op.get("factor_id"))
    monetary = sum(1 for op in operations if op.get("method") == "monétaire" and op.get("factor_id"))
    missing = total - with_factor
    return {
        "rows": total,
        "with_factor": with_factor,
        "physical": physical,
        "monetary": monetary,
        "missing_factor": missing,
        "coverage_pct": (with_factor / total * 100.0) if total else 0.0,
        "physical_share_pct": (physical / with_factor * 100.0) if with_factor else 0.0,
    }


def investment_results(project) -> list[financial.OptionResult]:
    inputs = [
        financial.InvestmentInputs(
            name=option.name,
            purchase_price=option.purchase_price,
            lifetime_years=option.lifetime_years,
            annual_energy_kwh=option.annual_energy_kwh,
            energy_price=option.energy_price,
            annual_maintenance=option.annual_maintenance,
            annual_operating_other=option.annual_operating_other,
            other_costs=option.other_costs,
            residual_value=option.residual_value,
            emissions_use_kg_per_year=option.emissions_use_kg_per_year,
            emissions_manufacturing_kg=option.emissions_manufacturing_kg,
            supplier=option.supplier or "",
        )
        for option in project.options
    ]
    return financial.compare_options(inputs, project.analysis_years, project.discount_rate)


def investment_summary(projects: list) -> dict:
    """TCO le plus bas par projet, cumulé. Sert uniquement d'indicateur de synthèse."""
    total_min = 0.0
    options_count = 0
    detail = []
    for project in projects:
        results = investment_results(project)
        if not results:
            continue
        options_count += len(results)
        cheapest = min(results, key=lambda result: result.tco_undiscounted)
        total_min += cheapest.tco_undiscounted
        detail.append(
            {
                "project": project.name,
                "option": cheapest.name,
                "tco": cheapest.tco_undiscounted,
                "emissions_t": cheapest.emissions_total_kg / 1000.0,
            }
        )
    return {"tco_min_total": total_min, "options_count": options_count, "projects_count": len(projects), "detail": detail}


def performance_rows(records: list) -> list[dict]:
    rows = []
    for record in records:
        if record.actual is None:
            rows.append(
                {
                    "period": record.period,
                    "indicator": record.indicator,
                    "unit": record.unit,
                    "forecast": record.forecast,
                    "actual": None,
                    "absolute": None,
                    "relative_pct": None,
                    "status": "Non renseigné",
                    "favorable": None,
                }
            )
            continue
        kind = "saving" if record.indicator == "Économies" else "cost"
        if record.unit == "tCO2e":
            kind = "emission"
        analysis = financial.variance(record.forecast, record.actual, kind)
        rows.append(
            {
                "period": record.period,
                "indicator": record.indicator,
                "unit": record.unit,
                "forecast": record.forecast,
                "actual": record.actual,
                "absolute": analysis["absolute"],
                "relative_pct": analysis["relative_pct"],
                "status": analysis["status"],
                "favorable": analysis["favorable"],
            }
        )
    return rows


def objective_progress(records: list) -> dict:
    measured = [row for row in performance_rows(records) if row["actual"] is not None]
    if not measured:
        return {"measured": 0, "achieved": 0, "rate_pct": None, "gap": 0.0}
    achieved = sum(1 for row in measured if row["favorable"])
    return {
        "measured": len(measured),
        "achieved": achieved,
        "rate_pct": achieved / len(measured) * 100.0,
        "gap": sum(row["absolute"] for row in measured),
    }


def financial_kpis(company: Company, operations: list[Operation], projects: list,
                   actions: list, records: list) -> dict:
    rows = operations_as_dicts(operations)
    total_cost = sum(float(row["amount_company"] or 0.0) for row in rows)
    energy_cost = sum(
        float(row["amount_company"] or 0.0) for row in rows if row["category"] == CATEGORY_ENERGY
    )
    fuel_cost = sum(
        float(row["amount_company"] or 0.0) for row in rows if row["category"] == CATEGORY_FUEL
    )
    maintenance_cost = sum(
        float(row["amount_company"] or 0.0) for row in rows if row["category"] == CATEGORY_MAINTENANCE
    )
    total_emissions_kg = sum(float(row["emissions_kg"] or 0.0) for row in rows)
    potential_savings = sum(
        float(action.fin_savings or 0.0) for action in actions if action.status != "Réalisée"
    )
    realized_savings = sum(
        float(action.fin_savings or 0.0) for action in actions if action.status == "Réalisée"
    )
    potential_reduction_kg = sum(
        float(action.carbon_reduction_kg or 0.0) for action in actions if action.status != "Réalisée"
    )
    priority_actions = sum(
        1 for action in actions if action.priority == "Haute" and action.status != "Réalisée"
    )
    investments = investment_summary(projects)
    objectives = objective_progress(records)
    months = analysis_months(company, operations)

    return {
        "total_cost": total_cost,
        "energy_cost": energy_cost,
        "fuel_cost": fuel_cost,
        "maintenance_cost": maintenance_cost,
        "total_emissions_kg": total_emissions_kg,
        "total_emissions_t": total_emissions_kg / 1000.0,
        "potential_savings": potential_savings,
        "realized_savings": realized_savings,
        "potential_reduction_kg": potential_reduction_kg,
        "potential_reduction_t": potential_reduction_kg / 1000.0,
        "priority_actions": priority_actions,
        "actions_total": len(actions),
        "actions_done": sum(1 for action in actions if action.status == "Réalisée"),
        "projects_count": investments["projects_count"],
        "options_count": investments["options_count"],
        "tco_min_total": investments["tco_min_total"],
        "tco_detail": investments["detail"],
        "objectives": objectives,
        "operations_count": len(rows),
        "months": months,
        "annual_cost": total_cost / months * 12 if months else 0.0,
        "annual_emissions_kg": total_emissions_kg / months * 12 if months else 0.0,
        "cost_per_tco2e": (total_cost / (total_emissions_kg / 1000.0)) if total_emissions_kg else None,
    }


def scenario_baseline(company: Company, operations: list[Operation]) -> scenarios.Baseline:
    rows = operations_as_dicts(operations)
    baseline = scenarios.build_baseline(rows, analysis_months(company, operations))
    return baseline.annualized()
