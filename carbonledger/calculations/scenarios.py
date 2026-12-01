"""Moteur de simulation de scénarios.

Les scénarios ne sont pas des prévisions : ce sont des hypothèses explicites,
appliquées de façon déterministe au même jeu de formules que l'analyse de
référence. Chaque résultat conserve les hypothèses utilisées.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from carbonledger.config import (
    CATEGORY_ENERGY,
    CATEGORY_FUEL,
    CATEGORY_MATERIALS,
    CATEGORY_TRANSPORT,
)

# Valeurs proposées à titre de point de départ, entièrement modifiables.
SCENARIO_PRESETS: dict[str, dict[str, float]] = {
    "Initial": {
        "energy_price_pct": 0.0,
        "fuel_price_pct": 0.0,
        "production_volume_pct": 0.0,
        "energy_consumption_pct": 0.0,
        "material_price_pct": 0.0,
        "emission_factor_pct": 0.0,
        "duration_years": 3.0,
        "carbon_price_per_t": 0.0,
    },
    "Optimiste": {
        "energy_price_pct": -10.0,
        "fuel_price_pct": -5.0,
        "production_volume_pct": 5.0,
        "energy_consumption_pct": -8.0,
        "material_price_pct": -3.0,
        "emission_factor_pct": -5.0,
        "duration_years": 3.0,
        "carbon_price_per_t": 0.0,
    },
    "Pessimiste": {
        "energy_price_pct": 25.0,
        "fuel_price_pct": 15.0,
        "production_volume_pct": -5.0,
        "energy_consumption_pct": 10.0,
        "material_price_pct": 10.0,
        "emission_factor_pct": 10.0,
        "duration_years": 3.0,
        "carbon_price_per_t": 0.0,
    },
}

ASSUMPTION_LABELS = {
    "energy_price_pct": "Prix de l'électricité (%)",
    "fuel_price_pct": "Prix des carburants (%)",
    "production_volume_pct": "Volume de production (%)",
    "energy_consumption_pct": "Consommation énergétique (%)",
    "material_price_pct": "Prix des matières premières (%)",
    "emission_factor_pct": "Facteurs d'émission (%)",
    "duration_years": "Durée simulée (années)",
    "carbon_price_per_t": "Prix interne du carbone (devise / tCO2e)",
}


@dataclass
class Baseline:
    """Base annuelle de référence, issue des données réelles de l'entreprise."""

    cost_energy: float = 0.0
    cost_fuel: float = 0.0
    cost_materials: float = 0.0
    cost_transport: float = 0.0
    cost_other: float = 0.0
    emissions_energy_kg: float = 0.0
    emissions_fuel_kg: float = 0.0
    emissions_transport_kg: float = 0.0
    emissions_other_kg: float = 0.0
    months: int = 12

    @property
    def cost_total(self) -> float:
        return self.cost_energy + self.cost_fuel + self.cost_materials + self.cost_transport + self.cost_other

    @property
    def emissions_total_kg(self) -> float:
        return (
            self.emissions_energy_kg
            + self.emissions_fuel_kg
            + self.emissions_transport_kg
            + self.emissions_other_kg
        )

    def annualized(self) -> "Baseline":
        months = max(1, int(self.months or 12))
        factor = 12.0 / months
        return Baseline(
            cost_energy=self.cost_energy * factor,
            cost_fuel=self.cost_fuel * factor,
            cost_materials=self.cost_materials * factor,
            cost_transport=self.cost_transport * factor,
            cost_other=self.cost_other * factor,
            emissions_energy_kg=self.emissions_energy_kg * factor,
            emissions_fuel_kg=self.emissions_fuel_kg * factor,
            emissions_transport_kg=self.emissions_transport_kg * factor,
            emissions_other_kg=self.emissions_other_kg * factor,
            months=12,
        )


@dataclass
class ScenarioAssumptions:
    energy_price_pct: float = 0.0
    fuel_price_pct: float = 0.0
    production_volume_pct: float = 0.0
    energy_consumption_pct: float = 0.0
    material_price_pct: float = 0.0
    emission_factor_pct: float = 0.0
    duration_years: float = 3.0
    carbon_price_per_t: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "ScenarioAssumptions":
        data = data or {}
        allowed = {field_name for field_name in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{key: float(value) for key, value in data.items() if key in allowed and value is not None})


