"""Barre latérale : identité, sélection d'entreprise, navigation, utilisateur.

La navigation utilise des boutons Streamlit natifs (et non une maquette HTML) :
chaque entrée reste cliquable, accessible au clavier et reliée au routeur de
l'application. Seul l'habillage visuel est personnalisé.
"""

from __future__ import annotations

import html

import streamlit as st

from carbonledger.auth import AppContext, SESSION_PAGE, logout_user, set_page, switch_company

# Groupes de navigation affichés dans la sidebar. L'ordre fait foi.
NAV_GROUPS: list[dict] = [
    {
        "title": "Pilotage",
        "items": [
            {"key": "dashboard", "label": "Tableau de bord", "icon": "dashboard"},
        ],
    },
    {
        "title": "Entreprise",
        "items": [
            {"key": "company_profile", "label": "Profil de l'entreprise", "icon": "business"},
        ],
    },
    {
        "title": "Analyses",
        "items": [
            {"key": "financial_analysis", "label": "Analyse financière et carbone", "icon": "monitoring"},
            {"key": "investment_comparator", "label": "Comparateur d'investissements", "icon": "balance"},
            {"key": "scenario_simulator", "label": "Simulateur de scénarios", "icon": "science"},
        ],
    },
    {
        "title": "Intelligence",
        "items": [
            {"key": "ai_assistant", "label": "Assistant IA", "icon": "smart_toy"},
        ],
    },
    {
        "title": "Suivi",
        "items": [
            {"key": "action_plan", "label": "Plan d'action", "icon": "checklist"},
            {"key": "performance_tracking", "label": "Suivi des performances", "icon": "insights"},
        ],
    },
    {
        "title": "Documents",
        "items": [
            {"key": "reports", "label": "Rapports et exportations", "icon": "description"},
        ],
    },
    {
        "title": "Configuration",
        "items": [
            {"key": "settings", "label": "Paramètres", "icon": "settings"},
        ],
    },
]

# Liste aplatie conservée pour le routeur et les vérifications de pages.
NAV_ITEMS: list[dict[str, str]] = [item for group in NAV_GROUPS for item in group["items"]]
PAGE_KEYS = {item["key"] for item in NAV_ITEMS}


def render_sidebar(ctx: AppContext) -> None:
    with st.sidebar:
        _render_brand()

        if len(ctx.companies) > 1:
            with st.container(key="cl_company_switch"):
                _render_company_switch(ctx)

        current_key = st.session_state.get(SESSION_PAGE, "dashboard")
        if current_key not in PAGE_KEYS:
            current_key = "dashboard"

        with st.container(key="cl_nav"):
            _render_navigation(current_key)

        _render_user(ctx)


def _render_brand() -> None:
    st.markdown(
        """<div class="cl-brand">
          <div class="cl-brand__mark">C</div>
          <div class="cl-brand__text">
            <div class="cl-brand__name">CarbonLedger <span class="cl-brand__ai">AI</span></div>
            <div class="cl-brand__tag">Finance &amp; carbone</div>
          </div>
        </div>
        <div class="cl-sidebar-divider"></div>""",
        unsafe_allow_html=True,
    )


def _render_company_switch(ctx: AppContext) -> None:
    st.markdown('<div class="cl-nav-group cl-nav-group--company">Entreprise active</div>', unsafe_allow_html=True)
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


def _render_navigation(current_key: str) -> None:
    for group_index, group in enumerate(NAV_GROUPS):
        group_class = "cl-nav-group cl-nav-group--first" if group_index == 0 else "cl-nav-group"
        st.markdown(
            f'<div class="{group_class}">{html.escape(group["title"].upper())}</div>',
            unsafe_allow_html=True,
        )
        for item in group["items"]:
            active = item["key"] == current_key
            clicked = st.button(
                item["label"],
                key=f"cl_nav_{item['key']}",
                icon=f":material/{item['icon']}:",
                type="primary" if active else "tertiary",
                width="stretch",
            )
            if clicked and not active:
                set_page(item["key"])
                st.rerun()


def _render_user(ctx: AppContext) -> None:
    initials = "".join(part[0] for part in ctx.full_name.split()[:2]).upper() or "U"
    st.markdown('<div class="cl-sidebar-divider cl-sidebar-divider--user"></div>', unsafe_allow_html=True)
    st.markdown(
        f"""<div class="cl-user">
          <div class="cl-user__avatar">{html.escape(initials)}</div>
          <div class="cl-user__meta">
            <div class="cl-user__name">{html.escape(ctx.full_name)}</div>
            <div class="cl-user__role"><span class="cl-user__status"></span>{html.escape(ctx.role)}</div>
          </div>
        </div>""",
        unsafe_allow_html=True,
    )
    with st.container(key="cl_logout"):
        if st.button(
            "Se déconnecter",
            key="cl_logout_action",
            icon=":material/logout:",
            type="tertiary",
            width="stretch",
        ):
            logout_user()
            st.rerun()
