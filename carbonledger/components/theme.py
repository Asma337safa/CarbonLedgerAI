"""Composants d'interface partagés : thème, en-têtes, cartes KPI, messages."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from carbonledger.config import ASSETS_DIR, COLORS


def inject_theme() -> None:
    css_path = Path(ASSETS_DIR) / "styles.css"
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    eyebrow_html = f'<div class="cl-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
    st.markdown(
        f"""<div class="cl-page-head">{eyebrow_html}
        <h1>{html.escape(title)}</h1>
        <p>{html.escape(subtitle)}</p></div>""",
        unsafe_allow_html=True,
    )


def section_header(title: str, subtitle: str = "") -> None:
    st.markdown(
        f'<div class="cl-section-title">{html.escape(title)}</div>'
        + (f'<div class="cl-section-sub">{html.escape(subtitle)}</div>' if subtitle else ""),
        unsafe_allow_html=True,
    )


def kpi_card(
    label: str,
    value: str,
    meta: str = "",
    tone: str = "green",
    delta: str | None = None,
    delta_positive: bool = True,
) -> str:
    delta_html = ""
    if delta:
        css = "up" if delta_positive else "down"
        delta_html = f'<div class="cl-kpi__delta cl-kpi__delta--{css}">{html.escape(delta)}</div>'
    return (
        f'<div class="cl-kpi cl-kpi--{tone}">'
        f'<div class="cl-kpi__label">{html.escape(label)}</div>'
        f'<div class="cl-kpi__value">{html.escape(value)}</div>'
        f'<div class="cl-kpi__meta">{html.escape(meta)}</div>'
        f"{delta_html}</div>"
    )


def kpi_row(cards: list[dict], columns: int | None = None) -> None:
    if not cards:
        return
    columns = columns or min(len(cards), 4)
    cols = st.columns(columns, gap="small")
    for index, card in enumerate(cards):
        with cols[index % columns]:
            st.markdown(
                kpi_card(
                    label=card.get("label", ""),
                    value=card.get("value", "—"),
                    meta=card.get("meta", ""),
                    tone=card.get("tone", "green"),
                    delta=card.get("delta"),
                    delta_positive=card.get("delta_positive", True),
                ),
                unsafe_allow_html=True,
            )


def callout(text: str, kind: str = "info", title: str | None = None) -> None:
    allowed = {"info", "success", "warning", "danger", "gold"}
    kind = kind if kind in allowed else "info"
    title_html = f"<strong>{html.escape(title)}</strong> " if title else ""
    st.markdown(
        f'<div class="cl-callout cl-callout--{kind}">{title_html}{text}</div>',
        unsafe_allow_html=True,
    )


def badge(text: str, kind: str = "green") -> str:
    return f'<span class="cl-badge cl-badge--{kind}">{html.escape(text)}</span>'


def demo_banner(is_demo: bool) -> None:
    if not is_demo:
        return
    st.markdown(
        """<div class="cl-demo-banner"><span>🧪</span><span><strong>Données de démonstration.</strong>
        Ce jeu de données est fictif et clairement identifié : il ne doit pas être présenté comme
        un résultat réel. Remplacez-le par vos données dans le module d'analyse.</span></div>""",
        unsafe_allow_html=True,
    )


def empty_state(title: str, description: str, icon: str = "📭") -> None:
    st.markdown(
        f"""<div class="cl-callout cl-callout--info" style="text-align:center;padding:1.6rem;">
        <div style="font-size:1.7rem;margin-bottom:0.4rem;">{icon}</div>
        <strong>{html.escape(title)}</strong><br/>
        <span style="color:#33475b;">{html.escape(description)}</span></div>""",
        unsafe_allow_html=True,
    )


def quality_badge(quality: str | None) -> str:
    mapping = {"Bonne": "green", "Moyenne": "gold", "Faible": "red"}
    return badge(quality or "Non renseignée", mapping.get(quality or "", "grey"))


def status_badge(status: str) -> str:
    mapping = {"Réalisée": "green", "En cours": "gold", "À faire": "navy"}
    return badge(status, mapping.get(status, "grey"))


def password_field(label: str, key: str, help_text: str | None = None) -> str:
    """Champ mot de passe avec bascule œil (afficher / masquer).

    Deux widgets distincts sont utilisés (Streamlit ne permet pas de changer le
    type d'un widget existant) et leurs valeurs sont synchronisées.
    """
    visible_key = f"{key}__visible"
    plain_key = f"{key}__plain"
    toggle_col, input_col = st.columns([1, 3.2])
    with toggle_col:
        show = st.toggle("👁 Afficher", key=visible_key, help="Afficher ou masquer le mot de passe")
    with input_col:
        if show:
            value = st.text_input(
                label, value=st.session_state.get(key, ""), key=plain_key, help=help_text
            )
            st.session_state[key] = value
        else:
            value = st.text_input(
                label, value=st.session_state.get(plain_key, ""), key=key, type="password", help=help_text
            )
    return value


def divider() -> None:
    st.markdown(
        '<hr style="border:none;border-top:1px solid #dde4e3;margin:1.1rem 0;" />',
        unsafe_allow_html=True,
    )


def info_list(items: list[tuple[str, str]]) -> None:
    rows = "".join(
        f'<div style="display:flex;justify-content:space-between;gap:1rem;padding:0.4rem 0;'
        f'border-bottom:1px solid #edf1f0;font-size:0.86rem;">'
        f'<span style="color:#5b6b7c;">{html.escape(label)}</span>'
        f'<span style="font-weight:600;color:{COLORS["navy"]};">{html.escape(value)}</span></div>'
        for label, value in items
    )
    st.markdown(f"<div>{rows}</div>", unsafe_allow_html=True)
