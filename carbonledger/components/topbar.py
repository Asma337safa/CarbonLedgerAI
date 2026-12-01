"""Barre supérieure : fil d'Ariane, alertes réelles, aide et menu utilisateur.

La barre complète la navigation latérale. Elle est rendue dans la zone principale
et fixée en haut de la fenêtre ; le contenu est décalé via CSS pour ne jamais
être recouvert. Aucune donnée n'est inventée : les alertes proviennent des
échéances réelles du plan d'action.
"""

from __future__ import annotations

import html
from datetime import date

import streamlit as st

from carbonledger.auth import SESSION_PAGE, AppContext, logout_user, set_page
from carbonledger.components.sidebar import NAV_ITEMS
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope

PAGE_LABELS: dict[str, str] = {item["key"]: item["label"] for item in NAV_ITEMS}

# Incrémenter cette valeur remonte le popover (nouvelle clé) et le referme,
# y compris après une navigation déclenchée depuis le menu.
MENU_EPOCH = "cl_topbar_menu_epoch"


def _navigate(page_key: str) -> None:
    st.session_state[MENU_EPOCH] = st.session_state.get(MENU_EPOCH, 0) + 1
    set_page(page_key)
    st.rerun()


def render_topbar(ctx: AppContext) -> None:
    current = st.session_state.get(SESSION_PAGE, "dashboard")
    label = PAGE_LABELS.get(current, "Tableau de bord")

    with st.container(key="cl_topbar", horizontal=True, vertical_alignment="center"):
        st.markdown(
            f"""<div class="cl-topbar__crumb">
              <span class="cl-topbar__brand">CarbonLedger AI</span>
              <span class="cl-topbar__sep">›</span>
              <span class="cl-topbar__page">{html.escape(label)}</span>
            </div>""",
            unsafe_allow_html=True,
        )
        # Zones 2 et 3 : les actions (alertes, aide) restent groupées, le profil
        # est repoussé à l'extrémité droite par la mise en page flex de la barre.
        with st.container(key="cl_topbar_right", horizontal=True, vertical_alignment="center"):
            with st.container(key="cl_topbar_actions", horizontal=True, vertical_alignment="center"):
                _render_alerts(ctx)
                _render_help()
            _render_profile(ctx)


# ---------------------------------------------------------------------------
# Alertes : actions en retard du plan d'action (données réelles)
# ---------------------------------------------------------------------------

def _overdue_actions(company_id: int) -> list[tuple[str, date]]:
    today = date.today()
    with session_scope() as session:
        actions = repo.list_actions(session, company_id)
        return [
            (action.description, action.due_date)
            for action in actions
            if action.due_date and action.due_date < today and action.status != "Réalisée"
        ]


def _render_alerts(ctx: AppContext) -> None:
    try:
        overdue = _overdue_actions(ctx.company_id)
    except Exception:  # pragma: no cover - la barre ne doit jamais bloquer la page
        overdue = []

    label = f"Alertes ({len(overdue)})" if overdue else "Alertes"
    with st.popover(
        label,
        icon=":material/notifications_none:",
        type="tertiary",
        width="content",
        key=f"cl_alerts_{st.session_state.get(MENU_EPOCH, 0)}",
    ):
        st.markdown("**Actions en retard**")
        if not overdue:
            st.caption("Aucune action du plan d'action n'est en retard.")
            return
        for description, due_date in overdue[:6]:
            short = description if len(description) <= 80 else f"{description[:79]}…"
            st.markdown(f"- {html.escape(short)} — échéance {due_date:%d/%m/%Y}")
        if len(overdue) > 6:
            st.caption(f"+ {len(overdue) - 6} autre(s) action(s) en retard.")
        if st.button(
            "Ouvrir le plan d'action",
            icon=":material/arrow_forward:",
            type="tertiary",
            width="stretch",
            key="cl_alerts_open",
        ):
            _navigate("action_plan")


# ---------------------------------------------------------------------------
# Aide
# ---------------------------------------------------------------------------

def _render_help() -> None:
    with st.popover(
        "Aide",
        icon=":material/help_outline:",
        type="tertiary",
        width="content",
        key="cl_help",
    ):
        st.markdown("**Guide rapide**")
        st.markdown(
            "- La barre latérale regroupe les modules par usage : pilotage, analyses, suivi, documents.\n"
            "- Les indicateurs financiers et carbone sont calculés en Python ; l'assistant IA ne produit "
            "aucun chiffre.\n"
            "- Les données de démonstration sont isolées dans une entreprise distincte et supprimables "
            "depuis **Paramètres**."
        )
        st.caption("Les formules et conventions de calcul sont documentées dans le fichier docs/FORMULES.md du projet.")


# ---------------------------------------------------------------------------
# Profil utilisateur
# ---------------------------------------------------------------------------

def _initials(full_name: str) -> str:
    return "".join(part[0] for part in full_name.split()[:2]).upper() or "U"


def _render_profile(ctx: AppContext) -> None:
    with st.container(key="cl_profile", horizontal=True, vertical_alignment="center"):
        st.markdown(
            f'<div class="cl-topbar__avatar">{html.escape(_initials(ctx.full_name))}</div>',
            unsafe_allow_html=True,
        )
        with st.popover(
            ctx.full_name,
            type="tertiary",
            width="content",
            key=f"cl_profile_menu_{st.session_state.get(MENU_EPOCH, 0)}",
        ):
            st.markdown(
                f"""<div class="cl-menu-head">
                  <div class="cl-menu-head__avatar">{html.escape(_initials(ctx.full_name))}</div>
                  <div>
                    <div class="cl-menu-head__name">{html.escape(ctx.full_name)}</div>
                    <div class="cl-menu-head__mail">{html.escape(ctx.email)}</div>
                    <div class="cl-menu-head__role">{html.escape(ctx.role)} · {html.escape(ctx.company.name)}</div>
                  </div>
                </div>""",
                unsafe_allow_html=True,
            )
            st.markdown('<div class="cl-menu-divider"></div>', unsafe_allow_html=True)
            if st.button(
                "Mon profil",
                icon=":material/person:",
                type="tertiary",
                width="stretch",
                key="cl_menu_profile",
            ):
                _show_profile(ctx)
            if st.button(
                "Paramètres",
                icon=":material/settings:",
                type="tertiary",
                width="stretch",
                key="cl_menu_settings",
            ):
                _navigate("settings")
            if st.button(
                "Déconnexion",
                icon=":material/logout:",
                type="tertiary",
                width="stretch",
                key="cl_menu_logout",
            ):
                logout_user()
                st.rerun()


@st.dialog("Mon profil", width="small")
def _show_profile(ctx: AppContext) -> None:
    st.markdown(
        f"""<div class="cl-menu-head">
          <div class="cl-menu-head__avatar">{html.escape(_initials(ctx.full_name))}</div>
          <div>
            <div class="cl-menu-head__name">{html.escape(ctx.full_name)}</div>
            <div class="cl-menu-head__mail">{html.escape(ctx.email)}</div>
          </div>
        </div>""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"- **Rôle** : {html.escape(ctx.role)}\n"
        f"- **Entreprise active** : {html.escape(ctx.company.name)}\n"
        f"- **Devise** : {html.escape(ctx.currency)}"
    )
    st.caption(
        "Le nom, l'adresse e-mail et le mot de passe se modifient depuis Paramètres, onglet "
        "« Entreprise et compte »."
    )
    if st.button(
        "Ouvrir les paramètres",
        icon=":material/arrow_forward:",
        type="primary",
        width="stretch",
        key="cl_profile_settings",
    ):
        _navigate("settings")
