"""Plan d'action : actions priorisées, responsables, échéances et suivi."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.components import charts, tables
from carbonledger.components.theme import callout, demo_banner, empty_state, kpi_row, page_header, section_header
from carbonledger.config import (
    ACTION_PRIORITIES,
    ACTION_STATUSES,
    EXPENSE_CATEGORIES,
    format_money,
    format_number,
)
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import insights_service


def render(ctx: AppContext) -> None:
    page_header(
        "Plan d'action",
        "Transformez les constats en actions affectées : coût estimé, économie attendue, réduction carbone, "
        "responsable et échéance. Les estimations ne sont pas des résultats garantis.",
        eyebrow="Exécution",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        actions = repo.list_actions(session, ctx.company_id)
        context = insights_service.build_context(session, company, ctx.user_id)
        currency = company.currency
        action_rows = [
            {
                "id": action.id,
                "description": action.description,
                "category": action.category,
                "priority": action.priority,
                "status": action.status,
                "est_cost": action.est_cost,
                "fin_savings": action.fin_savings,
                "carbon_reduction_kg": action.carbon_reduction_kg,
                "owner": action.owner,
                "due_date": action.due_date,
                "origin": action.origin,
                "notes": action.notes if hasattr(action, "notes") else None,
            }
            for action in actions
        ]
        can_edit = ctx.can("manage_actions")

    if not action_rows:
        empty_state(
            "Plan d'action vide",
            "Ajoutez une action manuellement ou partez d'une suggestion fondée sur vos postes de dépenses et "
            "d'émissions. Chaque suggestion indique explicitement son hypothèse.",
            icon="✓",
        )
        if can_edit:
            _add_form(ctx, currency)
            _suggestions(ctx, context, currency, existing=[])
        return

    pending = [row for row in action_rows if row["status"] != "Réalisée"]
    done = [row for row in action_rows if row["status"] == "Réalisée"]
    kpi_row(
        [
            {"label": "Actions au total", "value": str(len(action_rows)),
             "meta": f"{len(done)} réalisée(s) · {len(pending)} en cours ou à faire"},
            {"label": "Économies attendues", "value": format_money(sum(row["fin_savings"] or 0 for row in pending), currency),
             "meta": "Actions non réalisées — estimations", "tone": "gold"},
            {"label": "Réduction carbone attendue",
             "value": f"{format_number(sum(row['carbon_reduction_kg'] or 0 for row in pending) / 1000, 1)} tCO₂e",
             "meta": "Actions non réalisées — estimations", "tone": "navy"},
            {"label": "Coût de mise en œuvre", "value": format_money(sum(row["est_cost"] or 0 for row in pending), currency),
             "meta": "Budget estimé des actions restantes"},
        ]
    )

    completion = len(done) / len(action_rows) * 100 if action_rows else 0
    st.progress(min(1.0, completion / 100), text=f"Avancement : {format_number(completion, 0)} % des actions réalisées")

    # ------------------------------------------------------------------ Filtres
    section_header("Actions enregistrées", "Filtrez par statut, priorité ou catégorie.")
    col1, col2, col3 = st.columns(3)
    with col1:
        status_filter = st.multiselect("Statut", ACTION_STATUSES, key="actions_status_filter")
    with col2:
        priority_filter = st.multiselect("Priorité", ACTION_PRIORITIES, key="actions_priority_filter")
    with col3:
        category_filter = st.multiselect("Catégorie", EXPENSE_CATEGORIES, key="actions_category_filter")

    filtered = [
        row for row in action_rows
        if (not status_filter or row["status"] in status_filter)
        and (not priority_filter or row["priority"] in priority_filter)
        and (not category_filter or row["category"] in category_filter)
    ]

    if filtered:
        frame = pd.DataFrame(
            [
                {
                    "Action": row["description"],
                    "Catégorie": row["category"],
                    "Priorité": row["priority"],
                    "Statut": row["status"],
                    "Coût estimé": row["est_cost"],
                    "Économie attendue": row["fin_savings"],
                    "Réduction (tCO2e)": (row["carbon_reduction_kg"] or 0) / 1000,
                    "Responsable": row["owner"] or "Non affecté",
                    "Échéance": row["due_date"].strftime("%d/%m/%Y") if row["due_date"] else "—",
                    "Origine": row["origin"] or "Saisie manuelle",
                }
                for row in filtered
            ]
        )
        tables.show_table(
            frame,
            column_config={
                "Coût estimé": st.column_config.NumberColumn(f"Coût ({currency})", format="%.0f"),
                "Économie attendue": st.column_config.NumberColumn(f"Économie ({currency})", format="%.0f"),
                "Réduction (tCO2e)": st.column_config.NumberColumn("Réduction (tCO2e)", format="%.2f"),
            },
        )
        tables.download_excel(
            "Exporter le plan d'action (Excel)",
            {"Plan d'action": frame},
            f"carbonledger_plan_action_{ctx.company_id}.xlsx",
            key="actions_export",
        )
    else:
        st.caption("Aucune action ne correspond aux filtres.")

    col1, col2 = st.columns(2)
    with col1:
        if filtered:
            priority_counts = {priority: sum(1 for row in filtered if row["priority"] == priority) for priority in ACTION_PRIORITIES}
            figure = charts.bar_chart(
                list(priority_counts.keys()),
                [priority_counts[key] for key in priority_counts],
                "Actions par priorité",
                color="#0B5D4F",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")
    with col2:
        if filtered:
            status_counts = {status: sum(1 for row in filtered if row["status"] == status) for status in ACTION_STATUSES}
            figure = charts.bar_chart(
                list(status_counts.keys()),
                [status_counts[key] for key in status_counts],
                "Actions par statut",
                color="#D9A441",
            )
            if figure:
                st.plotly_chart(figure, width="stretch")

    if not can_edit:
        callout("Votre rôle ne permet pas de modifier le plan d'action.", kind="info")
        return

    st.divider()
    _add_form(ctx, currency)
    _suggestions(ctx, context, currency, existing=action_rows)
    _edit_form(ctx, action_rows, currency)


# ---------------------------------------------------------------------------

def _add_form(ctx: AppContext, currency: str) -> None:
    with st.expander("Ajouter une action", expanded=False):
        with st.form("add_action"):
            description = st.text_area(
                "Description de l'action *", height=80,
                placeholder="Ex. Remplacer les luminaires par des LED dans l'atelier principal.",
            )
            col1, col2 = st.columns(2)
            with col1:
                category = st.selectbox("Catégorie", EXPENSE_CATEGORIES)
                priority = st.selectbox("Priorité", ACTION_PRIORITIES, index=1)
                status = st.selectbox("Statut", ACTION_STATUSES)
                owner = st.text_input("Responsable", placeholder="Nom ou fonction")
            with col2:
                est_cost = st.number_input(f"Coût estimé ({currency})", min_value=0.0, step=1000.0, format="%.2f")
                fin_savings = st.number_input(f"Économie annuelle attendue ({currency})", min_value=0.0, step=1000.0, format="%.2f")
                reduction_t = st.number_input("Réduction carbone attendue (tCO2e)", min_value=0.0, step=0.5, format="%.2f")
                due_date = st.date_input("Échéance", value=date.today() + timedelta(days=90), format="DD/MM/YYYY")
            st.caption(
                "Les économies et réductions sont des estimations à valider. Elles ne sont pas garanties et "
                "n'entrent pas automatiquement dans les résultats financiers réalisés."
            )
            submitted = st.form_submit_button("Ajouter l'action", type="primary")
        if submitted:
            if not description.strip():
                st.error("La description est obligatoire.")
                return
            with session_scope() as session:
                repo.create_action(
                    session, ctx.company_id,
                    {
                        "description": description.strip(),
                        "category": category,
                        "priority": priority,
                        "status": status,
                        "est_cost": est_cost,
                        "fin_savings": fin_savings,
                        "carbon_reduction_kg": reduction_t * 1000,
                        "owner": owner.strip() or None,
                        "due_date": due_date,
                        "origin": "Saisie manuelle",
                    },
                )
                repo.log_action(session, "création d'une action", company_id=ctx.company_id, user_id=ctx.user_id,
                                detail=description[:200])
            set_flash("success", "Action ajoutée au plan.")
            st.rerun()


def _suggestions(ctx: AppContext, context: dict, currency: str, existing: list[dict]) -> None:
    suggestions = insights_service.suggest_actions(context)
    known = {row["description"].strip().lower() for row in existing}
    suggestions = [item for item in suggestions if item["description"].strip().lower() not in known]
    if not suggestions:
        return
    with st.expander("Suggestions fondées sur vos postes (hypothèse explicite)", expanded=False):
        callout(
            "Ces suggestions sont générées à partir des postes réels de l'entreprise. Chaque proposition applique "
            "une hypothèse de travail de -5 % sur la dépense et les émissions du poste, à valider et ajuster avant "
            "mise en œuvre. Elles ne constituent pas un engagement de résultat.",
            kind="gold",
        )
        for index, suggestion in enumerate(suggestions):
            with st.container(border=True):
                col1, col2 = st.columns([2.2, 1])
                with col1:
                    st.markdown(f"**{suggestion['description']}**")
                    st.caption(
                        f"Catégorie : {suggestion['category']} · Priorité proposée : {suggestion['priority']} · "
                        f"Économie estimée : {format_money(suggestion['fin_savings'], currency)} · "
                        f"Réduction estimée : {format_number(suggestion['carbon_reduction_kg'] / 1000, 1)} tCO₂e"
                    )
                    st.caption(suggestion["hypothesis"])
                with col2:
                    if st.button("Ajouter au plan", key=f"add_suggestion_{index}", width="stretch"):
                        with session_scope() as session:
                            repo.create_action(
                                session, ctx.company_id,
                                {
                                    "description": suggestion["description"],
                                    "category": suggestion["category"],
                                    "priority": suggestion["priority"],
                                    "status": "À faire",
                                    "est_cost": suggestion["est_cost"],
                                    "fin_savings": suggestion["fin_savings"],
                                    "carbon_reduction_kg": suggestion["carbon_reduction_kg"],
                                    "owner": None,
                                    "due_date": None,
                                    "origin": suggestion["origin"],
                                },
                            )
                        set_flash(
                            "success",
                            "Suggestion ajoutée. Ajustez les montants et l'hypothèse avant de la valider.",
                        )
                        st.rerun()


def _edit_form(ctx: AppContext, action_rows: list[dict], currency: str) -> None:
    labels = {
        f"{row['description'][:70]} — {row['priority']} — {row['status']}": row["id"] for row in action_rows
    }
    selected = st.selectbox("Action à modifier ou supprimer", list(labels.keys()), key="action_edit_select")
    row = next(item for item in action_rows if item["id"] == labels[selected])
    with st.expander("Modifier l'action sélectionnée", expanded=False):
        with st.form(f"edit_action_{row['id']}"):
            description = st.text_area("Description", value=row["description"], height=80)
            col1, col2 = st.columns(2)
            with col1:
                category = st.selectbox(
                    "Catégorie", EXPENSE_CATEGORIES,
                    index=_index(EXPENSE_CATEGORIES, row["category"]),
                )
                priority = st.selectbox(
                    "Priorité", ACTION_PRIORITIES, index=_index(ACTION_PRIORITIES, row["priority"])
                )
                status = st.selectbox("Statut", ACTION_STATUSES, index=_index(ACTION_STATUSES, row["status"]))
                owner = st.text_input("Responsable", value=row["owner"] or "")
            with col2:
                est_cost = st.number_input(
                    f"Coût estimé ({currency})", min_value=0.0, value=float(row["est_cost"] or 0), format="%.2f"
                )
                fin_savings = st.number_input(
                    f"Économie annuelle attendue ({currency})", min_value=0.0,
                    value=float(row["fin_savings"] or 0), format="%.2f",
                )
                reduction_t = st.number_input(
                    "Réduction carbone attendue (tCO2e)", min_value=0.0,
                    value=float((row["carbon_reduction_kg"] or 0) / 1000), format="%.2f",
                )
                due_date = st.date_input(
                    "Échéance", value=row["due_date"] or date.today(), format="DD/MM/YYYY"
                )
            submitted = st.form_submit_button("Enregistrer les modifications", type="primary")
        if submitted:
            if not description.strip():
                st.error("La description est obligatoire.")
                return
            with session_scope() as session:
                repo.update_action(
                    session, row["id"],
                    {
                        "description": description.strip(),
                        "category": category,
                        "priority": priority,
                        "status": status,
                        "owner": owner.strip() or None,
                        "est_cost": est_cost,
                        "fin_savings": fin_savings,
                        "carbon_reduction_kg": reduction_t * 1000,
                        "due_date": due_date,
                    },
                )
                repo.log_action(session, "modification d'une action", company_id=ctx.company_id,
                                user_id=ctx.user_id, detail=description[:200])
            set_flash("success", "Action mise à jour.")
            st.rerun()

        confirm = st.checkbox("Je confirme la suppression définitive de cette action.", key=f"action_delete_confirm_{row['id']}")
        if st.button("Supprimer l'action", disabled=not confirm, key=f"action_delete_{row['id']}"):
            with session_scope() as session:
                repo.delete_action(session, row["id"])
                repo.log_action(session, "suppression d'une action", company_id=ctx.company_id,
                                user_id=ctx.user_id, detail=row["description"][:200])
            set_flash("success", "Action supprimée.")
            st.rerun()


def _index(options: list, value) -> int:
    try:
        return options.index(value)
    except ValueError:
        return 0
