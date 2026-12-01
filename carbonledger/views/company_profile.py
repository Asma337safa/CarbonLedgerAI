"""Profil de l'entreprise : informations réutilisées par tous les modules."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.components.theme import callout, demo_banner, page_header, section_header
from carbonledger.config import COMPANY_SIZES, COUNTRIES, CURRENCIES, DATA_DIR, SECTORS
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope


def render(ctx: AppContext) -> None:
    page_header(
        "Profil de l'entreprise",
        "Ces informations structurent les analyses : devise, période de référence et objectifs sont réutilisés "
        "dans le tableau de bord, les rapports et l'assistant.",
        eyebrow="Référentiel",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        operations_count = len(repo.list_operations(session, company.id))
        members = repo.list_members(session, company.id)
        can_edit = ctx.can("manage_company")
        values = {
            "name": company.name,
            "sector": company.sector,
            "country": company.country,
            "currency": company.currency,
            "size": company.size,
            "main_activity": company.main_activity,
            "period_start": company.period_start,
            "period_end": company.period_end,
            "financial_goal": company.financial_goal,
            "environmental_goal": company.environmental_goal,
            "logo_path": company.logo_path,
            "created_at": company.created_at,
            "is_demo": company.is_demo,
        }

    if values["is_demo"]:
        callout(
            "Cette entreprise est un jeu de démonstration. Les données sont fictives et identifiées comme telles "
            "dans le tableau de bord et les rapports.",
            kind="gold",
        )

    with st.form("company_profile_form"):
        st.markdown("#### Identité")
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Nom de l'entreprise *", value=values["name"] or "", disabled=not can_edit)
            sector = st.selectbox(
                "Secteur d'activité",
                SECTORS,
                index=_index(SECTORS, values["sector"]),
                disabled=not can_edit,
            )
            country = st.selectbox(
                "Pays", COUNTRIES, index=_index(COUNTRIES, values["country"]), disabled=not can_edit
            )
        with col2:
            currency_codes = list(CURRENCIES.keys())
            currency = st.selectbox(
                "Devise de référence",
                currency_codes,
                index=_index(currency_codes, values["currency"]),
                format_func=lambda code: CURRENCIES[code]["label"],
                disabled=not can_edit,
                help="Les montants sont convertis dans cette devise. Les opérations existantes conservent leur taux saisi.",
            )
            size = st.selectbox(
                "Taille de l'entreprise",
                COMPANY_SIZES,
                index=_index(COMPANY_SIZES, values["size"]),
                disabled=not can_edit,
            )
        main_activity = st.text_area(
            "Activité principale",
            value=values["main_activity"] or "",
            height=90,
            disabled=not can_edit,
            placeholder="Décrivez l'activité, les produits ou services et les principaux sites.",
        )

        st.markdown("#### Période d'analyse")
        col3, col4 = st.columns(2)
        with col3:
            period_start = st.date_input(
                "Début de la période",
                value=values["period_start"] or date(date.today().year, 1, 1),
                disabled=not can_edit,
                format="DD/MM/YYYY",
            )
        with col4:
            period_end = st.date_input(
                "Fin de la période",
                value=values["period_end"] or date(date.today().year, 12, 31),
                disabled=not can_edit,
                format="DD/MM/YYYY",
            )
        st.caption("La période sert à annualiser les dépenses et les émissions dans les analyses et les scénarios.")

        st.markdown("#### Objectifs")
        col5, col6 = st.columns(2)
        with col5:
            financial_goal = st.text_area(
                "Objectif financier",
                value=values["financial_goal"] or "",
                height=100,
                disabled=not can_edit,
                placeholder="Ex. réduire le TCO de 8 % sur cinq ans.",
            )
        with col6:
            environmental_goal = st.text_area(
                "Objectif environnemental",
                value=values["environmental_goal"] or "",
                height=100,
                disabled=not can_edit,
                placeholder="Ex. réduire les émissions de 12 % d'ici 2027.",
            )

        st.markdown("#### Logo (optionnel)")
        logo = st.file_uploader(
            "Logo de l'entreprise (PNG ou JPG, 2 Mo maximum)",
            type=["png", "jpg", "jpeg"],
            disabled=not can_edit,
        )

        submitted = st.form_submit_button(
            "Enregistrer le profil" if can_edit else "Lecture seule",
            type="primary",
            disabled=not can_edit,
        )

    if not can_edit:
        callout(
            "Votre rôle ne permet pas de modifier le profil. Contactez un administrateur de l'entreprise.",
            kind="info",
        )

    if submitted:
        if not name.strip():
            st.error("Le nom de l'entreprise est obligatoire.")
        elif period_start and period_end and period_end < period_start:
            st.error("La fin de la période doit être postérieure au début.")
        else:
            logo_path = values["logo_path"]
            if logo is not None:
                if logo.size > 2 * 1024 * 1024:
                    st.error("Le logo dépasse 2 Mo.")
                    return
                directory = Path(DATA_DIR) / "logos"
                directory.mkdir(parents=True, exist_ok=True)
                suffix = Path(logo.name).suffix.lower() or ".png"
                target = directory / f"company_{ctx.company_id}{suffix}"
                target.write_bytes(logo.getbuffer())
                logo_path = str(target)
            with session_scope() as session:
                repo.update_company(
                    session,
                    ctx.company_id,
                    {
                        "name": name.strip(),
                        "sector": sector,
                        "country": country,
                        "currency": currency,
                        "size": size,
                        "main_activity": main_activity.strip() or None,
                        "period_start": period_start,
                        "period_end": period_end,
                        "financial_goal": financial_goal.strip() or None,
                        "environmental_goal": environmental_goal.strip() or None,
                        "logo_path": logo_path,
                    },
                )
                repo.log_action(
                    session, "mise à jour du profil entreprise", company_id=ctx.company_id, user_id=ctx.user_id
                )
            set_flash("success", "Profil enregistré. Les autres modules utilisent désormais ces informations.")
            st.rerun()

    # ------------------------------------------------------------------ Recap
    section_header("Informations de référence", "Vue de contrôle des paramètres actifs.")
    left, right = st.columns([1.2, 1])
    with left:
        st.markdown(
            f"""
| Élément | Valeur |
|---|---|
| Entreprise | {values['name']} |
| Devise | {values['currency']} |
| Période | {_date_label(values['period_start'])} → {_date_label(values['period_end'])} |
| Opérations enregistrées | {operations_count} |
| Membres | {len(members)} |
| Créée le | {values['created_at'].strftime('%d/%m/%Y') if values['created_at'] else '—'} |
"""
        )
    with right:
        if values["logo_path"] and Path(values["logo_path"]).exists():
            st.image(values["logo_path"], width=180, caption="Logo de l'entreprise")
        else:
            st.caption("Aucun logo enregistré. Il peut être ajouté ci-dessus (optionnel).")

    section_header("Membres de l'entreprise", "Les rôles déterminent les modules et actions autorisés.")
    if members:
        st.dataframe(
            [
                {
                    "Nom": user.full_name,
                    "E-mail": user.email,
                    "Rôle": role,
                    "Actif": "Oui" if user.is_active else "Non",
                    "Dernière connexion": user.last_login_at.strftime("%d/%m/%Y %H:%M") if user.last_login_at else "—",
                }
                for user, role in members
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("Aucun membre enregistré.")
    st.caption("La gestion des invitations et des rôles est disponible dans le module Paramètres.")


def _index(options: list, value) -> int:
    try:
        return options.index(value)
    except ValueError:
        return 0


def _date_label(value) -> str:
    return value.strftime("%d/%m/%Y") if value else "non renseignée"
