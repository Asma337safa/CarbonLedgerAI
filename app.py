"""CarbonLedger AI — point d'entrée Streamlit.

Lancement : streamlit run app.py
"""

from __future__ import annotations

import importlib
import logging

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="CarbonLedger AI — Finance & carbone",
    page_icon="🌱",
    layout="wide",
    initial_sidebar_state="expanded",
)

from carbonledger.auth import SESSION_PAGE, load_context, pop_flash
from carbonledger.components.sidebar import PAGE_KEYS, render_sidebar
from carbonledger.components.theme import inject_theme
from carbonledger.components.topbar import render_topbar
from carbonledger.database.connection import healthcheck

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger("carbonledger")

inject_theme()

ok, message = healthcheck()
if not ok:
    st.error(
        "La base de données n'est pas accessible. Vérifiez la variable DATABASE_URL ou les droits d'écriture "
        "du répertoire de données."
    )
    st.caption(message)
    st.stop()

context = load_context()

if context is None:
    public = importlib.import_module("carbonledger.views.public")
    public.render()
    st.stop()

render_sidebar(context)
render_topbar(context)

flash = pop_flash()
if flash:
    kind, text = flash
    {"success": st.success, "warning": st.warning, "error": st.error, "info": st.info}.get(kind, st.info)(text)

page = st.session_state.get(SESSION_PAGE, "dashboard")
if page not in PAGE_KEYS:
    page = "dashboard"

try:
    module = importlib.import_module(f"carbonledger.views.{page}")
    module.render(context)
except Exception as exc:  # pragma: no cover - garde-fou d'interface
    logger.exception("Erreur dans le module %s", page)
    st.error(
        "Une erreur inattendue est survenue dans ce module. Vos données enregistrées ne sont pas perdues. "
        "Vous pouvez changer de page ou consulter le détail technique ci-dessous."
    )
    with st.expander("Détail technique"):
        st.exception(exc)
