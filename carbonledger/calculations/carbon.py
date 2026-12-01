"""Moteur carbone déterministe.

Deux approches sont strictement distinguées :

- **Approche physique** : quantité consommée × facteur d'émission massique
  (kgCO2e/kWh, kgCO2e/L, kgCO2e/t.km, etc.). C'est l'approche de référence.
- **Approche monétaire** : dépense × ratio monétaire (kgCO2e/€). Elle est
  utilisée lorsque les données physiques manquent et doit être présentée
  comme moins précise.

L'IA n'intervient jamais dans ces calculs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from carbonledger.config import UNIT_FAMILIES, UNIT_TO_REFERENCE

NUMERATOR_TO_KG = {"g": 0.001, "kg": 1.0, "t": 1000.0}
NUMERATOR_LABELS = {"g": "gCO2e", "kg": "kgCO2e", "t": "tCO2e"}


class CarbonCalculationError(ValueError):
    """Erreur de calcul explicite, destinée à être affichée à l'utilisateur."""


@dataclass
class EmissionResult:
    emissions_kg: float
    emissions_t: float
    factor_value: float
    factor_unit: str
    factor_kg_per_reference_unit: float
    quantity: float
    quantity_unit: str
    quantity_reference: float
    reference_unit: str
    family: str
    method: str
    uncertainty_pct: float | None
    low_kg: float | None
    high_kg: float | None

    def as_dict(self) -> dict:
        return asdict(self)


def unit_family(unit: str) -> str | None:
    for family, units in UNIT_FAMILIES.items():
        if unit in units:
            return family
    return None


def reference_for(unit: str) -> tuple[str, float]:
    """Retourne (unité de référence, coefficient) pour une unité donnée."""
    if unit not in UNIT_TO_REFERENCE:
        raise CarbonCalculationError(f"Unité inconnue : « {unit} ».")
    return UNIT_TO_REFERENCE[unit]


def parse_factor_unit(factor_unit: str) -> tuple[str, float, str, str]:
    """Analyse « kgCO2e/kWh ».

    Retourne (unité de référence, coefficient de conversion du dénominateur,
    famille, préfixe du numérateur).
    """
    if not factor_unit or "/" not in factor_unit:
        raise CarbonCalculationError(
            f"Unité de facteur invalide « {factor_unit} ». Format attendu : kgCO2e/unité."
        )
    numerator, denominator = [part.strip() for part in factor_unit.split("/", 1)]
    prefix = None
    for candidate in ("kg", "t", "g"):
        if numerator.lower().startswith(candidate):
            prefix = candidate
            break
    if prefix is None:
        raise CarbonCalculationError(
            f"Numérateur non reconnu dans « {factor_unit} » (attendu : gCO2e, kgCO2e ou tCO2e)."
        )
    if denominator in UNIT_FAMILIES.get("monétaire", []):
        # Facteur monétaire : kgCO2e par unité de devise. La devise sert
        # d'unité de référence, sans coefficient de conversion.
        return denominator, 1.0, "monétaire", prefix
    if denominator not in UNIT_TO_REFERENCE:
        raise CarbonCalculationError(
            f"Dénominateur « {denominator} » non reconnu. Utilisez une unité du référentiel."
        )
    reference_unit, denominator_coefficient = UNIT_TO_REFERENCE[denominator]
    return reference_unit, denominator_coefficient, (unit_family(denominator) or "monétaire"), prefix


def factor_to_kg_per_reference(value: float, factor_unit: str) -> tuple[float, str, str, str]:
    """Convertit un facteur en kgCO2e par unité de référence."""
    reference_unit, denominator_coefficient, family, prefix = parse_factor_unit(factor_unit)
    kg_per_denominator = float(value) * NUMERATOR_TO_KG[prefix]
    # 1 unité du dénominateur = denominator_coefficient unités de référence
    kg_per_reference = kg_per_denominator / denominator_coefficient
    return kg_per_reference, reference_unit, family, prefix


def compute_physical_emissions(
    quantity: float,
    quantity_unit: str,
    factor_value: float,
    factor_unit: str,
    uncertainty_pct: float | None = None,
) -> EmissionResult:
    """Émissions = quantité convertie × facteur converti (approche physique)."""
    if quantity is None or float(quantity) < 0:
        raise CarbonCalculationError("La quantité doit être un nombre positif ou nul.")
    if factor_value is None or float(factor_value) < 0:
        raise CarbonCalculationError("Le facteur d'émission doit être positif ou nul.")

    kg_per_reference, reference_unit, family, _ = factor_to_kg_per_reference(factor_value, factor_unit)
    quantity_ref_unit, quantity_coefficient = reference_for(quantity_unit)
    if quantity_ref_unit != reference_unit:
        raise CarbonCalculationError(
            f"Incohérence d'unités : quantité en « {quantity_unit} » et facteur en « {factor_unit} ». "
            f"La quantité doit être exprimée en {reference_unit}."
        )

    converted_quantity = float(quantity) * quantity_coefficient
    kg = converted_quantity * kg_per_reference
    low, high = _range(kg, uncertainty_pct)
    return EmissionResult(
        emissions_kg=kg,
        emissions_t=kg / 1000.0,
        factor_value=float(factor_value),
        factor_unit=factor_unit,
        factor_kg_per_reference_unit=kg_per_reference,
        quantity=float(quantity),
        quantity_unit=quantity_unit,
        quantity_reference=converted_quantity,
        reference_unit=reference_unit,
        family=family,
        method="physique",
        uncertainty_pct=uncertainty_pct,
        low_kg=low,
        high_kg=high,
    )


