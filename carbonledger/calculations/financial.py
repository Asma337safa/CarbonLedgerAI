"""Moteur financier déterministe.

Aucun appel à l'IA ici : uniquement des formules testables.
Conventions :
- les montants sont exprimés dans la devise de l'entreprise ;
- `discount_rate_pct` est un pourcentage annuel (ex. 8 pour 8 %) ;
- l'horizon d'analyse est commun aux options comparées ;
- si l'horizon dépasse la durée de vie, des remplacements sont comptés.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import ceil


@dataclass
class InvestmentInputs:
    name: str
    purchase_price: float = 0.0
    lifetime_years: int = 10
    annual_energy_kwh: float = 0.0
    energy_price: float = 0.0
    annual_maintenance: float = 0.0
    annual_operating_other: float = 0.0
    other_costs: float = 0.0
    residual_value: float = 0.0
    emissions_use_kg_per_year: float = 0.0
    emissions_manufacturing_kg: float = 0.0
    supplier: str = ""


@dataclass
class OptionResult:
    name: str
    years: int
    discount_rate_pct: float
    acquisition_cost: float
    replacement_cost: float
    replacements: int
    energy_cost_per_year: float
    maintenance_per_year: float
    other_per_year: float
    opex_per_year: float
    opex_total: float
    residual_value: float
    tco_undiscounted: float
    tco_discounted: float
    annualized_undiscounted: float
    annualized_discounted: float
    emissions_use_total_kg: float
    emissions_manufacturing_kg: float
    emissions_total_kg: float
    emissions_per_year_kg: float
    cost_per_tonne_abatement: float | None = None
    cashflows: list[float] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _safe_years(years: int | float, lifetime: int | float) -> int:
    years = int(years) if years and years > 0 else 1
    return years


def npv(rate: float, cashflows: list[float]) -> float:
    """Valeur actuelle nette. `cashflows[0]` est à la date 0."""
    if rate <= -1:
        raise ValueError("Le taux d'actualisation doit être supérieur à -100 %.")
    return sum(cf / ((1 + rate) ** t) for t, cf in enumerate(cashflows))


def irr(cashflows: list[float], lower: float = -0.99, upper: float = 10.0) -> float | None:
    """Taux de rendement interne par bissection. Retourne None si non calculable."""
    if not cashflows or all(cf >= 0 for cf in cashflows) or all(cf <= 0 for cf in cashflows):
        return None

    def f(rate: float) -> float:
        return npv(rate, cashflows)

    f_low, f_high = f(lower), f(upper)
    if f_low * f_high > 0:
        return None
    for _ in range(200):
        mid = (lower + upper) / 2
        f_mid = f(mid)
        if abs(f_mid) < 1e-7:
            return mid
        if f_low * f_mid < 0:
            upper, f_high = mid, f_mid
        else:
            lower, f_low = mid, f_mid
    return (lower + upper) / 2


def compute_option(inputs: InvestmentInputs, years: int, discount_rate_pct: float = 0.0) -> OptionResult:
    """Calcule le TCO, les coûts annualisés et les émissions d'une option.

    TCO (non actualisé) = prix d'acquisition + autres frais
                          + coûts d'exploitation cumulés
                          + maintenance cumulée
                          + remplacements éventuels
                          - valeur résiduelle.

    TCO actualisé = mêmes flux, ramenés à la date 0 au taux annuel fourni.
    """
    years = _safe_years(years, inputs.lifetime_years)
    lifetime = max(1, int(inputs.lifetime_years or years))
    rate = max(0.0, float(discount_rate_pct or 0.0)) / 100.0

    acquisition = max(0.0, float(inputs.purchase_price or 0.0)) + max(0.0, float(inputs.other_costs or 0.0))
    energy_per_year = max(0.0, float(inputs.annual_energy_kwh or 0.0)) * max(0.0, float(inputs.energy_price or 0.0))
    maintenance_per_year = max(0.0, float(inputs.annual_maintenance or 0.0))
    other_per_year = max(0.0, float(inputs.annual_operating_other or 0.0))
    opex_per_year = energy_per_year + maintenance_per_year + other_per_year

    replacements = max(0, ceil(years / lifetime) - 1)
    replacement_cost = replacements * max(0.0, float(inputs.purchase_price or 0.0))

    opex_total = opex_per_year * years
    residual = max(0.0, float(inputs.residual_value or 0.0))

    tco = acquisition + opex_total + replacement_cost - residual

    # Flux de trésorerie : année 0 = acquisition, années 1..n = exploitation,
    # remplacements aux multiples de la durée de vie, valeur résiduelle en fin
    # d'horizon. Le TCO actualisé est dérivé de ces flux (source unique).
    cashflows: list[float] = [-acquisition]
    for year in range(1, years + 1):
        flow = -opex_per_year
        if year % lifetime == 0 and year < years:
            flow -= max(0.0, float(inputs.purchase_price or 0.0))
        if year == years:
            flow += residual
        cashflows.append(flow)
    tco_discounted = -npv(rate, cashflows)

    emissions_use_total = max(0.0, float(inputs.emissions_use_kg_per_year or 0.0)) * years
    emissions_manufacturing = max(0.0, float(inputs.emissions_manufacturing_kg or 0.0)) * (1 + replacements)
    emissions_total = emissions_use_total + emissions_manufacturing

    return OptionResult(
        name=inputs.name,
        years=years,
        discount_rate_pct=float(discount_rate_pct or 0.0),
        acquisition_cost=acquisition,
        replacement_cost=replacement_cost,
        replacements=replacements,
        energy_cost_per_year=energy_per_year,
        maintenance_per_year=maintenance_per_year,
        other_per_year=other_per_year,
        opex_per_year=opex_per_year,
        opex_total=opex_total,
        residual_value=residual,
        tco_undiscounted=tco,
        tco_discounted=tco_discounted,
        annualized_undiscounted=tco / years,
        annualized_discounted=tco_discounted / years,
        emissions_use_total_kg=emissions_use_total,
        emissions_manufacturing_kg=emissions_manufacturing,
        emissions_total_kg=emissions_total,
        emissions_per_year_kg=emissions_total / years,
        cashflows=cashflows,
    )


def compare_options(
    options: list[InvestmentInputs], years: int, discount_rate_pct: float = 0.0
) -> list[OptionResult]:
    """Calcule chaque option et ajoute les écarts par rapport au TCO le plus bas.

    Aucune option n'est désignée « meilleure » : le classement financier est
    fourni, mais la décision dépend aussi du carbone et des objectifs.
    """
    results = [compute_option(option, years, discount_rate_pct) for option in options]
    if not results:
        return []
    min_tco = min(result.tco_undiscounted for result in results)
    max_tco = max(result.tco_undiscounted for result in results)
    min_carbon = min(result.emissions_total_kg for result in results)
    for result in results:
        result.extra = {
            "delta_tco_vs_min": result.tco_undiscounted - min_tco,
            "delta_tco_vs_max": result.tco_undiscounted - max_tco,
            "delta_carbon_vs_min_kg": result.emissions_total_kg - min_carbon,
        }
    return results


def annualize(value: float, years: int) -> float:
    return float(value or 0.0) / max(1, int(years or 1))


def simple_payback(initial_investment: float, annual_savings: float) -> float | None:
    """Délai de récupération simple, en années. None si les économies sont nulles."""
    if annual_savings <= 0 or initial_investment <= 0:
        return None
    return initial_investment / annual_savings


def roi(initial_investment: float, total_gain: float) -> float | None:
    """Retour sur investissement en %. None si l'investissement est nul."""
    if initial_investment <= 0:
        return None
    return (total_gain / initial_investment) * 100.0


