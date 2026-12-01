"""Paramètres : entreprise, compte, membres, facteurs, données, audit."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, logout_user, set_flash, set_page, switch_company
from carbonledger.calculations import carbon
from carbonledger.components import tables
from carbonledger.components.theme import (
    callout,
    demo_banner,
    kpi_row,
    page_header,
    quality_badge,
    section_header,
)
from carbonledger.config import (
    ACTION_STATUSES,
    EXPENSE_CATEGORIES,
    ROLE_ADMIN,
    ROLE_DESCRIPTIONS,
    ROLES,
    format_number,
)
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import ai_service, demo_data


def render(ctx: AppContext) -> None:
    page_header(
        "Paramètres",
        "Gérez l'entreprise, votre compte, les membres et leurs rôles, la bibliothèque des facteurs d'émission "
        "et les données de démonstration.",
        eyebrow="Administration",
    )
    demo_banner(ctx.is_demo)

    tabs = st.tabs(
        [
            "Entreprise et compte",
            "Membres et rôles",
            "Facteurs d'émission",
            "Données et démonstration",
            "Journal d'audit",
        ]
    )
    with tabs[0]:
        _company_account(ctx)
    with tabs[1]:
        _members(ctx)
    with tabs[2]:
        _factors(ctx)
    with tabs[3]:
        _data(ctx)
    with tabs[4]:
        _audit(ctx)


# ---------------------------------------------------------------------------
# Entreprise et compte
# ---------------------------------------------------------------------------

def _company_account(ctx: AppContext) -> None:
    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        user = repo.get_user(session, ctx.user_id)
        if not company or not user:
            st.error("Informations introuvables.")
            return
        company_values = {
            "name": company.name,
            "sector": company.sector,
            "country": company.country,
            "currency": company.currency,
            "period_start": company.period_start,
            "period_end": company.period_end,
            "created_at": company.created_at,
        }
        user_values = {"email": user.email, "full_name": user.full_name, "password_hash": user.password_hash}

    section_header("Entreprise active", "Les informations détaillées se modifient dans le profil de l'entreprise.")
    st.markdown(
        f"""
