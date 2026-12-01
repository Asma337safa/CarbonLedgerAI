"""Barre latérale : identité, sélection d'entreprise, navigation, utilisateur."""

from __future__ import annotations

import html

import streamlit as st

from carbonledger.auth import AppContext, SESSION_PAGE, logout_user, set_page, switch_company

NAV_ITEMS: list[dict[str, str]] = [
    {"key": "dashboard", "label": "Tableau de bord", "icon": "◧"},
    {"key": "company_profile", "label": "Profil de l'entreprise", "icon": "🏢"},
    {"key": "financial_analysis", "label": "Analyse financière et carbone", "icon": "🔎"},
    {"key": "investment_comparator", "label": "Comparateur d'investissements", "icon": "⚖"},
    {"key": "scenario_simulator", "label": "Simulateur de scénarios", "icon": "🧪"},
    {"key": "ai_assistant", "label": "Assistant IA", "icon": "🤖"},
    {"key": "action_plan", "label": "Plan d'action", "icon": "✓"},
    {"key": "performance_tracking", "label": "Suivi des performances", "icon": "🎯"},
    {"key": "reports", "label": "Rapports et exportations", "icon": "📄"},
    {"key": "settings", "label": "Paramètres", "icon": "⚙"},
]

PAGE_KEYS = {item["key"] for item in NAV_ITEMS}


def label_for(key: str) -> str:
    for item in NAV_ITEMS:
        if item["key"] == key:
            return f"{item['icon']}  {item['label']}"
    return f"◧  {NAV_ITEMS[0]['label']}"


def key_for_label(label: str) -> str:
    for item in NAV_ITEMS:
        if label == f"{item['icon']}  {item['label']}":
            return item["key"]
    return "dashboard"


def render_sidebar(ctx: AppContext) -> None:
    with st.sidebar:
        st.markdown(
            """<div class="cl-brand">
              <div class="cl-brand__mark">C</div>
              <div>
                <div class="cl-brand__name">CarbonLedger AI</div>
                <div class="cl-brand__tag">Finance &amp; carbone</div>
              </div>
            </div>""",
            unsafe_allow_html=True,
        )

        if len(ctx.companies) > 1:
            st.markdown('<div class="cl-sidebar-section">Entreprise active</div>', unsafe_allow_html=True)
            ids = [item[0] for item in ctx.companies]

            def _label(company_id: int) -> str:
                for item_id, name, is_demo in ctx.companies:
                    if item_id == company_id:
                        return f"{name} · démo" if is_demo else name
                return str(company_id)

            try:
                index = ids.index(ctx.company_id)
            except ValueError:
                index = 0
            selected = st.selectbox(
                "Entreprise active",
                options=ids,
                index=index,
                format_func=_label,
                label_visibility="collapsed",
                key=f"cl_company_choice_{ctx.user_id}",
            )
            if selected != ctx.company_id:
                switch_company(int(selected))
                st.rerun()

        st.markdown('<div class="cl-sidebar-section">Navigation</div>', unsafe_allow_html=True)

        current_key = st.session_state.get(SESSION_PAGE, "dashboard")
        if current_key not in PAGE_KEYS:
            current_key = "dashboard"
        current_label = label_for(current_key)
        labels = [label_for(item["key"]) for item in NAV_ITEMS]
        if st.session_state.get("cl_nav_user") != ctx.user_id:
            st.session_state["cl_nav_user"] = ctx.user_id
            st.session_state["cl_nav_radio"] = current_label
        if st.session_state.get("cl_nav_radio") not in labels:
            st.session_state["cl_nav_radio"] = current_label

        choice = st.radio("Navigation", labels, key="cl_nav_radio", label_visibility="collapsed")
        new_key = key_for_label(choice)
        if new_key != current_key:
            set_page(new_key)

        st.markdown("<hr/>", unsafe_allow_html=True)
        initials = "".join(part[0] for part in ctx.full_name.split()[:2]).upper() or "U"
        role_html = html.escape(ctx.role)
        st.markdown(
            f"""<div class="cl-user">
              <div class="cl-user__avatar">{html.escape(initials)}</div>
              <div><div class="cl-user__name">{html.escape(ctx.full_name)}</div>
              <div class="cl-user__role">{role_html}</div></div>
            </div>""",
            unsafe_allow_html=True,
        )
        if st.button("Se déconnecter", key="cl_logout", width="stretch"):
            logout_user()
            st.rerun()

        st.markdown(
            '<div style="font-size:0.66rem;color:rgba(234,242,240,0.42);margin-top:0.9rem;line-height:1.5;">'
            "Les résultats sont des estimations calculées à partir de vos données et de facteurs "
            "d'émission documentés. Ils ne constituent pas un avis financier.</div>",
            unsafe_allow_html=True,
        )
