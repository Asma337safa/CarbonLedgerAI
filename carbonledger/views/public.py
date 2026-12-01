"""Page publique : présentation, connexion, inscription, réinitialisation."""

from __future__ import annotations

import streamlit as st

from carbonledger.auth import login_user, set_flash
from carbonledger.components.theme import callout, password_field
from carbonledger.config import COMPANY_SIZES, COUNTRIES, CURRENCIES, SECTORS, smtp_is_configured
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.services import mail_service


def render() -> None:
    _hero()
    _features()
    st.markdown("<div style='height:1.2rem'></div>", unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.6, 1])
    with center:
        tabs = st.tabs(["Connexion", "Créer un compte", "Mot de passe oublié"])
        with tabs[0]:
            _login()
        with tabs[1]:
            _signup()
        with tabs[2]:
            _reset()
    st.markdown(
        '<div class="cl-footer-note">CarbonLedger AI — outil d\'aide à la décision. '
        "Les résultats sont des estimations calculées, ni un audit ni un conseil financier.</div>",
        unsafe_allow_html=True,
    )


def _hero() -> None:
    st.markdown(
        """<div class="cl-hero">
          <div class="cl-eyebrow">Finance &amp; performance environnementale</div>
          <h1>Décider avec le coût complet<br/>et l'empreinte carbone.</h1>
          <p>CarbonLedger AI rapproche dépenses, coût total de possession et émissions de gaz à effet de serre
          pour éclairer les décisions d'investissement des PME et des entreprises industrielles.</p>
        </div>""",
        unsafe_allow_html=True,
    )


def _features() -> None:
    columns = st.columns(4, gap="small")
    features = [
        ("🔎", "Analyse financière et carbone", "Saisie, import Excel/CSV, calculs physiques ou monétaires clairement distingués."),
        ("⚖", "Comparateur d'investissements", "TCO, coût annualisé, actualisation et émissions cumulées sur un horizon commun."),
        ("🧪", "Scénarios et plan d'action", "Hypothèses modifiables, écarts suivis, actions priorisées et responsables."),
        ("📄", "Rapports et exports", "PDF professionnel avec sources et limites, export Excel multi-feuilles."),
    ]
    for column, (icon, title, text) in zip(columns, features):
        with column:
            st.markdown(
                f"""<div class="cl-feature"><div class="cl-feature__icon">{icon}</div>
                <h4>{title}</h4><p>{text}</p></div>""",
                unsafe_allow_html=True,
            )


def _login() -> None:
    st.markdown("#### Accéder à votre espace")
    email = st.text_input("Adresse e-mail", key="login_email", placeholder="vous@entreprise.ma")
    password = password_field("Mot de passe", "login_password")
    if st.button("Se connecter", type="primary", width="stretch", key="login_submit"):
        if not email or not password:
            st.error("Renseignez votre adresse e-mail et votre mot de passe.")
            return
        with session_scope() as session:
            user = repo.authenticate(session, email, password)
            if not user:
                st.error("Identifiants incorrects ou compte désactivé.")
                return
            companies = repo.list_companies_for_user(session, user.id)
            if not companies:
                st.error("Aucune entreprise n'est associée à ce compte. Contactez un administrateur.")
                return
            company_id = companies[0][0].id
            user_id = user.id
        login_user(user_id, company_id)
        st.rerun()
    st.caption("Vos mots de passe sont hachés (PBKDF2-SHA256) et ne sont jamais stockés en clair.")


