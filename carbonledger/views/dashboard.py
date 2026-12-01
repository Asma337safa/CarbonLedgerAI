"""Tableau de bord : synthèse financière, environnementale et pilotage."""

from __future__ import annotations

import streamlit as st

from carbonledger.auth import AppContext, set_page, set_flash, switch_company
from carbonledger.components import charts
from carbonledger.components.theme import (
    callout,
    demo_banner,
    empty_state,
    kpi_row,
    page_header,
    section_header,
)
from carbonledger.config import format_money, format_number, format_percent
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import demo_data, ledger_service


def render(ctx: AppContext) -> None:
    page_header(
        "Tableau de bord",
        "Vision synthétique de vos dépenses, de vos émissions et de l'avancement de vos décisions.",
        eyebrow="Pilotage",
    )
    demo_banner(ctx.is_demo)
    currency = ctx.currency

    with session_scope() as session:
        operations = repo.list_operations(session, ctx.company_id)
        projects = repo.list_projects(session, ctx.company_id)
        actions = repo.list_actions(session, ctx.company_id)
        records = repo.list_performance_records(session, ctx.company_id)
        kpis = ledger_service.financial_kpis(ctx.company, operations, projects, actions, records)
        rows = ledger_service.operations_as_dicts(operations)
        categories = ledger_service.category_breakdown(rows)
        monthly = ledger_service.monthly_series(rows)
        quality = ledger_service.data_quality(rows)
        performance = ledger_service.performance_rows(records)
        project_results = [(project.name, ledger_service.investment_results(project)) for project in projects]

    if not rows and not projects:
        _onboarding(ctx)
        return

    # ------------------------------------------------------------------ KPI
    section_header("Indicateurs financiers", "Montants sur la période analysée, dans la devise de l'entreprise.")
    kpi_row(
        [
            {
                "label": "Dépenses analysées",
                "value": format_money(kpis["total_cost"], currency),
                "meta": f"{kpis['operations_count']} opérations · {kpis['months']} mois",
            },
            {
                "label": "TCO le plus bas cumulé",
                "value": format_money(kpis["tco_min_total"], currency) if kpis["projects_count"] else "—",
                "meta": f"{kpis['projects_count']} projet(s) · {kpis['options_count']} option(s)",
                "tone": "navy",
            },
            {
                "label": "Économies potentielles",
                "value": format_money(kpis["potential_savings"], currency),
                "meta": "Plan d'action — estimations non garanties",
                "tone": "gold",
            },
            {
                "label": "Coût énergétique",
                "value": format_money(kpis["energy_cost"] + kpis["fuel_cost"], currency),
                "meta": f"{format_percent((kpis['energy_cost'] + kpis['fuel_cost']) / kpis['total_cost'] * 100 if kpis['total_cost'] else None, 1)} des dépenses",
            },
        ]
    )
    kpi_row(
        [
            {
                "label": "Coût de maintenance",
                "value": format_money(kpis["maintenance_cost"], currency),
                "meta": "Opérations de maintenance enregistrées",
                "tone": "navy",
            },
            {
                "label": "Dépenses annualisées",
                "value": format_money(kpis["annual_cost"], currency),
                "meta": f"Base {kpis['months']} mois",
                "tone": "gold",
            },
            {
                "label": "Coût par tCO₂e",
                "value": format_money(kpis["cost_per_tco2e"], currency) if kpis["cost_per_tco2e"] else "Non calculable",
                "meta": "Indicateur de cadrage, non comparable entre secteurs",
            },
            {
                "label": "Dernier mois analysé",
                "value": format_money(monthly[-1]["cost"], currency) if monthly else "—",
                "meta": _month_label(monthly[-1]["month"]) if monthly else "Aucune donnée",
                "delta": _month_delta(monthly),
                "delta_positive": _month_delta_positive(monthly),
                "tone": "navy",
            },
        ]
    )

    section_header("Indicateurs environnementaux", "Émissions estimées par le moteur carbone, à partir des facteurs documentés.")
    kpi_row(
        [
            {
                "label": "Émissions totales",
                "value": f"{format_number(kpis['total_emissions_t'], 1)} tCO₂e",
                "meta": f"{quality['with_factor']} / {quality['rows']} opérations couvertes",
            },
            {
                "label": "Émissions annualisées",
                "value": f"{format_number(kpis['annual_emissions_kg'] / 1000, 1)} tCO₂e",
                "meta": f"Base {kpis['months']} mois",
                "tone": "navy",
            },
            {
                "label": "Réduction potentielle",
                "value": f"{format_number(kpis['potential_reduction_t'], 1)} tCO₂e",
                "meta": "Actions non réalisées — estimations",
                "tone": "gold",
            },
            {
                "label": "Qualité des données",
                "value": f"{format_number(quality['coverage_pct'], 0)} %",
                "meta": "Part des opérations avec facteur d'émission",
                "tone": "navy" if quality["coverage_pct"] >= 80 else "danger",
            },
        ]
    )

    section_header("Indicateurs de pilotage", "Avancement des projets, des actions et des objectifs.")
    objectives = kpis["objectives"]
    kpi_row(
        [
            {"label": "Projets analysés", "value": str(kpis["projects_count"]), "meta": f"{kpis['options_count']} options comparées"},
            {"label": "Actions prioritaires", "value": str(kpis["priority_actions"]), "meta": f"{kpis['actions_done']} / {kpis['actions_total']} actions réalisées", "tone": "gold"},
            {"label": "Économies réalisées", "value": format_money(kpis["realized_savings"], currency), "meta": "Actions au statut « Réalisée »", "tone": "navy"},
            {
                "label": "Objectifs atteints",
                "value": format_percent(objectives["rate_pct"], 0) if objectives["measured"] else "Non mesuré",
                "meta": f"{objectives['achieved']} / {objectives['measured']} indicateurs" if objectives["measured"] else "Renseignez le suivi des performances",
            },
        ]
    )

    # ------------------------------------------------------------------ Charts
    section_header("Évolutions et répartitions", "Graphiques interactifs construits à partir des opérations enregistrées.")
    left, right = st.columns(2, gap="medium")
    with left:
        if monthly:
            figure = charts.line_chart(
                [row["month"] for row in monthly],
                [row["cost"] for row in monthly],
                "Évolution mensuelle des dépenses",
                color="#0B5D4F",
                suffix=f" {currency}",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
        else:
            st.caption("Aucune dépense enregistrée.")
    with right:
        if monthly:
            figure = charts.line_chart(
                [row["month"] for row in monthly],
                [row["emissions_kg"] / 1000 for row in monthly],
                "Évolution mensuelle des émissions",
                color="#D9A441",
                suffix=" tCO2e",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
        else:
            st.caption("Aucune émission calculée.")

    left, right = st.columns(2, gap="medium")
    with left:
        if categories:
            figure = charts.bar_chart(
                [category["category"] for category in categories],
                [category["cost"] for category in categories],
                f"Dépenses par catégorie ({currency})",
                horizontal=True,
                color="#12263F",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
    with right:
        if categories:
            figure = charts.pie_chart(
                [category["category"] for category in categories if category["emissions_kg"] > 0],
                [category["emissions_kg"] for category in categories if category["emissions_kg"] > 0],
                "Répartition des émissions par catégorie",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
            else:
                st.caption("Aucune émission calculée : vérifiez les facteurs d'émission.")

    # ------------------------------------------------------------------ Investments
    if project_results:
        section_header("Investissements en cours d'analyse", "TCO non actualisé sur l'horizon de chaque projet. Aucune option n'est désignée automatiquement.")
        for project_name, results in project_results[:2]:
            if not results:
                continue
            figure = charts.bar_chart(
                [result.name for result in results],
                [result.tco_undiscounted for result in results],
                f"{project_name} — coût total de possession ({currency})",
                color="#0B5D4F",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
            cheapest = min(results, key=lambda item: item.tco_undiscounted)
            lowest_carbon = min(results, key=lambda item: item.emissions_total_kg)
            if cheapest.name == lowest_carbon.name:
                st.caption(
                    f"Sur ce projet, « {cheapest.name} » présente à la fois le TCO et les émissions cumulées les plus faibles. "
                    "Vérifiez néanmoins les hypothèses et la qualité des données."
                )
            else:
                st.caption(
                    f"Compromis à arbitrer : « {cheapest.name} » a le TCO le plus bas, tandis que "
                    f"« {lowest_carbon.name} » a les émissions cumulées les plus faibles."
                )
            if st.button("Ouvrir le comparateur", key=f"dash_project_{project_name}"):
                set_page("investment_comparator")
                st.rerun()

    # ------------------------------------------------------------------ Attention points
    section_header("Points d'attention", "Signaux calculés à partir de vos données, sans jugement automatique.")
    alerts = _attention_points(kpis, quality, categories, performance)
    for kind, text in alerts:
        callout(text, kind=kind)
    if not alerts:
        callout("Aucun signal particulier sur le périmètre actuel. Complétez vos données pour affiner l'analyse.", kind="success")

    # ------------------------------------------------------------------ Quick links
    st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)
    cols = st.columns(3)
    with cols[0]:
        if st.button("Saisir une dépense", width="stretch", key="dash_goto_finance"):
            set_page("financial_analysis")
            st.rerun()
    with cols[1]:
        if st.button("Simuler un scénario", width="stretch", key="dash_goto_scenario"):
            set_page("scenario_simulator")
            st.rerun()
    with cols[2]:
        if st.button("Générer un rapport", width="stretch", key="dash_goto_reports"):
            set_page("reports")
            st.rerun()


def _onboarding(ctx: AppContext) -> None:
    empty_state(
        "Votre espace est prêt",
        "Aucune opération ni investissement n'est encore enregistré. Importez vos dépenses ou explorez "
        "le jeu de démonstration clairement identifié pour découvrir les modules.",
        icon="🌱",
    )
    left, right = st.columns(2)
    with left:
        if st.button("Saisir mes premières données", type="primary", width="stretch", key="onboard_finance"):
            set_page("financial_analysis")
            st.rerun()
        st.caption("Saisie manuelle ou import Excel / CSV avec contrôle des colonnes et des unités.")
    with right:
        if st.button("Charger le jeu de démonstration", width="stretch", key="onboard_demo"):
            try:
                with session_scope() as session:
                    company = demo_data.create_demo_company(session, ctx.user_id)
                    company_id = company.id
                switch_company(company_id)
                set_flash("info", "Jeu de démonstration chargé. Il est identifié comme fictif dans toute l'application.")
                st.rerun()
            except Exception as exc:
                st.error(f"Impossible de charger la démonstration : {exc}")
        st.caption("Une entreprise de démonstration distincte est créée ; vos données réelles restent intactes.")


def _attention_points(kpis: dict, quality: dict, categories: list[dict], performance: list[dict]) -> list[tuple[str, str]]:
    alerts: list[tuple[str, str]] = []
    if quality["missing_factor"]:
        alerts.append(
            (
                "warning",
                f"{quality['missing_factor']} opération(s) n'ont pas de facteur d'émission : le total carbone est "
                "un minorant. Complétez ces lignes dans l'analyse financière et carbone.",
            )
        )
    if categories:
        top_emission = max(categories, key=lambda item: item["emissions_kg"])
        if top_emission["emissions_kg"] > 0:
            alerts.append(
                (
                    "info",
                    f"Premier poste d'émissions : {top_emission['category']} "
                    f"({format_number(top_emission['emissions_kg'] / 1000, 1)} tCO₂e, "
                    f"{format_number(top_emission['emissions_kg'] / max(kpis['total_emissions_kg'], 1e-9) * 100, 0)} % du total).",
                )
            )
    unfavorable = [row for row in performance if row.get("actual") is not None and row["status"] == "Défavorable"]
    if unfavorable:
        alerts.append(
            (
                "warning",
                f"{len(unfavorable)} indicateur(s) de performance présentent un écart défavorable. "
                "Consultez le suivi des performances pour identifier les causes.",
            )
        )
    if kpis["priority_actions"]:
        alerts.append(
            (
                "gold",
                f"{kpis['priority_actions']} action(s) de priorité haute ne sont pas encore réalisées. "
                "Le plan d'action permet de les affecter et de suivre leur avancement.",
            )
        )
    if quality["monetary"]:
        alerts.append(
            (
                "info",
                f"{quality['monetary']} opération(s) utilisent l'approche monétaire, moins précise que l'approche "
                "physique. Les deux approches ne doivent pas être présentées comme équivalentes.",
            )
        )
    return alerts


def _month_label(month: str) -> str:
    try:
        year, value = month.split("-")
        names = [
            "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre",
        ]
        return f"{names[int(value) - 1]} {year}"
    except (ValueError, IndexError):
        return month


def _month_delta(monthly: list[dict]) -> str | None:
    if len(monthly) < 2:
        return None
    previous, current = monthly[-2]["cost"], monthly[-1]["cost"]
    if not previous:
        return None
    change = (current - previous) / previous * 100
    return f"{'+' if change >= 0 else ''}{format_number(change, 1)} % vs mois précédent"


def _month_delta_positive(monthly: list[dict]) -> bool:
    if len(monthly) < 2 or not monthly[-2]["cost"]:
        return True
    return monthly[-1]["cost"] <= monthly[-2]["cost"]