@dataclass
class ScenarioResult:
    years: float
    cost_energy: float
    cost_fuel: float
    cost_materials: float
    cost_transport: float
    cost_other: float
    cost_total: float
    carbon_cost: float
    cost_with_carbon: float
    emissions_energy_kg: float
    emissions_fuel_kg: float
    emissions_transport_kg: float
    emissions_other_kg: float
    emissions_total_kg: float
    baseline_cost: float
    baseline_emissions_kg: float
    delta_cost: float
    delta_cost_pct: float | None
    delta_emissions_kg: float
    delta_emissions_pct: float | None
    savings_vs_baseline: float
    emissions_avoided_kg: float
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def build_baseline(operations: list[dict], months: int = 12) -> Baseline:
    """Construit la base annuelle à partir des opérations enregistrées.

    `operations` : lignes avec `category`, `amount_company`, `emissions_kg`.
    """
    baseline = Baseline(months=max(1, int(months or 12)))
    for row in operations:
        category = row.get("category")
        cost = float(row.get("amount_company") or 0.0)
        emissions = float(row.get("emissions_kg") or 0.0)
        if category == CATEGORY_ENERGY:
            baseline.cost_energy += cost
            baseline.emissions_energy_kg += emissions
        elif category == CATEGORY_FUEL:
            baseline.cost_fuel += cost
            baseline.emissions_fuel_kg += emissions
        elif category == CATEGORY_MATERIALS:
            baseline.cost_materials += cost
            baseline.emissions_other_kg += emissions
        elif category == CATEGORY_TRANSPORT:
            baseline.cost_transport += cost
            baseline.emissions_transport_kg += emissions
        else:
            baseline.cost_other += cost
            baseline.emissions_other_kg += emissions
    return baseline


def run_scenario(baseline_annual: Baseline, assumptions: ScenarioAssumptions) -> ScenarioResult:
    """Applique les hypothèses à la base annuelle et calcule les écarts.

    Les coûts énergie/carburant dépendent du prix, du volume de production et
    de la consommation unitaire. Les émissions dépendent du volume, de la
    consommation et du facteur d'émission. Le prix interne du carbone est
    ajouté séparément : il ne modifie pas les émissions physiques.
    """
    base = baseline_annual
    years = max(0.1, float(assumptions.duration_years or 1.0))

    price_e = 1 + assumptions.energy_price_pct / 100.0
    price_f = 1 + assumptions.fuel_price_pct / 100.0
    volume = 1 + assumptions.production_volume_pct / 100.0
    consumption = 1 + assumptions.energy_consumption_pct / 100.0
    price_m = 1 + assumptions.material_price_pct / 100.0
    factor = 1 + assumptions.emission_factor_pct / 100.0

    cost_energy = base.cost_energy * price_e * volume * consumption
    cost_fuel = base.cost_fuel * price_f * volume * consumption
    cost_materials = base.cost_materials * price_m * volume
    cost_transport = base.cost_transport * price_f * volume
    cost_other = base.cost_other * volume
    cost_total = cost_energy + cost_fuel + cost_materials + cost_transport + cost_other

    emissions_energy = base.emissions_energy_kg * volume * consumption * factor
    emissions_fuel = base.emissions_fuel_kg * volume * consumption * factor
    emissions_transport = base.emissions_transport_kg * volume * factor
    emissions_other = base.emissions_other_kg * volume * factor
    emissions_total = emissions_energy + emissions_fuel + emissions_transport + emissions_other

    carbon_cost = (emissions_total * years / 1000.0) * max(0.0, assumptions.carbon_price_per_t)
    cost_with_carbon = cost_total * years + carbon_cost

    baseline_cost = base.cost_total * years
    baseline_emissions = base.emissions_total_kg * years
    delta_cost = cost_with_carbon - baseline_cost
    delta_emissions = emissions_total * years - baseline_emissions

    return ScenarioResult(
        years=years,
        cost_energy=cost_energy * years,
        cost_fuel=cost_fuel * years,
        cost_materials=cost_materials * years,
        cost_transport=cost_transport * years,
        cost_other=cost_other * years,
        cost_total=cost_total * years,
        carbon_cost=carbon_cost,
        cost_with_carbon=cost_with_carbon,
        emissions_energy_kg=emissions_energy * years,
        emissions_fuel_kg=emissions_fuel * years,
        emissions_transport_kg=emissions_transport * years,
        emissions_other_kg=emissions_other * years,
        emissions_total_kg=emissions_total * years,
        baseline_cost=baseline_cost,
        baseline_emissions_kg=baseline_emissions,
        delta_cost=delta_cost,
        delta_cost_pct=(delta_cost / baseline_cost * 100.0) if baseline_cost else None,
        delta_emissions_kg=delta_emissions,
        delta_emissions_pct=(delta_emissions / baseline_emissions * 100.0) if baseline_emissions else None,
        savings_vs_baseline=-delta_cost,
        emissions_avoided_kg=-delta_emissions,
        details={
            "annual_cost_energy": cost_energy,
            "annual_cost_fuel": cost_fuel,
            "annual_cost_materials": cost_materials,
            "annual_cost_transport": cost_transport,
            "annual_cost_other": cost_other,
            "annual_emissions_energy_kg": emissions_energy,
            "annual_emissions_fuel_kg": emissions_fuel,
            "annual_emissions_transport_kg": emissions_transport,
            "annual_emissions_other_kg": emissions_other,
        },
    )
