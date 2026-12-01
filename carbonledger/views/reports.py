"""Rapports et exportations : PDF professionnel et classeur Excel multi-feuilles."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.components import tables
from carbonledger.components.theme import callout, demo_banner, kpi_row, page_header, section_header
from carbonledger.config import format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import insights_service, report_service


def render(ctx: AppContext) -> None:
    page_header(
        "Rapports et exportations",
        "Produisez un rapport PDF complet — couverture, sommaire, tableaux, graphiques, sources, incertitudes, "
        "recommandations et plan d'action — ou un classeur Excel multi-feuilles.",
        eyebrow="Restitution",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        context = insights_service.build_context(session, company, ctx.user_id)
        operations = repo.list_operations(session, ctx.company_id)
        reports = repo.list_reports(session, ctx.company_id, limit=20)
        history = [
            {
                "Titre": record.title,
                "Généré le": record.generated_at.strftime("%d/%m/%Y %H:%M") if record.generated_at else "—",
                "Période": (
                    f"{record.period_start.strftime('%d/%m/%Y')} → {record.period_end.strftime('%d/%m/%Y')}"
                    if record.period_start and record.period_end else "—"
                ),
                "Options": ", ".join((record.meta or {}).get("options", [])) or "—",
            }
            for record in reports
        ]
        currency = company.currency
        company_name = company.name
        is_demo = company.is_demo

    if not ctx.can("generate_reports"):
        callout("Votre rôle ne permet pas de générer des rapports. Contactez un administrateur.", kind="info")
        return

    synthesis = context["synthese"]
    quality = context["perimetre"]["qualite_donnees"]
    kpi_row(
        [
            {"label": "Opérations couvertes", "value": str(len(operations)),
             "meta": f"{context['perimetre']['mois_analyses']} mois analysés"},
            {"label": "Émissions estimées", "value": f"{format_number(synthesis['emissions_t'], 1)} tCO₂e",
             "meta": f"Couverture facteurs {format_number(quality['coverage_pct'], 0)} %", "tone": "gold"},
            {"label": "Projets comparés", "value": str(synthesis["projets_investissement"]),
             "meta": f"{synthesis['options_investissement']} options", "tone": "navy"},
            {"label": "Actions du plan", "value": str(synthesis["actions_total"]),
             "meta": f"{synthesis['actions_realisees']} réalisée(s)"},
        ]
    )

    if not operations and not context["investissements"]:
        callout(
            "Le rapport sera généré, mais il ne contiendra pas d'analyse chiffrée tant qu'aucune opération ni "
            "investissement n'est enregistré. Les sections vides seront signalées explicitement.",
            kind="warning",
        )

    section_header("Contenu du rapport", "Le document est généré à partir des données enregistrées, jamais d'exemples.")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(
            """
- Page de couverture avec identité de l'entreprise et date de génération
- Sommaire paginé
- Présentation et périmètre analysé
- Synthèse financière et environnementale
- Indicateurs de pilotage
- Comparaison des investissements (TCO, TCO actualisé, émissions)
- Hypothèses utilisées
- Sources des facteurs d'émission et incertitudes
- Limites et précautions de lecture
- Recommandations et plan d'action
"""
        )
    with col2:
        st.markdown(
            """
**Export Excel** — feuilles séparées :

