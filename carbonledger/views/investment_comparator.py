"""Comparateur d'investissements : TCO, coûts annualisés et émissions cumulées."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.calculations import financial
from carbonledger.components import charts, tables
from carbonledger.components.theme import callout, empty_state, kpi_row, page_header, section_header
from carbonledger.config import format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ledger_service


def render(ctx: AppContext) -> None:
    page_header(
        "Comparateur d'investissements",
        "Comparez jusqu'à cinq options sur un horizon commun : coût total de possession, coût annualisé, "
        "émissions d'usage et de fabrication. L'application n'impose aucune option « gagnante ».",
        eyebrow="Décision",
    )

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        projects = repo.list_projects(session, ctx.company_id)
        project_data = [
            {
                "id": project.id,
                "name": project.name,
                "description": project.description,
                "years": project.analysis_years,
                "discount_rate": project.discount_rate,
                "options": [
                    {
                        "id": option.id,
                        "name": option.name,
                        "supplier": option.supplier,
                        "purchase_price": option.purchase_price,
                        "lifetime_years": option.lifetime_years,
                        "annual_energy_kwh": option.annual_energy_kwh,
                        "energy_price": option.energy_price,
                        "annual_maintenance": option.annual_maintenance,
                        "annual_operating_other": option.annual_operating_other,
                        "other_costs": option.other_costs,
                        "residual_value": option.residual_value,
                        "emissions_use_kg_per_year": option.emissions_use_kg_per_year,
                        "emissions_manufacturing_kg": option.emissions_manufacturing_kg,
                        "notes": option.notes,
                    }
                    for option in project.options
                ],
            }
            for project in projects
        ]
        can_edit = ctx.can("manage_investments")

    if not project_data:
        empty_state(
            "Aucun investissement analysé",
            "Créez un projet puis ajoutez au moins deux options pour comparer leur coût total de possession et leurs émissions.",
            icon="⚖",
        )
        if can_edit:
            _create_project(ctx)
        return

    project_labels = {f"{item['name']} · {item['years']} ans": item["id"] for item in project_data}
    selected_label = st.selectbox("Projet analysé", list(project_labels.keys()), key="invest_project")
    project = next(item for item in project_data if item["id"] == project_labels[selected_label])
    currency = company.currency

    if can_edit:
        with st.expander("Créer un autre projet", expanded=False):
            _create_project(ctx)

    with st.expander("Paramètres du projet", expanded=False):
        if can_edit:
            with st.form(f"project_settings_{project['id']}"):
                col1, col2 = st.columns(2)
                with col1:
                    name = st.text_input("Nom du projet", value=project["name"])
                    years = st.number_input("Horizon d'analyse (années)", min_value=1, max_value=30, value=int(project["years"]))
                with col2:
                    discount = st.number_input(
                        "Taux d'actualisation annuel (%)", min_value=0.0, max_value=50.0,
                        value=float(project["discount_rate"]), step=0.5,
                    )
                    description = st.text_area("Description", value=project["description"] or "", height=80)
                if st.form_submit_button("Mettre à jour le projet", type="primary"):
                    with session_scope() as session:
                        repo.update_project(
                            session, project["id"],
                            {"name": name, "analysis_years": int(years), "discount_rate": float(discount), "description": description},
                        )
                    set_flash("success", "Projet mis à jour ; les calculs ont été recalculés.")
                    st.rerun()
            if st.button("Supprimer ce projet", key=f"delete_project_{project['id']}"):
                st.session_state[f"confirm_delete_project_{project['id']}"] = True
            if st.session_state.get(f"confirm_delete_project_{project['id']}"):
                callout("La suppression efface aussi les options et les comparaisons associées. Action définitive.", kind="danger")
                if st.checkbox("Je confirme la suppression du projet", key=f"confirm_project_check_{project['id']}"):
                    if st.button("Confirmer la suppression", type="primary", key=f"confirm_project_button_{project['id']}"):
                        with session_scope() as session:
                            repo.delete_project(session, project["id"])
                        st.session_state.pop(f"confirm_delete_project_{project['id']}", None)
                        set_flash("success", "Projet supprimé.")
                        st.rerun()
        else:
            st.write(f"Horizon : **{project['years']} ans** · Actualisation : **{format_number(project['discount_rate'], 1)} %**")
            st.caption(project["description"] or "Aucune description.")

    if not project["options"]:
        empty_state("Projet sans option", "Ajoutez au moins deux options pour lancer la comparaison.", icon="➕")
        if can_edit:
            _add_option_form(ctx, project)
        return

    results = _results(project)
    _summary_kpis(project, results, currency)
    _comparison_table(results, currency)
    _charts(results, currency)
    _synthesis(project, results, currency)
    _roi_section(results, currency)

    st.divider()
    section_header("Gérer les options", "Chaque option est enregistrée dans la base et réutilisée dans les rapports.")
    if not can_edit:
        callout("Votre rôle ne permet pas de modifier les options d'investissement.", kind="info")
        return

    if len(project["options"]) < 5:
        _add_option_form(ctx, project)
    else:
        st.caption("Cinq options sont déjà enregistrées : limite recommandée atteinte. Supprimez une option pour en ajouter une autre.")
    _edit_option_form(ctx, project)


# ---------------------------------------------------------------------------

def _results(project: dict) -> list[financial.OptionResult]:
    inputs = [
        financial.InvestmentInputs(
            name=option["name"],
            purchase_price=option["purchase_price"],
            lifetime_years=option["lifetime_years"],
            annual_energy_kwh=option["annual_energy_kwh"],
            energy_price=option["energy_price"],
            annual_maintenance=option["annual_maintenance"],
            annual_operating_other=option["annual_operating_other"],
            other_costs=option["other_costs"],
            residual_value=option["residual_value"],
            emissions_use_kg_per_year=option["emissions_use_kg_per_year"],
            emissions_manufacturing_kg=option["emissions_manufacturing_kg"],
            supplier=option.get("supplier") or "",
        )
        for option in project["options"]
    ]
    return financial.compare_options(inputs, project["years"], project["discount_rate"])


def _summary_kpis(project: dict, results: list[financial.OptionResult], currency: str) -> None:
    cheapest = min(results, key=lambda result: result.tco_undiscounted)
    lowest_carbon = min(results, key=lambda result: result.emissions_total_kg)
    gap_tco = max(result.tco_undiscounted for result in results) - cheapest.tco_undiscounted
    gap_carbon = max(result.emissions_total_kg for result in results) - lowest_carbon.emissions_total_kg
    kpi_row(
        [
            {"label": "Options comparées", "value": str(len(results)), "meta": f"Horizon {project['years']} ans"},
            {"label": "TCO le plus bas", "value": format_money(cheapest.tco_undiscounted, currency), "meta": cheapest.name, "tone": "navy"},
            {"label": "Écart de TCO", "value": format_money(gap_tco, currency), "meta": "Entre l'option la plus chère et la moins chère", "tone": "gold"},
            {"label": "Écart carbone", "value": f"{format_number(gap_carbon / 1000, 1)} tCO₂e", "meta": f"Option la plus sobre : {lowest_carbon.name}"},
        ]
    )
    if cheapest.name != lowest_carbon.name:
        callout(
            f"Compromis : **{cheapest.name}** a le TCO le plus bas, tandis que **{lowest_carbon.name}** a les émissions "
            "cumulées les plus faibles. Le choix dépend de vos objectifs et de votre capacité d'investissement.",
            kind="gold",
        )
    else:
        callout(
            f"Sur ce périmètre, **{cheapest.name}** combine le TCO et les émissions cumulées les plus faibles. "
            "Vérifiez toutefois les hypothèses et la qualité des données avant de conclure.",
            kind="info",
        )


def _comparison_table(results: list[financial.OptionResult], currency: str) -> None:
    section_header("Tableau comparatif", "TCO non actualisé et actualisé, coûts cumulés et émissions détaillées.")
    frame = pd.DataFrame(
        [
            {
                "Option": result.name,
                "Acquisition": result.acquisition_cost,
                "Exploitation cumulée": result.opex_total,
                "dont énergie": result.energy_cost_per_year * result.years,
                "dont maintenance": result.maintenance_per_year * result.years,
                "Valeur résiduelle": -result.residual_value,
                "TCO": result.tco_undiscounted,
                "TCO actualisé": result.tco_discounted,
                "Coût annuel moyen": result.annualized_undiscounted,
                "Émissions usage (t)": result.emissions_use_total_kg / 1000,
                "Émissions fabrication (t)": result.emissions_manufacturing_kg / 1000,
                "Émissions totales (t)": result.emissions_total_kg / 1000,
                "Remplacements": result.replacements,
            }
            for result in results
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Acquisition": st.column_config.NumberColumn(f"Acquisition ({currency})", format="%.0f"),
            "Exploitation cumulée": st.column_config.NumberColumn(f"Exploitation ({currency})", format="%.0f"),
            "dont énergie": st.column_config.NumberColumn(f"dont énergie ({currency})", format="%.0f"),
            "dont maintenance": st.column_config.NumberColumn(f"dont maintenance ({currency})", format="%.0f"),
            "Valeur résiduelle": st.column_config.NumberColumn(f"Valeur résiduelle ({currency})", format="%.0f"),
            "TCO": st.column_config.NumberColumn(f"TCO ({currency})", format="%.0f"),
            "TCO actualisé": st.column_config.NumberColumn(f"TCO actualisé ({currency})", format="%.0f"),
            "Coût annuel moyen": st.column_config.NumberColumn(f"Coût annuel ({currency})", format="%.0f"),
            "Émissions usage (t)": st.column_config.NumberColumn("Usage (tCO2e)", format="%.2f"),
            "Émissions fabrication (t)": st.column_config.NumberColumn("Fabrication (tCO2e)", format="%.2f"),
            "Émissions totales (t)": st.column_config.NumberColumn("Total (tCO2e)", format="%.2f"),
        },
    )
    st.caption(
        "Le TCO inclut l'acquisition, les autres frais, l'exploitation cumulée et les remplacements, moins la valeur "
        "résiduelle. Les émissions d'usage et de fabrication sont distinguées : le total n'est pas un cycle de vie complet "
        "si la fabrication n'est pas renseignée."
    )


def _charts(results: list[financial.OptionResult], currency: str) -> None:
    section_header("Visualisations", "Les deux dimensions sont présentées séparément pour éviter toute confusion d'unités.")
    col1, col2 = st.columns(2)
    with col1:
        figure = charts.grouped_bar_chart(
            [result.name for result in results],
            {
                "TCO non actualisé": [result.tco_undiscounted for result in results],
                "TCO actualisé": [result.tco_discounted for result in results],
            },
            f"Coût total de possession ({currency})",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")
    with col2:
        figure = charts.grouped_bar_chart(
            [result.name for result in results],
            {
                "Émissions d'usage": [result.emissions_use_total_kg / 1000 for result in results],
                "Émissions de fabrication": [result.emissions_manufacturing_kg / 1000 for result in results],
            },
            "Émissions cumulées sur l'horizon (tCO₂e)",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")
    st.caption("Émissions d'usage : consommation sur l'horizon. Émissions de fabrication : valeur déclarée, non extrapolée.")


def _synthesis(project: dict, results: list[financial.OptionResult], currency: str) -> None:
    section_header("Avantages et inconvénients", "Lecture factuelle des écarts, sans recommandation automatique.")
    min_tco = min(result.tco_undiscounted for result in results)
    min_carbon = min(result.emissions_total_kg for result in results)
    min_acquisition = min(result.acquisition_cost for result in results)
    min_annual = min(result.annualized_undiscounted for result in results)
    max_life = max(option["lifetime_years"] for option in project["options"])
    lowest = min(results, key=lambda result: result.tco_undiscounted)

    for result, option in zip(results, project["options"]):
        advantages: list[str] = []
        disadvantages: list[str] = []
        if abs(result.tco_undiscounted - min_tco) < 1:
            advantages.append("TCO le plus bas sur l'horizon analysé")
        else:
            disadvantages.append(f"Surcoût de TCO de {format_money(result.tco_undiscounted - min_tco, currency)} par rapport à « {lowest.name} »")
        if abs(result.emissions_total_kg - min_carbon) < 1e-6:
            advantages.append("Émissions cumulées les plus faibles")
        else:
            disadvantages.append(
                f"{format_number((result.emissions_total_kg - min_carbon) / 1000, 1)} tCO₂e de plus que l'option la plus sobre"
            )
        if abs(result.acquisition_cost - min_acquisition) < 1:
            advantages.append("Coût d'acquisition le plus faible")
        if abs(result.annualized_undiscounted - min_annual) < 1:
            advantages.append("Coût annuel moyen le plus faible")
        if option["lifetime_years"] == max_life:
            advantages.append(f"Durée de vie la plus longue ({option['lifetime_years']} ans)")
        if result.replacements:
            disadvantages.append(
                f"{result.replacements} remplacement(s) nécessaire(s) sur l'horizon de {project['years']} ans"
            )
        if result.energy_cost_per_year > 0:
            advantages.append(f"Coût énergétique annuel : {format_money(result.energy_cost_per_year, currency)}")
        if option["emissions_manufacturing_kg"] == 0:
            disadvantages.append("Émissions de fabrication non renseignées : le total carbone est incomplet")

        with st.expander(f"{result.name}", expanded=False):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Points favorables**")
                if advantages:
                    for item in advantages:
                        st.markdown(f"- {item}")
                else:
                    st.caption("Aucun avantage distinctif identifié sur les critères calculés.")
            with col2:
                st.markdown("**Points de vigilance**")
                if disadvantages:
                    for item in disadvantages:
                        st.markdown(f"- {item}")
                else:
                    st.caption("Aucun point de vigilance particulier sur les critères calculés.")
            st.caption(
                f"Acquisition {format_money(result.acquisition_cost, currency)} · TCO {format_money(result.tco_undiscounted, currency)} · "
                f"TCO actualisé {format_money(result.tco_discounted, currency)} · Émissions {format_number(result.emissions_total_kg / 1000, 1)} tCO₂e."
            )


def _roi_section(results: list[financial.OptionResult], currency: str) -> None:
    if len(results) < 2:
        return
    section_header(
        "Retour sur investissement par rapport à une option de référence",
        "Calculs conditionnels : le délai de récupération n'est calculé que si le surcoût initial est compensé par des économies annuelles.",
    )
    reference_name = st.selectbox("Option de référence", [result.name for result in results], key="roi_reference")
    reference = next(result for result in results if result.name == reference_name)
    rows = []
    for result in results:
        if result.name == reference.name:
            continue
        delta_tco = reference.tco_undiscounted - result.tco_undiscounted
        extra_investment = result.acquisition_cost - reference.acquisition_cost
        annual_savings = reference.opex_per_year - result.opex_per_year
        payback = financial.simple_payback(extra_investment, annual_savings) if extra_investment > 0 and annual_savings > 0 else None
        roi_value = financial.roi(result.acquisition_cost, delta_tco)
        carbon_gain = reference.emissions_total_kg - result.emissions_total_kg
        abatement = financial.abatement_cost(result.tco_undiscounted - reference.tco_undiscounted, carbon_gain)
        rows.append(
            {
                "Option": result.name,
                "Écart de TCO vs référence": delta_tco,
                "Surcoût initial vs référence": extra_investment,
                "Économie annuelle d'exploitation": annual_savings,
                "Délai de récupération (ans)": payback,
                "ROI sur l'horizon (%)": roi_value,
                "Gain carbone vs référence (t)": carbon_gain / 1000,
                "Coût d'abattement (devise/t)": abatement,
            }
        )
    frame = pd.DataFrame(rows)
    tables.show_table(
        frame,
        column_config={
            "Écart de TCO vs référence": st.column_config.NumberColumn(f"Écart TCO ({currency})", format="%.0f"),
            "Surcoût initial vs référence": st.column_config.NumberColumn(f"Surcoût initial ({currency})", format="%.0f"),
            "Économie annuelle d'exploitation": st.column_config.NumberColumn(f"Économie annuelle ({currency})", format="%.0f"),
            "Délai de récupération (ans)": st.column_config.NumberColumn("Récupération (ans)", format="%.1f"),
            "ROI sur l'horizon (%)": st.column_config.NumberColumn("ROI (%)", format="%.1f"),
            "Gain carbone vs référence (t)": st.column_config.NumberColumn("Gain carbone (tCO2e)", format="%.2f"),
            "Coût d'abattement (devise/t)": st.column_config.NumberColumn(f"Coût d'abattement ({currency}/t)", format="%.0f"),
        },
    )
    st.caption(
        "Un écart de TCO positif signifie que l'option coûte moins cher que la référence sur l'horizon. "
        "Le ROI rapporte cet écart au coût d'acquisition de l'option. Ces indicateurs ne tiennent pas compte du financement "
        "ni de la fiscalité."
    )


def _add_option_form(ctx: AppContext, project: dict) -> None:
    with st.expander("Ajouter une option", expanded=False):
        with st.form(f"add_option_{project['id']}"):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Nom de l'équipement ou de l'option *", placeholder="Ex. Presse servo — fournisseur B")
                supplier = st.text_input("Fournisseur", placeholder="Nom du fournisseur")
                purchase = st.number_input("Prix d'acquisition *", min_value=0.0, step=1000.0, format="%.2f")
                other_costs = st.number_input("Autres frais (installation, mise en service)", min_value=0.0, step=1000.0, format="%.2f")
                lifetime = st.number_input("Durée de vie (années)", min_value=1, max_value=50, value=10)
                residual = st.number_input("Valeur résiduelle en fin d'horizon", min_value=0.0, step=1000.0, format="%.2f")
            with col2:
                energy_kwh = st.number_input("Consommation énergétique annuelle (kWh)", min_value=0.0, step=1000.0, format="%.2f")
                energy_price = st.number_input("Coût de l'énergie (devise / kWh)", min_value=0.0, step=0.01, format="%.4f")
                maintenance = st.number_input("Maintenance annuelle", min_value=0.0, step=1000.0, format="%.2f")
                other_operating = st.number_input("Autres coûts d'exploitation annuels", min_value=0.0, step=1000.0, format="%.2f")
                emissions_use = st.number_input("Émissions d'usage (kgCO2e / an)", min_value=0.0, step=100.0, format="%.2f")
                emissions_manufacturing = st.number_input("Émissions de fabrication (kgCO2e, total)", min_value=0.0, step=100.0, format="%.2f")
            notes = st.text_area("Notes", height=70)
            st.caption(
                "Les émissions d'usage peuvent être obtenues en multipliant la consommation annuelle par le facteur "
                "d'émission de l'énergie (bibliothèque des facteurs). Les émissions de fabrication ne sont pas extrapolées."
            )
            submitted = st.form_submit_button("Ajouter l'option", type="primary")
        if submitted:
            if not name.strip():
                st.error("Le nom de l'option est obligatoire.")
                return
            with session_scope() as session:
                repo.add_option(
                    session, project["id"],
                    {
                        "name": name.strip(),
                        "supplier": supplier.strip() or None,
                        "purchase_price": purchase,
                        "lifetime_years": int(lifetime),
                        "annual_energy_kwh": energy_kwh,
                        "energy_price": energy_price,
                        "annual_maintenance": maintenance,
                        "annual_operating_other": other_operating,
                        "other_costs": other_costs,
                        "residual_value": residual,
                        "emissions_use_kg_per_year": emissions_use,
                        "emissions_manufacturing_kg": emissions_manufacturing,
                        "notes": notes.strip() or None,
                    },
                )
            set_flash("success", "Option ajoutée ; la comparaison est recalculée.")
            st.rerun()


def _edit_option_form(ctx: AppContext, project: dict) -> None:
    if not project["options"]:
        return
    labels = {option["name"]: option["id"] for option in project["options"]}
    selected = st.selectbox("Option à modifier ou supprimer", list(labels.keys()), key=f"edit_option_select_{project['id']}")
    option = next(item for item in project["options"] if item["id"] == labels[selected])
    with st.expander("Modifier l'option sélectionnée", expanded=False):
        with st.form(f"edit_option_{option['id']}"):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Nom", value=option["name"])
                supplier = st.text_input("Fournisseur", value=option["supplier"] or "")
                purchase = st.number_input("Prix d'acquisition", min_value=0.0, value=float(option["purchase_price"]), format="%.2f")
                other_costs = st.number_input("Autres frais", min_value=0.0, value=float(option["other_costs"]), format="%.2f")
                lifetime = st.number_input("Durée de vie (ans)", min_value=1, max_value=50, value=int(option["lifetime_years"]))
                residual = st.number_input("Valeur résiduelle", min_value=0.0, value=float(option["residual_value"]), format="%.2f")
            with col2:
                energy_kwh = st.number_input("Consommation annuelle (kWh)", min_value=0.0, value=float(option["annual_energy_kwh"]), format="%.2f")
                energy_price = st.number_input("Coût énergie (devise/kWh)", min_value=0.0, value=float(option["energy_price"]), format="%.4f")
                maintenance = st.number_input("Maintenance annuelle", min_value=0.0, value=float(option["annual_maintenance"]), format="%.2f")
                other_operating = st.number_input("Autres coûts annuels", min_value=0.0, value=float(option["annual_operating_other"]), format="%.2f")
                emissions_use = st.number_input("Émissions d'usage (kg/an)", min_value=0.0, value=float(option["emissions_use_kg_per_year"]), format="%.2f")
                emissions_manufacturing = st.number_input("Émissions fabrication (kg)", min_value=0.0, value=float(option["emissions_manufacturing_kg"]), format="%.2f")
            notes = st.text_area("Notes", value=option["notes"] or "", height=70)
            if st.form_submit_button("Enregistrer l'option", type="primary"):
                if not name.strip():
                    st.error("Le nom est obligatoire.")
                else:
                    with session_scope() as session:
                        repo.update_option(
                            session, option["id"],
                            {
                                "name": name.strip(), "supplier": supplier.strip() or None,
                                "purchase_price": purchase, "other_costs": other_costs,
                                "lifetime_years": int(lifetime), "residual_value": residual,
                                "annual_energy_kwh": energy_kwh, "energy_price": energy_price,
                                "annual_maintenance": maintenance, "annual_operating_other": other_operating,
                                "emissions_use_kg_per_year": emissions_use,
                                "emissions_manufacturing_kg": emissions_manufacturing,
                                "notes": notes.strip() or None,
                            },
                        )
                    set_flash("success", "Option mise à jour.")
                    st.rerun()
        if st.button("Supprimer cette option", key=f"delete_option_{option['id']}"):
            st.session_state[f"confirm_delete_option_{option['id']}"] = True
        if st.session_state.get(f"confirm_delete_option_{option['id']}"):
            confirm = st.checkbox("Je confirme la suppression de cette option.", key=f"confirm_option_check_{option['id']}")
            if st.button("Confirmer la suppression de l'option", type="primary",
                         disabled=not confirm, key=f"confirm_option_button_{option['id']}"):
                with session_scope() as session:
                    repo.delete_option(session, option["id"])
                st.session_state.pop(f"confirm_delete_option_{option['id']}", None)
                set_flash("success", "Option supprimée.")
                st.rerun()


def _create_project(ctx: AppContext) -> None:
    section_header("Créer un projet d'investissement", "Un projet regroupe plusieurs options comparées sur le même horizon.")
    with st.form("create_project"):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Nom du projet *", placeholder="Ex. Renouvellement de la ligne d'usinage")
            years = st.number_input("Horizon d'analyse (années)", min_value=1, max_value=30, value=5)
        with col2:
            discount = st.number_input("Taux d'actualisation annuel (%)", min_value=0.0, max_value=50.0, value=8.0, step=0.5)
            description = st.text_area("Description", height=80)
        if st.form_submit_button("Créer le projet", type="primary"):
            if not name.strip():
                st.error("Le nom du projet est obligatoire.")
                return
            with session_scope() as session:
                repo.create_project(
                    session, ctx.company_id, name.strip(), analysis_years=int(years),
                    discount_rate=float(discount), description=description.strip() or None,
                )
            set_flash("success", "Projet créé. Ajoutez maintenant les options à comparer.")
            st.rerun()
