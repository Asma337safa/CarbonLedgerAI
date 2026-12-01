"""Simulateur de scénarios : hypothèses explicites et recalcul déterministe."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.calculations import scenarios
from carbonledger.components import charts, tables
from carbonledger.components.theme import callout, empty_state, kpi_row, page_header, section_header
from carbonledger.config import format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ledger_service

KINDS = ["Initial", "Optimiste", "Pessimiste"]


def render(ctx: AppContext) -> None:
    page_header(
        "Simulateur de scénarios",
        "Faites varier les prix, les volumes, les consommations et les facteurs d'émission. Les résultats sont "
        "recalculés avec les mêmes formules que l'analyse de référence ; ce ne sont pas des prévisions.",
        eyebrow="Décision",
    )

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        operations = repo.list_operations(session, ctx.company_id)
        saved = repo.list_scenarios(session, ctx.company_id, limit=30)
        saved_rows = [
            {
                "id": scenario.id,
                "nom": scenario.name,
                "type": scenario.kind,
                "date": scenario.created_at,
                "hypotheses": scenario.assumptions,
                "resultats": scenario.results,
            }
            for scenario in saved
        ]
        baseline = ledger_service.scenario_baseline(company, operations)
        currency = company.currency

    if not operations:
        empty_state(
            "Simulation impossible sans données",
            "Enregistrez au moins quelques opérations pour construire la base de référence annuelle.",
            icon="🧪",
        )
        return

    kpi_row(
        [
            {
                "label": "Base annuelle — dépenses",
                "value": format_money(baseline.cost_total, currency),
                "meta": f"Annualisée sur la période analysée",
            },
            {
                "label": "Base annuelle — émissions",
                "value": f"{format_number(baseline.emissions_total_kg / 1000, 1)} tCO₂e",
                "meta": "Somme des catégories calculées",
                "tone": "gold",
            },
            {
                "label": "Énergie + carburant",
                "value": format_money(baseline.cost_energy + baseline.cost_fuel, currency),
                "meta": "Part la plus sensible aux prix",
                "tone": "navy",
            },
            {
                "label": "Matières premières",
                "value": format_money(baseline.cost_materials, currency),
                "meta": "Sensible aux volumes et aux prix",
            },
        ]
    )

    section_header(
        "Hypothèses par scénario",
        "Chaque pourcentage s'applique à la base annuelle. Les hypothèses sont enregistrées avec le scénario.",
    )
    tabs = st.tabs(KINDS)
    assumptions: dict[str, scenarios.ScenarioAssumptions] = {}
    for tab, kind in zip(tabs, KINDS):
        with tab:
            assumptions[kind] = _assumption_inputs(ctx, kind)

    if st.button("Réinitialiser les hypothèses", key="scenario_reset"):
        for kind in KINDS:
            for field in scenarios.ASSUMPTION_LABELS:
                st.session_state.pop(f"sc_{ctx.company_id}_{kind}_{field}", None)
        st.rerun()

    results = {kind: scenarios.run_scenario(baseline, value) for kind, value in assumptions.items()}
    initial = results["Initial"]

    section_header("Résultats comparés", "Écarts calculés par rapport au scénario initial tel qu'il est paramétré ci-dessus.")
    _comparison_table(results, initial, currency)
    _charts(results, currency)

    col1, col2 = st.columns(2)
    with col1:
        _scenario_detail("Optimiste", results["Optimiste"], initial, currency)
    with col2:
        _scenario_detail("Pessimiste", results["Pessimiste"], initial, currency)

    st.divider()
    _save_scenario(ctx, assumptions, results, currency)
    _saved_scenarios(ctx, saved_rows, currency)


def _assumption_inputs(ctx: AppContext, kind: str) -> scenarios.ScenarioAssumptions:
    preset = scenarios.SCENARIO_PRESETS[kind]
    values: dict[str, float] = {}
    col1, col2 = st.columns(2)
    fields = list(scenarios.ASSUMPTION_LABELS.keys())
    for index, field in enumerate(fields):
        target = col1 if index % 2 == 0 else col2
        label = scenarios.ASSUMPTION_LABELS[field]
        with target:
            if field == "duration_years":
                values[field] = st.number_input(
                    label, min_value=1.0, max_value=20.0, value=float(preset[field]), step=1.0,
                    key=f"sc_{ctx.company_id}_{kind}_{field}",
                )
            elif field == "carbon_price_per_t":
                values[field] = st.number_input(
                    label, min_value=0.0, max_value=2000.0, value=float(preset[field]), step=10.0,
                    key=f"sc_{ctx.company_id}_{kind}_{field}",
                    help="Prix interne du carbone appliqué aux émissions simulées. Il s'ajoute au coût, sans modifier les émissions physiques.",
                )
            else:
                values[field] = st.number_input(
                    label, min_value=-100.0, max_value=200.0, value=float(preset[field]), step=1.0,
                    key=f"sc_{ctx.company_id}_{kind}_{field}",
                    help="Variation en pourcentage par rapport à la base annuelle.",
                )
    return scenarios.ScenarioAssumptions(**values)


def _comparison_table(results: dict, initial, currency: str) -> None:
    frame = pd.DataFrame(
        [
            {
                "Scénario": kind,
                "Coût total": result.cost_total,
                "Prix interne du carbone": result.carbon_cost,
                "Coût avec carbone": result.cost_with_carbon,
                "Émissions (tCO2e)": result.emissions_total_kg / 1000,
                "Écart coût vs initial": result.delta_cost,
                "Écart coût (%)": result.delta_cost_pct,
                "Écart émissions vs initial (t)": result.delta_emissions_kg / 1000,
                "Écart émissions (%)": result.delta_emissions_pct,
                "Économies vs initial": result.savings_vs_baseline,
            }
            for kind, result in results.items()
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Coût total": st.column_config.NumberColumn(f"Coût total ({currency})", format="%.0f"),
            "Prix interne du carbone": st.column_config.NumberColumn(f"Carbone ({currency})", format="%.0f"),
            "Coût avec carbone": st.column_config.NumberColumn(f"Coût complet ({currency})", format="%.0f"),
            "Émissions (tCO2e)": st.column_config.NumberColumn("Émissions (tCO2e)", format="%.1f"),
            "Écart coût vs initial": st.column_config.NumberColumn(f"Écart coût ({currency})", format="%.0f"),
            "Écart coût (%)": st.column_config.NumberColumn("Écart coût (%)", format="%.1f"),
            "Écart émissions vs initial (t)": st.column_config.NumberColumn("Écart émissions (t)", format="%.1f"),
            "Écart émissions (%)": st.column_config.NumberColumn("Écart émissions (%)", format="%.1f"),
            "Économies vs initial": st.column_config.NumberColumn(f"Économies ({currency})", format="%.0f"),
        },
    )
    st.caption(
        "« Coût avec carbone » = coût simulé sur la durée + prix interne du carbone × émissions simulées. "
        "Le prix interne ne modifie pas les émissions physiques."
    )


def _charts(results: dict, currency: str) -> None:
    col1, col2 = st.columns(2)
    with col1:
        figure = charts.grouped_bar_chart(
            list(results.keys()),
            {"Coût avec carbone": [result.cost_with_carbon for result in results.values()]},
            f"Coût simulé sur la durée ({currency})",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")
    with col2:
        figure = charts.grouped_bar_chart(
            list(results.keys()),
            {"Émissions simulées": [result.emissions_total_kg / 1000 for result in results.values()]},
            "Émissions simulées (tCO₂e)",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")


def _scenario_detail(kind: str, result, initial, currency: str) -> None:
    with st.container(border=True):
        st.markdown(f"#### Scénario {kind.lower()}")
        delta_label = "hausse" if result.delta_cost > 0 else "baisse"
        st.markdown(
            f"Coût simulé : **{format_money(result.cost_with_carbon, currency)}** sur "
            f"{format_number(result.years, 1)} an(s), soit une {delta_label} de "
            f"**{format_money(abs(result.delta_cost), currency)}** par rapport au scénario initial."
        )
        st.markdown(
            f"Émissions : **{format_number(result.emissions_total_kg / 1000, 1)} tCO₂e**, "
            f"soit {format_number(result.delta_emissions_kg / 1000, 1)} tCO₂e par rapport au scénario initial."
        )
        if result.savings_vs_baseline > 0:
            st.success(f"Économie simulée par rapport au scénario initial : {format_money(result.savings_vs_baseline, currency)}.")
        elif result.savings_vs_baseline < 0:
            st.warning(f"Surcoût simulé : {format_money(-result.savings_vs_baseline, currency)}.")
        else:
            st.info("Aucun écart de coût avec le scénario initial.")


def _save_scenario(ctx: AppContext, assumptions: dict, results: dict, currency: str) -> None:
    if not ctx.can("manage_scenarios"):
        callout(
            "Votre rôle permet de simuler, mais pas d'enregistrer un scénario. Demandez à un administrateur "
            "ou à un responsable financier de conserver les hypothèses.",
            kind="info",
        )
        return
    section_header("Enregistrer un scénario", "Conservez les hypothèses et les résultats pour les retrouver dans les rapports.")
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        name = st.text_input("Nom du scénario", placeholder="Ex. Budget 2027 — prix de l'énergie +15 %", key="scenario_name")
    with col2:
        kind = st.selectbox("Type", KINDS + ["Personnalisé"], key="scenario_kind")
    with col3:
        st.write("")
        st.write("")
        save = st.button("Enregistrer", type="primary", key="scenario_save", width="stretch")
    if save:
        if not name.strip():
            st.error("Donnez un nom au scénario.")
            return
        base_kind = kind if kind in KINDS else "Pessimiste"
        result = results[base_kind]
        with session_scope() as session:
            repo.save_scenario(
                session, ctx.company_id, name.strip(), kind,
                assumptions[base_kind].as_dict(), result.as_dict(), ctx.user_id,
            )
            repo.log_action(session, "enregistrement d'un scénario", company_id=ctx.company_id, user_id=ctx.user_id,
                            detail=name)
        set_flash("success", "Scénario enregistré avec ses hypothèses et ses résultats.")
        st.rerun()
    st.caption(
        "Un scénario personnalisé reprend les hypothèses du scénario sélectionné dans l'onglet correspondant. "
        "Modifiez les onglets avant d'enregistrer."
    )


def _saved_scenarios(ctx: AppContext, saved_rows: list[dict], currency: str) -> None:
    section_header("Scénarios enregistrés", "Chaque enregistrement conserve les hypothèses utilisées et les résultats calculés.")
    if not saved_rows:
        st.caption("Aucun scénario enregistré pour le moment.")
        return
    frame = pd.DataFrame(
        [
            {
                "Nom": row["nom"],
                "Type": row["type"],
                "Date": row["date"].strftime("%d/%m/%Y %H:%M") if row["date"] else "",
                "Coût avec carbone": (row["resultats"] or {}).get("cost_with_carbon"),
                "Émissions (t)": ((row["resultats"] or {}).get("emissions_total_kg") or 0) / 1000,
                "Écart coût": (row["resultats"] or {}).get("delta_cost"),
                "Écart émissions (t)": ((row["resultats"] or {}).get("delta_emissions_kg") or 0) / 1000,
            }
            for row in saved_rows
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Coût avec carbone": st.column_config.NumberColumn(f"Coût avec carbone ({currency})", format="%.0f"),
            "Émissions (t)": st.column_config.NumberColumn("Émissions (tCO2e)", format="%.1f"),
            "Écart coût": st.column_config.NumberColumn(f"Écart coût ({currency})", format="%.0f"),
            "Écart émissions (t)": st.column_config.NumberColumn("Écart émissions (t)", format="%.1f"),
        },
    )
    options = {f"{row['nom']} — {row['date'].strftime('%d/%m/%Y') if row['date'] else ''}": row["id"] for row in saved_rows}
    if not ctx.can("manage_scenarios"):
        callout("Votre rôle permet de consulter les scénarios, mais pas de les supprimer.", kind="info")
        return
    selected = st.selectbox("Scénario à supprimer", list(options.keys()), key="scenario_delete_select")
    confirm = st.checkbox("Je confirme la suppression de ce scénario.", key="scenario_delete_confirm")
    if st.button("Supprimer le scénario", disabled=not confirm, key="scenario_delete"):
        with session_scope() as session:
            repo.delete_scenario(session, options[selected])
        set_flash("success", "Scénario supprimé.")
        st.rerun()