- Entreprise et synthèse
- Opérations détaillées avec facteur et source
- Facteurs utilisés
- Investissements comparés
- Simulations enregistrées
- Écarts de performance
- Plan d'action
"""
        )

    st.divider()
    section_header("Générer les documents", "La génération peut prendre quelques secondes selon le volume de données.")
    include_operations = st.checkbox(
        "Inclure l'annexe détaillée des opérations dans le PDF (250 lignes maximum)", value=True,
        key="report_include_operations",
    )
    col1, col2 = st.columns([1, 2])
    with col1:
        generate = st.button("Générer le PDF et l'Excel", type="primary", width="stretch", key="report_generate")
    with col2:
        st.caption(
            "Le rapport est un document d'aide à la décision. Il ne remplace ni un audit, ni une vérification "
            "réglementaire, ni un conseil financier."
        )

    if generate:
        try:
            with st.spinner("Construction du rapport et du classeur Excel…"):
                with session_scope() as session:
                    fresh_company = repo.get_company(session, ctx.company_id)
                    bundle = report_service.build_bundle(session, fresh_company)
                    pdf_bytes = report_service.render_pdf(bundle, include_operations=include_operations)
                    excel_bytes = report_service.export_excel(bundle)
                    repo.create_report_record(
                        session,
                        ctx.company_id,
                        bundle["report_title"],
                        fresh_company.period_start,
                        fresh_company.period_end,
                        ctx.user_id,
                        {
                            "options": [
                                "annexe des opérations" if include_operations else "sans annexe",
                                "PDF",
                                "Excel",
                            ],
                            "operations": len(bundle["operations"]),
                            "pdf_bytes": len(pdf_bytes),
                            "excel_bytes": len(excel_bytes),
                        },
                    )
                    repo.log_action(session, "génération d'un rapport", company_id=ctx.company_id,
                                    user_id=ctx.user_id)
            st.session_state["report_pdf"] = pdf_bytes
            st.session_state["report_excel"] = excel_bytes
            st.session_state["report_generated_at"] = datetime.now().strftime("%d/%m/%Y à %H:%M")
            set_flash("success", "Rapport PDF et classeur Excel générés.")
            st.rerun()
        except Exception as exc:
            st.error(
                "La génération a échoué. Aucun document partiel n'est proposé au téléchargement. "
                "Vérifiez les données puis réessayez."
            )
            with st.expander("Détail technique"):
                st.exception(exc)

    if st.session_state.get("report_pdf"):
        section_header("Documents disponibles", "Ils correspondent à l'état des données au moment de la génération.")
        st.caption(f"Généré le {st.session_state.get('report_generated_at', '—')}.")
        col1, col2 = st.columns(2)
        stamp = datetime.now().strftime("%Y%m%d")
        safe_name = "".join(character if character.isalnum() else "_" for character in company_name)[:40]
        with col1:
            st.download_button(
                "Télécharger le rapport PDF",
                data=st.session_state["report_pdf"],
                file_name=f"carbonledger_rapport_{safe_name}_{stamp}.pdf",
                mime="application/pdf",
                type="primary",
                width="stretch",
                key="report_pdf_download",
            )
        with col2:
            st.download_button(
                "Télécharger le classeur Excel",
                data=st.session_state["report_excel"],
                file_name=f"carbonledger_donnees_{safe_name}_{stamp}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
                key="report_excel_download",
            )
        st.caption(
            "Si les données changent après la génération, régénérez les documents : les fichiers déjà téléchargés "
            "ne sont pas mis à jour automatiquement."
        )

    st.divider()
    section_header("Sources, incertitudes et limites", "Ces éléments figurent aussi dans le rapport PDF.")
    if context["facteurs_utilises"]:
        frame = pd.DataFrame(
            [
                {
                    "Facteur": factor["nom"],
                    "Valeur": factor["valeur"],
                    "Unité": factor["unite"],
                    "Source": factor["source"],
                    "Incertitude (%)": factor["incertitude_pct"],
                }
                for factor in context["facteurs_utilises"]
            ]
        )
        tables.show_table(
            frame,
            column_config={
                "Valeur": st.column_config.NumberColumn("Valeur", format="%.4f"),
                "Incertitude (%)": st.column_config.NumberColumn("Incertitude (%)", format="%.0f"),
            },
        )
        st.caption(
            "Les valeurs doivent être vérifiées dans l'édition en cours de la source citée avant tout usage "
            "réglementaire. Les facteurs de qualité « Faible » sont des ordres de grandeur."
        )
    else:
        st.caption("Aucun facteur d'émission n'a encore été utilisé.")
    for limitation in context["limites"]:
        st.markdown(f"- {limitation}")

    section_header("Historique des générations", "Traçabilité des rapports produits pour cette entreprise.")
    if history:
        st.dataframe(pd.DataFrame(history), width="stretch", hide_index=True)
    else:
        st.caption("Aucun rapport généré pour le moment.")