def compute_monetary_emissions(
    amount: float,
    amount_currency: str,
    factor_value: float,
    factor_unit: str,
    uncertainty_pct: float | None = None,
    fx_rate: float | None = None,
) -> EmissionResult:
    """Émissions = dépense × ratio monétaire (approche monétaire, moins précise).

    `fx_rate` : nombre d'unités de la devise du facteur pour 1 unité de la
    devise du montant. Obligatoire si les devises diffèrent.
    """
    if amount is None or float(amount) < 0:
        raise CarbonCalculationError("Le montant doit être un nombre positif ou nul.")
    if "/" not in (factor_unit or ""):
        raise CarbonCalculationError("Un facteur monétaire doit avoir la forme kgCO2e/EUR.")
    factor_currency = factor_unit.split("/", 1)[1].strip()
    if unit_family(factor_currency) != "monétaire":
        raise CarbonCalculationError(
            f"« {factor_unit} » n'est pas un facteur monétaire (dénominateur en devise attendu)."
        )
    if factor_currency != amount_currency:
        if not fx_rate or fx_rate <= 0:
            raise CarbonCalculationError(
                f"Devise du facteur ({factor_currency}) différente de la devise du montant "
                f"({amount_currency}) : un taux de conversion explicite est nécessaire."
            )
        amount_in_factor_currency = float(amount) * float(fx_rate)
    else:
        amount_in_factor_currency = float(amount)

    kg_per_currency, _, _, _ = factor_to_kg_per_reference(factor_value, factor_unit)
    kg = amount_in_factor_currency * kg_per_currency
    low, high = _range(kg, uncertainty_pct)
    return EmissionResult(
        emissions_kg=kg,
        emissions_t=kg / 1000.0,
        factor_value=float(factor_value),
        factor_unit=factor_unit,
        factor_kg_per_reference_unit=kg_per_currency,
        quantity=float(amount),
        quantity_unit=amount_currency,
        quantity_reference=amount_in_factor_currency,
        reference_unit=factor_currency,
        family="monétaire",
        method="monétaire",
        uncertainty_pct=uncertainty_pct,
        low_kg=low,
        high_kg=high,
    )


def _range(kg: float, uncertainty_pct: float | None) -> tuple[float | None, float | None]:
    if uncertainty_pct is None:
        return None, None
    pct = max(0.0, float(uncertainty_pct)) / 100.0
    return max(0.0, kg * (1 - pct)), kg * (1 + pct)


def compute_operation_emissions(
    operation: dict,
    factor: dict,
    company_currency: str,
    fx_rate: float | None = None,
) -> EmissionResult:
    """Point d'entrée unique utilisé par l'interface et l'import.

    `operation` attend au minimum : method, quantity, unit, amount_company.
    `factor` attend : value, unit, uncertainty_pct.
    """
    method = operation.get("method", "physique")
    if method == "physique":
        return compute_physical_emissions(
            quantity=operation.get("quantity") or 0.0,
            quantity_unit=operation.get("unit") or "",
            factor_value=factor["value"],
            factor_unit=factor["unit"],
            uncertainty_pct=factor.get("uncertainty_pct"),
        )
    return compute_monetary_emissions(
        amount=operation.get("amount_company") or 0.0,
        amount_currency=company_currency,
        factor_value=factor["value"],
        factor_unit=factor["unit"],
        uncertainty_pct=factor.get("uncertainty_pct"),
        fx_rate=fx_rate,
    )


def kg_to_t(kg: float | None) -> float:
    return float(kg or 0.0) / 1000.0


def t_to_kg(t: float | None) -> float:
    return float(t or 0.0) * 1000.0


def aggregate_by(rows: list[dict], key: str, value_key: str = "emissions_kg") -> dict[str, float]:
    totals: dict[str, float] = {}
    for row in rows:
        label = row.get(key) or "Non renseigné"
        totals[label] = totals.get(label, 0.0) + float(row.get(value_key) or 0.0)
    return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))


def uncertainty_summary(rows: list[dict]) -> dict:
    """Somme les bornes basses/hautes lorsque les facteurs en fournissent.

    Les lignes sans incertitude sont exclues des bornes ; le nombre de lignes
    couvertes est retourné pour que l'interface puisse nuancer l'affichage.
    """
    low = 0.0
    high = 0.0
    covered = 0
    total = 0.0
    for row in rows:
        total += float(row.get("emissions_kg") or 0.0)
        if row.get("factor_uncertainty_pct") is not None and row.get("emissions_kg") is not None:
            pct = float(row["factor_uncertainty_pct"]) / 100.0
            value = float(row.get("emissions_kg") or 0.0)
            low += max(0.0, value * (1 - pct))
            high += value * (1 + pct)
            covered += 1
    return {
        "total_kg": total,
        "low_kg": low if covered else None,
        "high_kg": high if covered else None,
        "covered_rows": covered,
        "rows": len(rows),
    }
