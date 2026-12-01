"""Contexte applicatif et gestion de session Streamlit.

La session ne stocke que des identifiants ; les données sont rechargées depuis
la base à chaque exécution. Aucune donnée métier ne dépend uniquement de
`st.session_state`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import streamlit as st

from carbonledger.config import ROLE_PERMISSIONS, ROLE_STANDARD
from carbonledger.database import operations as repo
from carbonledger.database.connection import init_db, session_scope
from carbonledger.database.models import Company

SESSION_USER = "cl_user_id"
SESSION_COMPANY = "cl_company_id"
SESSION_PAGE = "cl_page"
SESSION_FLASH = "cl_flash"


@dataclass
class AppContext:
    user_id: int
    full_name: str
    email: str
    company_id: int
    company: Company
    role: str
    companies: list[tuple[int, str, bool]] = field(default_factory=list)

    def can(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, ROLE_PERMISSIONS[ROLE_STANDARD])

    @property
    def currency(self) -> str:
        return self.company.currency or "MAD"

    @property
    def is_demo(self) -> bool:
        return bool(self.company.is_demo)


def set_flash(kind: str, message: str) -> None:
    st.session_state[SESSION_FLASH] = (kind, message)


def pop_flash() -> tuple[str, str] | None:
    return st.session_state.pop(SESSION_FLASH, None)


def login_user(user_id: int, company_id: int) -> None:
    st.session_state[SESSION_USER] = user_id
    st.session_state[SESSION_COMPANY] = company_id
    st.session_state.pop(SESSION_PAGE, None)


def logout_user() -> None:
    for key in (SESSION_USER, SESSION_COMPANY, SESSION_PAGE, SESSION_FLASH):
        st.session_state.pop(key, None)
    for key in list(st.session_state.keys()):
        if key.startswith("cl_chat_"):
            st.session_state.pop(key, None)


def load_context() -> AppContext | None:
    user_id = st.session_state.get(SESSION_USER)
    if not user_id:
        return None
    init_db()
    with session_scope() as session:
        user = repo.get_user(session, int(user_id))
        if not user or not user.is_active:
            logout_user()
            return None
        companies = repo.list_companies_for_user(session, user.id)
        if not companies:
            return None
        company_id = st.session_state.get(SESSION_COMPANY)
        selected = next((item for item in companies if item[0].id == company_id), None)
        if selected is None:
            selected = companies[0]
            st.session_state[SESSION_COMPANY] = selected[0].id
        company, role = selected
        return AppContext(
            user_id=user.id,
            full_name=user.full_name,
            email=user.email,
            company_id=company.id,
            company=company,
            role=role,
            companies=[(item.id, item.name, bool(item.is_demo)) for item, _ in companies],
        )


def switch_company(company_id: int) -> None:
    st.session_state[SESSION_COMPANY] = int(company_id)
    for key in list(st.session_state.keys()):
        if key.startswith("cl_chat_"):
            st.session_state.pop(key, None)


def set_page(page_key: str) -> None:
    st.session_state[SESSION_PAGE] = page_key
