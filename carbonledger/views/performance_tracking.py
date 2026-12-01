"""Suivi des performances : prévisions, réalisations et écarts."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.components import charts, tables
from carbonledger.components.theme import callout, demo_banner, empty_state, kpi_row, page_header, section_header
from carbonledger.config import PERFORMANCE_INDICATORS, format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ledger_service


def render(ctx: AppContext) -> None:
    page_header(
        "Suivi des performances",
        "Comparez les prévisions et les réalisations mensuelles. Un écart défavorable signifie un coût ou une "
        "émission supérieurs à la prévision, ou une économie inférieure.",
        eyebrow="Pilotage",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        records = repo.list_performance_records(session, ctx.company_id)
        currency = company.currency
        can_edit = ctx.can("manage_performance")
        record_rows = [
            {
                "id": record.id,
                "period": record.period,
                "indicator": record.indicator,
                "unit": record.unit,
                "forecast": record.forecast,
                "actual": record.actual,
                "notes": record.notes,
            }
            for record in records
        ]

    performance = ledger_service.performance_rows(records)
    objectives = ledger_service.objective_progress(records)
    measured = [row for row in performance if row["actual"] is not None]
    unfavorable = [row for row in measured if row["status"] == "Défavorable"]
    favorable = [row for row in measured if row["status"] == "Favorable"]

    kpi_row(
        [
            {"label": "Indicateurs suivis", "value": str(len({row['indicator'] for row in record_rows})),
             "meta": f"{len(record_rows)} enregistrement(s) mensuel(s)"},
            {"label": "Réalisations renseignées", "value": str(len(measured)),
             "meta": f"{len(record_rows) - len(measured)} en attente", "tone": "navy"},
            {"label": "Objectifs atteints",
             "value": f"{format_number(objectives['rate_pct'], 0)} %" if objectives["rate_pct"] is not None else "Non mesuré",
             "meta": f"{objectives['achieved']} / {objectives['measured']} indicateurs mesurés" if objectives["measured"] else "Renseignez les réalisations",
             "tone": "gold"},
            {"label": "Écarts défavorables", "value": str(len(unfavorable)),
             "meta": f"{len(favorable)} favorable(s)", "tone": "danger" if unfavorable else "green"},
        ]
    )

    if not record_rows:
        empty_state(
            "Aucun suivi enregistré",
            "Ajoutez une prévision mensuelle par indicateur, puis renseignez la réalisation pour calculer les écarts.",
            icon="🎯",
        )
        if can_edit:
            _entry_form(ctx, currency)
        return

    # ------------------------------------------------------------------ Charts
    section_header("Prévisions et réalisations", "Les indicateurs monétaires sont exprimés dans la devise de l'entreprise.")
    indicators = sorted({row["indicator"] for row in performance})
    selected_indicator = st.selectbox("Indicateur", indicators, key="perf_chart_indicator")
    series_rows = [row for row in performance if row["indicator"] == selected_indicator]
    if series_rows:
        figure = charts.multi_line_chart(
            [row["period"] for row in series_rows],
            {
                "Prévision": [row["forecast"] or 0 for row in series_rows],
                "Réalisation": [row["actual"] if row["actual"] is not None else None for row in series_rows],
            },
            f"{selected_indicator} — prévision et réalisation",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")
        unit = series_rows[0]["unit"]
        st.caption(
            "Unité : " + ("tCO₂e" if unit == "tCO2e" else currency) +
            ". Les mois sans réalisation apparaissent sans point : aucun chiffre n'est extrapolé."
        )

    # ------------------------------------------------------------------ Table
    section_header("Tableau des écarts", "Écart absolu = réalisation − prévision. Le statut dépend du sens de l'indicateur.")
    col1, col2 = st.columns(2)
    with col1:
        period_filter = st.multiselect("Périodes", sorted({row["period"] for row in performance}), key="perf_period_filter")
    with col2:
        indicator_filter = st.multiselect("Indicateurs", indicators, key="perf_indicator_filter")
    filtered = [
        row for row in performance
        if (not period_filter or row["period"] in period_filter)
        and (not indicator_filter or row["indicator"] in indicator_filter)
    ]
    frame = pd.DataFrame(
        [
            {
                "Période": row["period"],
                "Indicateur": row["indicator"],
                "Unité": "tCO2e" if row["unit"] == "tCO2e" else currency,
                "Prévision": row["forecast"],
                "Réalisation": row["actual"],
                "Écart absolu": row["absolute"],
                "Écart relatif (%)": row["relative_pct"],
                "Statut": row["status"],
            }
            for row in filtered
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Prévision": st.column_config.NumberColumn("Prévision", format="%.2f"),
            "Réalisation": st.column_config.NumberColumn("Réalisation", format="%.2f"),
            "Écart absolu": st.column_config.NumberColumn("Écart absolu", format="%.2f"),
            "Écart relatif (%)": st.column_config.NumberColumn("Écart relatif (%)", format="%.1f"),
        },
    )
    if not frame.empty:
        tables.download_excel(
            "Exporter le suivi (Excel)",
            {"Suivi des performances": frame},
            f"carbonledger_performance_{ctx.company_id}.xlsx",
            key="perf_export",
        )

    if not can_edit:
        callout("Votre rôle ne permet pas de modifier le suivi des performances.", kind="info")
        return

    st.divider()
    _entry_form(ctx, currency)
    _delete_form(ctx, record_rows)


# ---------------------------------------------------------------------------

def _entry_form(ctx: AppContext, currency: str) -> None:
    section_header(
        "Saisir ou mettre à jour une échéance",
        "Une seule ligne est conservée par mois et par indicateur : un nouvel enregistrement remplace l'ancien.",
    )
    labels = {item["name"]: item for item in PERFORMANCE_INDICATORS}
    with st.form("performance_entry"):
        col1, col2 = st.columns(2)
        with col1:
            indicator = st.selectbox("Indicateur", list(labels.keys()))
            period = st.text_input("Période (AAAA-MM) *", value=date.today().strftime("%Y-%m"), max_chars=7)
        with col2:
            forecast = st.number_input("Prévision *", value=0.0, step=100.0, format="%.2f")
            actual_value = st.number_input(
                "Réalisation (laisser 0 si non disponible)", value=0.0, step=100.0, format="%.2f"
            )
        include_actual = st.checkbox("La réalisation est disponible", value=False)
        notes = st.text_area("Commentaire", height=70, placeholder="Cause de l'écart, source de la donnée…")
        st.caption(
            "Unité : " + ("tCO₂e" if labels[indicator]["unit"] == "tCO2e" else currency) +
            ". Pour une économie, une réalisation supérieure à la prévision est favorable ; pour un coût ou une "
            "émission, c'est l'inverse."
        )
        submitted = st.form_submit_button("Enregistrer", type="primary")
    if submitted:
        if not _valid_period(period):
            st.error("La période doit être au format AAAA-MM (exemple : 2026-05).")
            return
        with session_scope() as session:
            repo.upsert_performance_record(
                session, ctx.company_id, period, indicator,
                unit=labels[indicator]["unit"],
                forecast=forecast,
                actual=actual_value if include_actual else None,
                notes=notes.strip() or None,
            )
            repo.log_action(session, "mise à jour du suivi des performances", company_id=ctx.company_id,
                            user_id=ctx.user_id, detail=f"{indicator} — {period}")
        set_flash("success", "Suivi enregistré.")
        st.rerun()


def _delete_form(ctx: AppContext, record_rows: list[dict]) -> None:
    labels = {
        f"{row['period']} — {row['indicator']}": row["id"] for row in record_rows
    }
    selected = st.selectbox("Enregistrement à supprimer", list(labels.keys()), key="perf_delete_select")
    confirm = st.checkbox("Je confirme la suppression de cet enregistrement.", key="perf_delete_confirm")
    if st.button("Supprimer l'enregistrement", disabled=not confirm, key="perf_delete"):
        with session_scope() as session:
            repo.delete_performance_record(session, labels[selected])
            repo.log_action(session, "suppression d'un suivi de performance", company_id=ctx.company_id,
                            user_id=ctx.user_id, detail=selected)
        set_flash("success", "Enregistrement supprimé.")
        st.rerun()


def _valid_period(value: str) -> bool:
    try:
        year, month = value.strip().split("-")
        return len(year) == 4 and 1 <= int(month) <= 12
    except (ValueError, AttributeError):
        return False