def _signup() -> None:
    st.markdown("#### Créer votre espace entreprise")
    with st.container(border=True):
        full_name = st.text_input("Nom et prénom", key="signup_name")
        company_name = st.text_input("Nom de l'entreprise", key="signup_company")
        email = st.text_input("Adresse e-mail professionnelle", key="signup_email")
        col1, col2 = st.columns(2)
        with col1:
            sector = st.selectbox("Secteur d'activité", SECTORS, key="signup_sector")
        with col2:
            country = st.selectbox("Pays", COUNTRIES, index=0, key="signup_country")
        col3, col4 = st.columns(2)
        with col3:
            currency = st.selectbox(
                "Devise", list(CURRENCIES.keys()),
                format_func=lambda code: CURRENCIES[code]["label"], key="signup_currency",
            )
        with col4:
            size = st.selectbox("Taille", COMPANY_SIZES, index=1, key="signup_size")
        password = password_field("Mot de passe (8 caractères minimum)", "signup_password")
        confirm = password_field("Confirmer le mot de passe", "signup_confirm")
        accepted = st.checkbox(
            "J'accepte que les données saisies soient utilisées pour produire les analyses de l'application.",
            key="signup_terms",
        )
        if st.button("Créer mon espace", type="primary", width="stretch", key="signup_submit"):
            if not full_name.strip() or not company_name.strip() or not email.strip():
                st.error("Renseignez votre nom, le nom de l'entreprise et votre adresse e-mail.")
                return
            if len(password or "") < 8:
                st.error("Le mot de passe doit contenir au moins 8 caractères.")
                return
            if password != confirm:
                st.error("Les deux mots de passe ne correspondent pas.")
                return
            if not accepted:
                st.error("Veuillez accepter l'utilisation des données pour créer le compte.")
                return
            try:
                with session_scope() as session:
                    company = repo.create_company(
                        session, company_name, sector=sector, country=country, currency=currency, size=size
                    )
                    user = repo.create_user(
                        session, email, password, full_name, company=company, role="Administrateur"
                    )
                    user_id, company_id = user.id, company.id
            except ValueError as exc:
                st.error(str(exc))
                return
            login_user(user_id, company_id)
            set_flash("success", "Votre espace est créé. Complétez le profil de l'entreprise pour affiner les analyses.")
            st.rerun()


def _reset() -> None:
    st.markdown("#### Réinitialiser le mot de passe")
    st.caption(
        "Un jeton à usage unique est généré pour 30 minutes. Si l'envoi d'e-mail n'est pas configuré, "
        "le jeton est affiché ci-dessous : ce mode est réservé au développement local."
    )
    email = st.text_input("Adresse e-mail du compte", key="reset_email")
    if st.button("Générer un jeton", key="reset_request"):
        if not email:
            st.error("Renseignez votre adresse e-mail.")
        else:
            with session_scope() as session:
                token = repo.create_reset_token(session, email)
            if token:
                sent = mail_service.send_email(
                    email,
                    "CarbonLedger AI — réinitialisation de votre mot de passe",
                    "Utilisez ce jeton pour réinitialiser votre mot de passe (valable 30 minutes) :\n\n"
                    f"{token}\n\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.",
                )
                st.session_state["reset_token_preview"] = None if sent else token
                st.session_state["reset_email_preview"] = email
                if sent:
                    st.success("Un e-mail a été envoyé si le compte existe.")
                else:
                    st.warning(
                        "SMTP n'est pas configuré : le jeton est affiché localement. "
                        "Configurez SMTP_HOST, SMTP_USER et SMTP_PASSWORD en production."
                    )
            else:
                st.session_state["reset_token_preview"] = None
                st.info("Si un compte actif existe pour cette adresse, un jeton a été généré.")
            if st.session_state.get("reset_token_preview"):
                st.code(st.session_state["reset_token_preview"], language=None)

    st.divider()
    token = st.text_input("Jeton reçu", key="reset_token_input")
    new_password = password_field("Nouveau mot de passe", "reset_new_password")
    confirm = password_field("Confirmer le nouveau mot de passe", "reset_confirm_password")
    if st.button("Réinitialiser", type="primary", key="reset_submit"):
        if len(new_password or "") < 8:
            st.error("Le nouveau mot de passe doit contenir au moins 8 caractères.")
        elif new_password != confirm:
            st.error("Les deux mots de passe ne correspondent pas.")
        elif not token:
            st.error("Saisissez le jeton reçu.")
        else:
            with session_scope() as session:
                ok = repo.consume_reset_token(session, email, token, new_password)
            if ok:
                st.success("Mot de passe réinitialisé. Vous pouvez vous connecter.")
            else:
                st.error("Jeton invalide ou expiré.")
    if not smtp_is_configured():
        callout(
            "La réinitialisation par e-mail nécessite un serveur SMTP. Sans configuration, le jeton n'est "
            "visible que dans cette session locale.",
            kind="info",
        )