| Élément | Valeur |
|---|---|
| Entreprise | {company_values['name']} |
| Secteur | {company_values['sector'] or 'Non renseigné'} |
| Pays | {company_values['country'] or 'Non renseigné'} |
| Devise | {company_values['currency']} |
| Période | {_date(company_values['period_start'])} → {_date(company_values['period_end'])} |
| Rôle dans cette entreprise | {ctx.role} |
"""
    )
    st.caption(
        "Le changement de devise n'est pas proposé ici : les montants déjà enregistrés ont été convertis avec "
        "les taux saisis. Une modification de devise sans migration fausserait les comparaisons."
    )
    if ctx.can("manage_company"):
        if st.button("Ouvrir le profil de l'entreprise", key="settings_goto_profile"):
            set_page("company_profile")
            st.rerun()
    else:
        callout("Votre rôle ne permet pas de modifier le profil de l'entreprise.", kind="info")

    st.divider()
    section_header("Votre compte", "Le mot de passe est stocké sous forme hachée (PBKDF2-SHA256).")
    st.markdown(f"**{user_values['full_name']}** · {user_values['email']}")
    with st.form("change_password"):
        current = st.text_input("Mot de passe actuel", type="password")
        new = st.text_input("Nouveau mot de passe (8 caractères minimum)", type="password")
        confirm = st.text_input("Confirmer le nouveau mot de passe", type="password")
        submitted = st.form_submit_button("Modifier le mot de passe", type="primary")
    if submitted:
        if not repo.verify_password(current or "", user_values["password_hash"]):
            st.error("Le mot de passe actuel est incorrect.")
        elif len(new or "") < 8:
            st.error("Le nouveau mot de passe doit contenir au moins 8 caractères.")
        elif new != confirm:
            st.error("Les deux mots de passe ne correspondent pas.")
        else:
            with session_scope() as session:
                repo.change_password(session, ctx.user_id, new)
                repo.log_action(session, "modification du mot de passe", company_id=ctx.company_id,
                                user_id=ctx.user_id)
            set_flash("success", "Mot de passe modifié.")
            st.rerun()

    st.divider()
    section_header("Services externes", "Les clés ne sont jamais affichées dans l'interface.")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Assistant IA**")
        if ai_service.is_configured():
            st.success(f"Configuré — modèle {ai_service.model_name()}.")
        else:
            st.warning("Non configuré : mode déterministe local.")
        st.caption("Variables : AI_API_KEY (ou OPENAI_API_KEY), AI_MODEL, AI_BASE_URL.")
    with col2:
        from carbonledger.config import smtp_is_configured

        st.markdown("**Réinitialisation par e-mail**")
        if smtp_is_configured():
            st.success("SMTP configuré.")
        else:
            st.warning("SMTP non configuré : le jeton est affiché localement en développement.")
        st.caption("Variables : SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM.")


# ---------------------------------------------------------------------------
# Membres
# ---------------------------------------------------------------------------

def _members(ctx: AppContext) -> None:
    with session_scope() as session:
        members = repo.list_members(session, ctx.company_id)
        member_rows = [
            {
                "user_id": user.id,
                "name": user.full_name,
                "email": user.email,
                "role": role,
                "active": user.is_active,
                "last_login": user.last_login_at,
            }
            for user, role in members
        ]
    can_manage = ctx.can("manage_users")

    kpi_row(
        [
            {"label": "Membres", "value": str(len(member_rows)), "meta": "Comptes associés à cette entreprise"},
            {"label": "Administrateurs", "value": str(sum(1 for row in member_rows if row["role"] == ROLE_ADMIN)),
             "meta": "Dont vous-même", "tone": "navy"},
            {"label": "Comptes actifs", "value": str(sum(1 for row in member_rows if row["active"])),
             "meta": "Connexion autorisée", "tone": "gold"},
        ]
    )
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Nom": row["name"],
                    "E-mail": row["email"],
                    "Rôle": row["role"],
                    "Actif": "Oui" if row["active"] else "Non",
                    "Dernière connexion": row["last_login"].strftime("%d/%m/%Y %H:%M") if row["last_login"] else "—",
                }
                for row in member_rows
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    section_header("Rôles et permissions", "Chaque rôle donne accès à un périmètre différent.")
    for role in ROLES:
        st.markdown(f"- **{role}** — {ROLE_DESCRIPTIONS[role]}")

    if not can_manage:
        callout("Seul un administrateur peut gérer les membres et les rôles.", kind="info")
        return

    st.divider()
    section_header("Ajouter un membre existant", "Le compte doit déjà exister (inscription préalable).")
    with st.form("add_member"):
        email = st.text_input("Adresse e-mail du compte")
        role = st.selectbox("Rôle à attribuer", ROLES, index=3)
        submitted = st.form_submit_button("Ajouter le membre", type="primary")
    if submitted:
        with session_scope() as session:
            user = repo.get_user_by_email(session, email)
            if not user:
                st.error("Aucun compte ne correspond à cette adresse. La personne doit d'abord créer son compte.")
                return
            repo.add_member(session, ctx.company_id, user.id, role)
            repo.log_action(session, "ajout d'un membre", company_id=ctx.company_id, user_id=ctx.user_id,
                            detail=f"{user.email} — {role}")
        set_flash("success", "Membre ajouté avec le rôle indiqué.")
        st.rerun()

    section_header("Modifier un rôle ou retirer un membre", "Les protections empêchent de supprimer le dernier administrateur.")
    if len(member_rows) <= 1:
        st.caption("Un seul membre : les actions de retrait sont désactivées.")
        return
    labels = {f"{row['name']} — {row['email']}": row for row in member_rows}
    selected = st.selectbox("Membre", list(labels.keys()), key="settings_member_select")
    row = labels[selected]
    col1, col2 = st.columns(2)
    with col1:
        new_role = st.selectbox(
            "Nouveau rôle", ROLES, index=_index(ROLES, row["role"]), key=f"member_role_{row['user_id']}"
        )
        if st.button("Mettre à jour le rôle", key=f"member_role_save_{row['user_id']}"):
            if row["user_id"] == ctx.user_id and row["role"] == ROLE_ADMIN and new_role != ROLE_ADMIN:
                with session_scope() as session:
                    admins = repo.count_company_admins(session, ctx.company_id)
                if admins <= 1:
                    st.error("Impossible de retirer le dernier administrateur de l'entreprise.")
                    return
            with session_scope() as session:
                repo.add_member(session, ctx.company_id, row["user_id"], new_role)
                repo.log_action(session, "modification d'un rôle", company_id=ctx.company_id, user_id=ctx.user_id,
                                detail=f"{row['email']} — {new_role}")
            set_flash("success", "Rôle mis à jour.")
            st.rerun()
    with col2:
        st.write("")
        st.write("")
        confirm = st.checkbox(
            "Je confirme le retrait de ce membre de l'entreprise.", key=f"member_remove_confirm_{row['user_id']}"
        )
        if st.button("Retirer le membre", disabled=not confirm, key=f"member_remove_{row['user_id']}"):
            if row["user_id"] == ctx.user_id:
                st.error("Vous ne pouvez pas retirer votre propre accès depuis cette interface.")
                return
            if row["role"] == ROLE_ADMIN:
                with session_scope() as session:
                    admins = repo.count_company_admins(session, ctx.company_id)
                if admins <= 1:
                    st.error("Impossible de retirer le dernier administrateur.")
                    return
            with session_scope() as session:
                repo.remove_member(session, ctx.company_id, row["user_id"])
                repo.log_action(session, "retrait d'un membre", company_id=ctx.company_id, user_id=ctx.user_id,
                                detail=row["email"])
            set_flash("success", "Membre retiré de l'entreprise.")
            st.rerun()


# ---------------------------------------------------------------------------
# Facteurs
# ---------------------------------------------------------------------------

def _factors(ctx: AppContext) -> None:
    with session_scope() as session:
        factors = repo.list_factors(session, ctx.company_id)
        rows = [
            {
                "id": factor.id,
                "company_id": factor.company_id,
                "category": factor.category,
                "name": factor.name,
                "value": factor.value,
                "unit": factor.unit,
                "source": factor.source,
                "reference_year": factor.reference_year,
                "geography": factor.geography,
                "quality": factor.quality,
                "uncertainty_pct": factor.uncertainty_pct,
                "verification": factor.verification,
                "is_custom": factor.is_custom,
            }
            for factor in factors
        ]
    can_manage = ctx.can("manage_factors")

    callout(
        "La bibliothèque partagée est fournie à titre documentaire : vérifiez chaque valeur dans l'édition en "
        "cours de la source citée avant tout usage réglementaire. Les facteurs monétaires sont moins précis que "
        "les facteurs physiques et sont signalés comme tels.",
        kind="gold",
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        category_filter = st.multiselect("Catégorie", sorted({row["category"] for row in rows}), key="factor_category")
    with col2:
        quality_filter = st.multiselect("Qualité", ["Bonne", "Moyenne", "Faible"], key="factor_quality")
    with col3:
        scope_filter = st.selectbox("Origine", ["Tous", "Bibliothèque partagée", "Facteurs de l'entreprise"], key="factor_scope")
    search = st.text_input("Rechercher un nom ou une source", key="factor_search")

    filtered = [
        row for row in rows
        if (not category_filter or row["category"] in category_filter)
        and (not quality_filter or row["quality"] in quality_filter)
        and (
            scope_filter == "Tous"
            or (scope_filter == "Bibliothèque partagée" and row["company_id"] is None)
            or (scope_filter == "Facteurs de l'entreprise" and row["company_id"] is not None)
        )
        and (
            not search
            or search.lower() in row["name"].lower()
            or search.lower() in (row["source"] or "").lower()
        )
    ]
    frame = pd.DataFrame(
        [
            {
                "Facteur": row["name"],
                "Catégorie": row["category"],
                "Valeur": row["value"],
                "Unité": row["unit"],
                "Source": row["source"],
                "Année": row["reference_year"],
                "Géographie": row["geography"],
                "Qualité": row["quality"],
                "Incertitude (%)": row["uncertainty_pct"],
                "Vérification": row["verification"],
                "Origine": "Entreprise" if row["company_id"] is not None else "Partagée",
            }
            for row in filtered
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Valeur": st.column_config.NumberColumn("Valeur", format="%.4f"),
            "Incertitude (%)": st.column_config.NumberColumn("Incertitude (%)", format="%.0f"),
        },
    )
    st.caption(f"{len(filtered)} facteur(s) affiché(s) sur {len(rows)}. Les facteurs partagés ne sont pas modifiables.")
    tables.download_excel(
        "Exporter la bibliothèque filtrée (Excel)",
        {"Facteurs d'émission": frame},
        "carbonledger_facteurs.xlsx",
        key="factors_export",
    )

    if not can_manage:
        callout("Seul un administrateur ou un responsable environnemental peut ajouter des facteurs.", kind="info")
        return

    st.divider()
    with st.expander("Ajouter un facteur propre à l'entreprise", expanded=False):
        with st.form("add_factor"):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Nom du facteur *", placeholder="Ex. Gazole — flotte propre 2026")
                category = st.selectbox("Catégorie", EXPENSE_CATEGORIES)
                value = st.number_input("Valeur du facteur *", min_value=0.0, step=0.0001, format="%.6f")
                unit = st.text_input(
                    "Unité *", placeholder="kgCO2e/kWh ou kgCO2e/MAD",
                    help="Format kgCO2e/unité. Le dénominateur doit être une unité du référentiel ou la devise de l'entreprise.",
                )
            with col2:
                source = st.text_input("Source *", placeholder="Organisme, publication, édition")
                reference_year = st.number_input("Année de référence", min_value=1990, max_value=2100, value=2025)
                geography = st.text_input("Géographie", placeholder="Maroc, Europe, mondial…")
                quality = st.selectbox("Qualité de la donnée", ["Bonne", "Moyenne", "Faible"], index=1)
                uncertainty = st.number_input("Incertitude (%)", min_value=0.0, max_value=200.0, value=20.0, step=1.0)
            scope = st.text_input("Périmètre", placeholder="Combustion stationnaire, amont, etc.")
            verification = st.text_input("Statut de vérification", value="À vérifier avant usage réglementaire")
            notes = st.text_area("Notes", height=70)
            st.caption(
                "Un facteur monétaire utilise la devise de l'entreprise comme dénominateur. Un facteur physique "
                "utilise une unité du référentiel (kWh, L, kg, t.km, passager.km…)."
            )
            submitted = st.form_submit_button("Ajouter le facteur", type="primary")
        if submitted:
            error = _validate_factor(name, value, unit, source, ctx.currency)
            if error:
                st.error(error)
            else:
                with session_scope() as session:
                    repo.create_factor(
                        session,
                        {
                            "company_id": ctx.company_id,
                            "category": category,
                            "name": name.strip(),
                            "value": float(value),
                            "unit": unit.strip(),
                            "source": source.strip(),
                            "reference_year": int(reference_year),
                            "geography": geography.strip() or None,
                            "scope": scope.strip() or None,
                            "quality": quality,
                            "uncertainty_pct": float(uncertainty),
                            "verification": verification.strip() or None,
                            "notes": notes.strip() or None,
                            "is_custom": True,
                        },
                        ctx.user_id,
                    )
                    repo.log_action(session, "création d'un facteur", company_id=ctx.company_id,
                                    user_id=ctx.user_id, detail=name)
                set_flash("success", "Facteur ajouté à la bibliothèque de l'entreprise.")
                st.rerun()

    custom = [row for row in rows if row["company_id"] is not None]
    if custom:
        _edit_factor(ctx, custom)


def _edit_factor(ctx: AppContext, custom: list[dict]) -> None:
    section_header("Modifier un facteur de l'entreprise", "Chaque modification est historisée.")
    labels = {f"{row['name']} · {row['value']} {row['unit']}": row for row in custom}
    selected = st.selectbox("Facteur", list(labels.keys()), key="factor_edit_select")
    row = labels[selected]
    with st.expander("Modifier le facteur sélectionné", expanded=False):
        with st.form(f"edit_factor_{row['id']}"):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Nom", value=row["name"])
                value = st.number_input("Valeur", min_value=0.0, value=float(row["value"]), format="%.6f")
                unit = st.text_input("Unité", value=row["unit"])
                source = st.text_input("Source", value=row["source"])
            with col2:
                reference_year = st.number_input(
                    "Année de référence", min_value=1990, max_value=2100, value=int(row["reference_year"] or 2025)
                )
                quality = st.selectbox("Qualité", ["Bonne", "Moyenne", "Faible"], index=_index(["Bonne", "Moyenne", "Faible"], row["quality"]))
                uncertainty = st.number_input(
                    "Incertitude (%)", min_value=0.0, max_value=200.0,
                    value=float(row["uncertainty_pct"] or 0.0), step=1.0,
                )
                verification = st.text_input("Vérification", value=row["verification"] or "")
            submitted = st.form_submit_button("Enregistrer", type="primary")
        if submitted:
            error = _validate_factor(name, value, unit, source, ctx.currency)
            if error:
                st.error(error)
            else:
                with session_scope() as session:
                    repo.update_factor(
                        session, row["id"],
                        {
                            "name": name.strip(),
                            "value": float(value),
                            "unit": unit.strip(),
                            "source": source.strip(),
                            "reference_year": int(reference_year),
                            "quality": quality,
                            "uncertainty_pct": float(uncertainty),
                            "verification": verification.strip() or None,
                        },
                        ctx.user_id,
                    )
                    repo.log_action(session, "modification d'un facteur", company_id=ctx.company_id,
                                    user_id=ctx.user_id, detail=name)
                set_flash(
                    "success",
                    "Facteur mis à jour. Les opérations existantes conservent le facteur utilisé lors de la saisie ; "
                    "utilisez le recalcul explicite si nécessaire.",
                )
                st.rerun()
        confirm = st.checkbox("Je confirme la suppression de ce facteur.", key=f"factor_delete_confirm_{row['id']}")
        if st.button("Supprimer le facteur", disabled=not confirm, key=f"factor_delete_{row['id']}"):
            with session_scope() as session:
                repo.delete_factor(session, row["id"], ctx.user_id)
                repo.log_action(session, "suppression d'un facteur", company_id=ctx.company_id,
                                user_id=ctx.user_id, detail=row["name"])
            set_flash("success", "Facteur supprimé. Les opérations associées conservent la valeur historique.")
            st.rerun()

    with st.expander("Historique des modifications", expanded=False):
        with session_scope() as session:
            history = repo.factor_history(session, row["id"], limit=30)
            history_rows = [
                {
                    "Date": change.changed_at.strftime("%d/%m/%Y %H:%M") if change.changed_at else "",
                    "Action": change.action,
                    "Détail": change.summary,
                }
                for change in history
            ]
        if history_rows:
            st.dataframe(pd.DataFrame(history_rows), width="stretch", hide_index=True)
        else:
            st.caption("Aucune modification enregistrée.")


def _validate_factor(name: str, value: float, unit: str, source: str, currency: str) -> str | None:
    if not name.strip():
        return "Le nom du facteur est obligatoire."
    if value <= 0:
        return "La valeur du facteur doit être strictement positive."
    if not unit.strip() or "/" not in unit:
        return "L'unité doit avoir la forme kgCO2e/unité (exemple : kgCO2e/kWh)."
    denominator = unit.split("/", 1)[1].strip()
    if denominator not in carbon.UNIT_FAMILIES.get("monétaire", []) and carbon.unit_family(denominator) is None:
        return f"Dénominateur « {denominator} » non reconnu. Utilisez une unité du référentiel ou une devise."
    if denominator in carbon.UNIT_FAMILIES.get("monétaire", []) and denominator != currency:
        return (
            f"Un facteur monétaire doit être exprimé dans la devise de l'entreprise ({currency}), "
            f"pas en {denominator}."
        )
    if not source.strip():
        return "La source est obligatoire : un facteur sans source ne doit pas être utilisé."
    try:
        carbon.parse_factor_unit(unit.strip())
    except carbon.CarbonCalculationError as exc:
        return str(exc)
    return None


# ---------------------------------------------------------------------------
# Données
# ---------------------------------------------------------------------------

def _data(ctx: AppContext) -> None:
    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        operations = repo.list_operations(session, ctx.company_id)
        actions = repo.list_actions(session, ctx.company_id)
        records = repo.list_performance_records(session, ctx.company_id)
        factors = repo.list_factors(session, ctx.company_id)
        company_name = company.name
        is_demo = company.is_demo

    section_header("Export complet des données", "Un classeur Excel par table, sans mise en forme de rapport.")
    operations_frame = pd.DataFrame(
        [
            {
                "Période": operation.period.isoformat() if operation.period else "",
                "Désignation": operation.designation,
                "Catégorie": operation.category,
                "Fournisseur": operation.supplier or "",
                "Montant": operation.amount,
                "Devise": operation.currency,
                "Montant devise entreprise": operation.amount_company,
                "Quantité": operation.quantity,
                "Unité": operation.unit or "",
                "Méthode": operation.method,
                "Facteur": operation.factor_name or "",
                "Valeur facteur": operation.factor_value,
                "Unité facteur": operation.factor_unit or "",
                "Source facteur": operation.factor_source or "",
                "Émissions (kgCO2e)": operation.emissions_kg,
            }
            for operation in operations
        ]
    )
    actions_frame = pd.DataFrame(
        [
            {
                "Action": action.description,
                "Catégorie": action.category,
                "Priorité": action.priority,
                "Statut": action.status,
                "Coût estimé": action.est_cost,
                "Économie attendue": action.fin_savings,
                "Réduction (kgCO2e)": action.carbon_reduction_kg,
                "Responsable": action.owner or "",
                "Échéance": action.due_date.isoformat() if action.due_date else "",
                "Origine": action.origin or "",
            }
            for action in actions
        ]
    )
    performance_frame = pd.DataFrame(
        [
            {
                "Période": record.period,
                "Indicateur": record.indicator,
                "Unité": record.unit,
                "Prévision": record.forecast,
                "Réalisation": record.actual,
                "Commentaire": record.notes or "",
            }
            for record in records
        ]
    )
    factors_frame = pd.DataFrame(
        [
            {
                "Nom": factor.name,
                "Catégorie": factor.category,
                "Valeur": factor.value,
                "Unité": factor.unit,
                "Source": factor.source,
                "Année": factor.reference_year,
                "Qualité": factor.quality,
                "Incertitude (%)": factor.uncertainty_pct,
            }
            for factor in factors
        ]
    )
    tables.download_excel(
        "Télécharger toutes les données (Excel)",
        {
            "Opérations": operations_frame,
            "Plan d'action": actions_frame,
            "Suivi des performances": performance_frame,
            "Facteurs d'émission": factors_frame,
        },
        f"carbonledger_donnees_completes_{ctx.company_id}.xlsx",
        key="settings_full_export",
    )

    st.divider()
    section_header("Jeu de démonstration", "Une entreprise fictive distincte, clairement identifiée, jamais mélangée aux données réelles.")
    if is_demo:
        callout(
            f"L'entreprise active « {company_name} » est un jeu de démonstration. Sa suppression retire "
            "uniquement cette entreprise fictive et ses données associées.",
            kind="warning",
        )
        confirm = st.checkbox("Je confirme la suppression définitive de l'entreprise de démonstration.", key="delete_demo_confirm")
        if st.button("Supprimer l'entreprise de démonstration", disabled=not confirm, key="delete_demo"):
            remaining = [item for item in ctx.companies if item[0] != ctx.company_id]
            with session_scope() as session:
                fresh = repo.get_company(session, ctx.company_id)
                demo_data.delete_demo_company(session, fresh)
                repo.log_action(session, "suppression du jeu de démonstration", user_id=ctx.user_id)
            if remaining:
                switch_company(remaining[0][0])
                set_flash("success", "Jeu de démonstration supprimé. L'entreprise réelle redevient active.")
                st.rerun()
            else:
                logout_user()
                st.rerun()
    else:
        demo_exists = any(is_demo_flag for _, _, is_demo_flag in ctx.companies)
        st.caption(
            "Le jeu de démonstration crée une entreprise fictive séparée avec des factures, investissements, "
            "actions et suivis. Il est identifié comme tel dans le tableau de bord et les rapports."
        )
        if demo_exists:
            st.info("Un jeu de démonstration est déjà associé à votre compte. Sélectionnez-le dans la barre latérale.")
        elif st.button("Charger le jeu de démonstration", key="settings_load_demo"):
            try:
                with session_scope() as session:
                    demo_company = demo_data.create_demo_company(session, ctx.user_id)
                    demo_id = demo_company.id
                switch_company(demo_id)
                set_flash("info", "Jeu de démonstration chargé. Il reste distinct de vos données réelles.")
                st.rerun()
            except Exception as exc:
                st.error(f"Chargement impossible : {exc}")

    st.divider()
    section_header("Base de données", "Les données sont persistées dans la base configurée, pas seulement en session.")
    from carbonledger.config import database_url

    url = database_url()
    if url.startswith("sqlite"):
        st.caption("Base SQLite locale. Sauvegardez régulièrement le fichier de données.")
    else:
        st.caption("Base distante configurée via DATABASE_URL. Les sauvegardes relèvent de l'hébergeur.")
    st.code(_mask_url(url), language=None)


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------

def _audit(ctx: AppContext) -> None:
    with session_scope() as session:
        logs = repo.list_audit_logs(session, ctx.company_id, limit=200)
        rows = [
            {
                "Date": log.created_at.strftime("%d/%m/%Y %H:%M") if log.created_at else "",
                "Action": log.action,
                "Détail": log.detail or "",
                "Utilisateur": log.user_id or "—",
            }
            for log in logs
        ]
    section_header(
        "Journal d'audit",
        "Trace des actions sensibles : création et modification de données, import, génération de rapports, "
        "gestion des membres et des facteurs.",
    )
    if rows:
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("Aucune action enregistrée pour cette entreprise.")
    st.caption(
        "Le journal est limité aux 200 dernières actions. Il ne remplace pas une journalisation système complète."
    )


# ---------------------------------------------------------------------------

def _date(value) -> str:
    return value.strftime("%d/%m/%Y") if value else "non renseignée"


def _index(options: list, value) -> int:
    try:
        return options.index(value)
    except ValueError:
        return 0


def _mask_url(url: str) -> str:
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        credentials, host = rest.rsplit("@", 1)
        return f"{scheme}://***:***@{host}"
    return url
