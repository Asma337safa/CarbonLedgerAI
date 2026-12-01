"""Assistant IA : interprétation des résultats calculés, sans invention de données."""

from __future__ import annotations

import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.components.theme import (
    callout,
    demo_banner,
    kpi_row,
    page_header,
    section_header,
)
from carbonledger.config import format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ai_service, insights_service


def render(ctx: AppContext) -> None:
    page_header(
        "Assistant IA",
        "Posez vos questions sur les résultats calculés. L'assistant ne calcule rien lui-même : il explique "
        "les chiffres produits par les moteurs financier et carbone.",
        eyebrow="Analyse assistée",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        context = insights_service.build_context(session, company, ctx.user_id)
        messages = repo.list_chat_messages(session, ctx.company_id, ctx.user_id, limit=40)
        history = [{"role": message.role, "content": message.content} for message in messages]
        currency = company.currency

    if not ctx.can("use_ai"):
        callout(
            "Votre rôle ne permet pas d'utiliser l'assistant. Vous pouvez consulter les modules d'analyse, "
            "les rapports et le plan d'action.",
            kind="info",
        )
        return

    synthesis = context["synthese"]
    kpi_row(
        [
            {"label": "Dépenses analysées", "value": format_money(synthesis["depenses_totales"], currency),
             "meta": f"{context['perimetre']['mois_analyses']} mois"},
            {"label": "Émissions estimées", "value": f"{format_number(synthesis['emissions_t'], 1)} tCO₂e",
             "meta": "Facteurs documentés", "tone": "gold"},
            {"label": "Économies potentielles", "value": format_money(synthesis["economies_potentielles"], currency),
             "meta": "Estimations du plan d'action", "tone": "navy"},
            {"label": "Couverture des facteurs",
             "value": f"{format_number(context['perimetre']['qualite_donnees']['coverage_pct'], 0)} %",
             "meta": f"{context['perimetre']['qualite_donnees']['missing_factor']} ligne(s) sans facteur"},
        ]
    )

    callout(
        "L'assistant reçoit un contexte déjà calculé et ne doit ni inventer de chiffres, ni citer de sources "
        "externes, ni effectuer de calcul. Les réponses distinguent les faits calculés, les hypothèses et les "
        "recommandations. Vérifiez toujours les valeurs dans les modules concernés.",
        kind="info",
    )

    if ai_service.is_configured():
        st.caption(
            f"Modèle configuré : {ai_service.model_name()} · point d'accès {ai_service.base_url()}. "
            "La clé API n'est jamais affichée ni transmise à l'interface."
        )
    else:
        callout(
            "Aucune clé API de modèle de langage n'est configurée. L'assistant fonctionne en mode déterministe : "
            "il met en forme les valeurs calculées sans génération de texte par IA. Pour activer le mode IA, "
            "renseignez AI_API_KEY, AI_MODEL et AI_BASE_URL (voir README).",
            kind="gold",
        )

    with st.expander("Contexte analytique transmis à l'assistant", expanded=False):
        st.caption(
            "Ce contexte est construit à partir de la base de données. Il ne contient aucune donnée personnelle "
            "au-delà du nom de l'entreprise et des agrégats financiers et carbone."
        )
        st.json(
            {
                "entreprise": context["entreprise"],
                "perimetre": context["perimetre"],
                "synthese": context["synthese"],
                "categories": context["categories"][:6],
                "investissements": context["investissements"],
                "facteurs_utilises": context["facteurs_utilises"],
                "limites": context["limites"],
            },
            expanded=False,
        )

    warning = st.session_state.pop("ai_last_warning", None)
    if warning:
        callout(warning, kind="warning")
    unverified = st.session_state.pop("ai_unverified", None)
    if unverified:
        callout(
            "Contrôle de cohérence : certains nombres de la réponse n'ont pas été retrouvés tels quels dans le "
            "contexte calculé (" + ", ".join(unverified) + "). Vérifiez-les dans les modules concernés avant usage.",
            kind="warning",
        )

    # ------------------------------------------------------------------ Chat
    section_header("Conversation", "Les messages sont enregistrés pour cette entreprise et cet utilisateur.")
    if not messages:
        st.caption(
            "Aucun message pour le moment. Utilisez une question suggérée ou saisissez votre propre question."
        )

    for message in messages:
        role = "assistant" if message.role == "assistant" else "user"
        with st.chat_message(role):
            st.markdown(message.content)
            if message.mode:
                st.caption("Mode : " + ("modèle de langage" if message.mode == "llm" else "synthèse déterministe"))

    suggestions = insights_service.suggested_questions(context)
    if suggestions:
        st.markdown("**Questions suggérées**")
        columns = st.columns(2)
        for index, question in enumerate(suggestions):
            with columns[index % 2]:
                if st.button(question, key=f"ai_suggestion_{index}", width="stretch"):
                    _submit(ctx, question, context, history)
                    st.rerun()

    question = st.chat_input("Posez votre question sur les coûts, les émissions, les investissements ou les écarts…")
    if question:
        _submit(ctx, question, context, history)
        st.rerun()

    if messages:
        st.divider()
        col1, col2 = st.columns([1, 3])
        with col1:
            confirm = st.checkbox("Confirmer l'effacement", key="ai_clear_confirm")
            if st.button("Effacer la conversation", disabled=not confirm, key="ai_clear"):
                with session_scope() as session:
                    repo.clear_chat_messages(session, ctx.company_id, ctx.user_id)
                    repo.log_action(
                        session, "effacement de la conversation assistant", company_id=ctx.company_id,
                        user_id=ctx.user_id,
                    )
                set_flash("success", "Conversation effacée.")
                st.rerun()
        with col2:
            st.caption(
                "L'historique est conservé en base pour la traçabilité. Vous pouvez l'effacer à tout moment ; "
                "cela ne supprime aucune donnée financière ou carbone."
            )


def _submit(ctx: AppContext, question: str, context: dict, history: list[dict]) -> None:
    with session_scope() as session:
        repo.add_chat_message(session, ctx.company_id, ctx.user_id, "user", question)
    result = ai_service.ask(question, context, history)
    with session_scope() as session:
        repo.add_chat_message(
            session, ctx.company_id, ctx.user_id, "assistant", result["answer"], mode=result.get("mode")
        )
        repo.log_action(
            session, "question à l'assistant", company_id=ctx.company_id, user_id=ctx.user_id,
            detail=question[:400],
        )
    if result.get("warning"):
        st.session_state["ai_last_warning"] = result["warning"]
    if result.get("unverified_numbers"):
        st.session_state["ai_unverified"] = result["unverified_numbers"]
    else:
        st.session_state.pop("ai_unverified", None)