def savings(reference_cost: float, alternative_cost: float) -> float:
    """Économie positive si l'alternative est moins chère que la référence."""
    return float(reference_cost or 0.0) - float(alternative_cost or 0.0)


def abatement_cost(delta_cost: float, delta_emissions_kg: float) -> float | None:
    """Coût d'abattement en devise par tonne de CO2e évitée (None si non pertinent)."""
    delta_t = float(delta_emissions_kg or 0.0) / 1000.0
    if abs(delta_t) < 1e-9:
        return None
    return float(delta_cost or 0.0) / delta_t


def variance(forecast: float, actual: float, kind: str = "cost") -> dict:
    """Analyse d'écart prévision / réalisation.

    kind: "cost" ou "emission" → une réalisation supérieure est défavorable ;
          "saving" → une réalisation inférieure est défavorable.
    """
    forecast = float(forecast or 0.0)
    actual = float(actual or 0.0)
    absolute = actual - forecast
    relative = (absolute / abs(forecast) * 100.0) if forecast else None
    if kind == "saving":
        favorable = absolute >= 0
    else:
        favorable = absolute <= 0
    return {
        "absolute": absolute,
        "relative_pct": relative,
        "favorable": favorable,
        "status": "Favorable" if favorable else "Défavorable",
    }


def monthly_series(rows: list[dict], value_key: str = "amount", date_key: str = "period") -> dict[str, float]:
    """Agrège des lignes par mois AAAA-MM (utilisé par les graphiques)."""
    series: dict[str, float] = {}
    for row in rows:
        period = row.get(date_key)
        if period is None:
            continue
        key = period.strftime("%Y-%m") if hasattr(period, "strftime") else str(period)[:7]
        series[key] = series.get(key, 0.0) + float(row.get(value_key) or 0.0)
    return dict(sorted(series.items()))
