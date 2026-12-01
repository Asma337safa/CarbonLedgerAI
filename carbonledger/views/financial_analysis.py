"""Analyse financière et carbone : saisie, import, suivi et synthèse."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from carbonledger.auth import AppContext, set_flash
from carbonledger.calculations import carbon
from carbonledger.components import charts, tables
from carbonledger.components.theme import (
    callout,
    demo_banner,
    empty_state,
    kpi_row,
    page_header,
    section_header,
)
from carbonledger.config import (
    CATEGORY_HELP,
    CURRENCIES,
    EXPENSE_CATEGORIES,
    UNIT_FAMILIES,
    format_money,
    format_number,
)
from carbonledger.database import operations as repo
from carbonledger.database.connection import session_scope
from carbonledger.database.models import EmissionFactor, Operation
from carbonledger.services import import_service, ledger_service


def render(ctx: AppContext) -> None:
    page_header(
        "Analyse financière et carbone",
        "Enregistrez vos dépenses, mesurez leurs émissions avec des facteurs documentés et distinguez clairement "
        "l'approche physique de l'approche monétaire.",
        eyebrow="Analyse",
    )
    demo_banner(ctx.is_demo)

    with session_scope() as session:
        company = repo.get_company(session, ctx.company_id)
        if not company:
            st.error("Entreprise introuvable.")
            return
        factors = repo.list_factors(session, company.id)
        operations = repo.list_operations(session, company.id)

    tabs = st.tabs(["Saisie d'une opération", "Import Excel / CSV", "Opérations enregistrées", "Synthèse carbone"])

    with tabs[0]:
        _entry_tab(ctx, company, factors)
    with tabs[1]:
        _import_tab(ctx, company, factors)
    with tabs[2]:
        _operations_tab(ctx, company, factors, operations)
    with tabs[3]:
        _synthesis_tab(ctx, company, operations)


# ---------------------------------------------------------------------------
# Saisie
# ---------------------------------------------------------------------------

def _entry_tab(ctx: AppContext, company, factors: list[EmissionFactor]) -> None:
    can_edit = ctx.can("edit_operations")
    section_header("Nouvelle opération", "Les champs marqués d'un astérisque sont obligatoires.")
    if not can_edit:
        callout("Votre rôle ne permet pas de saisir des opérations.", kind="info")
        return

    col1, col2 = st.columns([1.5, 1])
    with col1:
        designation = st.text_input(
            "Désignation *", placeholder="Ex. Consommation électrique du site de Casablanca", key="op_designation"
        )
        category = st.selectbox(
            "Catégorie *", EXPENSE_CATEGORIES, key="op_category", help="La catégorie oriente le rapprochement des facteurs."
        )
        st.caption(CATEGORY_HELP.get(category, ""))
        supplier = st.text_input("Fournisseur", placeholder="Nom du fournisseur ou prestataire", key="op_supplier")
        notes = st.text_area("Notes", placeholder="Précisions utiles pour l'audit ou le rapport", height=70, key="op_notes")
    with col2:
        amount = st.number_input(
            "Montant *", min_value=0.0, step=100.0, format="%.2f", key="op_amount"
        )
        currency = st.selectbox(
            "Devise du montant",
            list(CURRENCIES.keys()),
            index=_index(list(CURRENCIES.keys()), company.currency),
            format_func=lambda code: CURRENCIES[code]["label"],
            key="op_currency",
        )
        fx_rate = 1.0
        if currency != company.currency:
            fx_rate = st.number_input(
                f"Taux de conversion : 1 {currency} = ? {company.currency}",
                min_value=0.0001,
                value=1.0,
                step=0.01,
                format="%.4f",
                key="op_fx",
                help="Taux utilisé pour convertir le montant dans la devise de l'entreprise.",
            )
        period = st.date_input("Période *", value=date.today(), format="DD/MM/YYYY", key="op_period")

    st.markdown("##### Estimation carbone")
    method_label = st.radio(
        "Approche de calcul",
        ["Physique — quantité × facteur", "Monétaire — dépense × ratio"],
        horizontal=True,
        key="op_method",
        help="L'approche physique est plus précise. L'approche monétaire est un dépannage lorsque les quantités manquent.",
    )
    method = "physique" if method_label.startswith("Physique") else "monétaire"

    physical_factors = [factor for factor in factors if _factor_family(factor) not in (None, "monétaire")]
    monetary_factors = [
        factor for factor in factors if _factor_family(factor) == "monétaire" and _factor_denominator(factor) == company.currency
    ]
    candidates = physical_factors if method == "physique" else monetary_factors

    if not candidates:
        callout(
            "Aucun facteur compatible n'est disponible pour cette approche et cette devise. "
            "Ajoutez un facteur dans Paramètres → Bibliothèque des facteurs, ou choisissez l'autre approche.",
            kind="warning",
        )

    factor_options: list[EmissionFactor | None] = [None] + candidates
    factor = st.selectbox(
        "Facteur d'émission",
        options=factor_options,
        format_func=lambda item: "Aucun facteur — émissions non calculées"
        if item is None
        else f"{item.name} · {item.value} {item.unit} · qualité {item.quality or 'non renseignée'}",
        key=f"op_factor_{method}",
    )

    quantity = None
    unit = None
    if method == "physique":
        col3, col4 = st.columns([1, 1])
        with col3:
            quantity = st.number_input(
                "Quantité consommée *", min_value=0.0, step=1.0, format="%.2f", key="op_quantity"
            )
        with col4:
            if factor is not None:
                family = _factor_family(factor)
                unit_options = UNIT_FAMILIES.get(family or "", [])
                default_unit = _factor_denominator(factor)
                unit = st.selectbox(
                    "Unité *",
                    unit_options or [default_unit],
                    index=_index(unit_options, default_unit) if unit_options else 0,
                    key=f"op_unit_{factor.id}",
                )
            else:
                unit = st.selectbox("Unité *", ["kWh", "L", "kg", "t", "km", "t.km", "passager.km"], key="op_unit_none")
    else:
        st.caption(
            "L'approche monétaire applique un ratio économique à la dépense. Elle est indicative et moins précise "
            "qu'une mesure physique ; elle sera signalée comme telle dans les rapports."
        )

    # Aperçu du calcul
    preview_payload = {
        "designation": designation or "Aperçu",
        "category": category,
        "amount": amount,
        "currency": currency,
        "fx_rate": fx_rate,
        "quantity": quantity,
        "unit": unit,
        "period": period,
        "supplier": supplier,
        "method": method,
        "notes": notes,
    }
    if factor is not None and (designation or amount):
        try:
            preview = ledger_service.build_operation_payload(
                company,
                factor,
                designation=preview_payload["designation"],
                category=category,
                amount=amount,
                currency=currency,
                fx_rate=fx_rate,
                quantity=quantity,
                unit=unit,
                period=period,
                supplier=supplier,
                method=method,
                notes=notes,
            )
            emissions_kg = preview.get("emissions_kg") or 0.0
            st.markdown(
                f"""<div class="cl-callout cl-callout--success">
                <strong>Aperçu du calcul :</strong> {format_number(emissions_kg, 1)} kgCO₂e
                ({format_number(emissions_kg / 1000, 3)} tCO₂e).<br/>
                Facteur : {factor.name} — {factor.value} {factor.unit}.
                Source : {factor.source or 'non renseignée'}.
                Incertitude : {('± ' + format_number(factor.uncertainty_pct, 0) + ' %') if factor.uncertainty_pct is not None else 'non quantifiée'}.
                </div>""",
                unsafe_allow_html=True,
            )
        except ledger_service.LedgerError as exc:
            st.warning(f"Aperçu indisponible : {exc}")
    elif factor is None:
        callout(
            "Sans facteur d'émission, la dépense sera enregistrée mais n'entrera pas dans le total carbone. "
            "Elle sera signalée comme non couverte.",
            kind="warning",
        )

    if st.button("Enregistrer l'opération", type="primary", key="op_submit"):
        if not designation.strip():
            st.error("La désignation est obligatoire.")
            return
        try:
            with session_scope() as session:
                fresh_company = repo.get_company(session, ctx.company_id)
                fresh_factor = repo.get_factor(session, factor.id) if factor is not None else None
                ledger_service.create_operation(
                    session,
                    fresh_company,
                    fresh_factor,
                    {
                        "designation": designation,
                        "category": category,
                        "amount": amount,
                        "currency": currency,
                        "fx_rate": fx_rate,
                        "quantity": quantity,
                        "unit": unit,
                        "period": period,
                        "supplier": supplier,
                        "method": method,
                        "notes": notes,
                    },
                    ctx.user_id,
                )
                repo.log_action(session, "création d'une opération", company_id=ctx.company_id, user_id=ctx.user_id,
                                detail=designation)
            set_flash("success", "Opération enregistrée et émissions calculées avec le facteur sélectionné.")
            st.rerun()
        except ledger_service.LedgerError as exc:
            st.error(str(exc))


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

def _import_tab(ctx: AppContext, company, factors: list[EmissionFactor]) -> None:
    section_header(
        "Importer un fichier",
        "Colonnes reconnues automatiquement, contrôle des catégories et unités, détection des doublons et aperçu avant validation.",
    )
    if not ctx.can("edit_operations"):
        callout("Votre rôle ne permet pas d'importer des opérations.", kind="info")
        return

    st.download_button(
        "Télécharger le modèle Excel",
        data=import_service.template_excel(),
        file_name="carbonledger_modele_import.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="import_template",
    )
    uploaded = st.file_uploader("Fichier Excel (.xlsx) ou CSV", type=["xlsx", "xls", "csv"], key="import_file")
    if uploaded is None:
        callout(
            "Le fichier doit contenir au minimum : désignation, catégorie, montant et période. "
            "Pour l'approche physique, ajoutez quantité et unité. Le facteur peut être laissé vide : "
            "l'application le rapproche automatiquement lorsque c'est possible.",
            kind="info",
        )
        return

    signature = f"{uploaded.name}-{uploaded.size}"
    try:
        raw = import_service.read_table(uploaded.getvalue(), uploaded.name)
    except Exception as exc:
        st.error(f"Lecture impossible : {exc}")
        return
    if raw.empty:
        st.warning("Le fichier ne contient aucune ligne.")
        return

    st.caption(f"{len(raw)} ligne(s) détectée(s), {len(raw.columns)} colonne(s).")
    with st.expander("Correspondance des colonnes", expanded=True):
        guessed = import_service.guess_mapping(list(raw.columns))
        columns = ["—"] + [str(column) for column in raw.columns]
        mapping: dict[str, str | None] = {}
        col_a, col_b = st.columns(2)
        for index, canonical in enumerate(import_service.CANONICAL_COLUMNS):
            target = col_a if index % 2 == 0 else col_b
            with target:
                guess = guessed.get(canonical)
                default_index = columns.index(str(guess)) if guess is not None and str(guess) in columns else 0
                selected = st.selectbox(
                    import_service.COLUMN_LABELS[canonical],
                    columns,
                    index=default_index,
                    key=f"map_{signature}_{canonical}",
                )
                mapping[canonical] = None if selected == "—" else selected

    include_warnings = st.checkbox(
        "Importer les lignes avec avertissement (facteur manquant, doublon accepté)", value=True, key="import_warnings"
    )
    include_duplicates = st.checkbox("Autoriser les doublons potentiels", value=False, key="import_duplicates")
    require_factor = st.checkbox(
        "Exiger un facteur d'émission pour toutes les lignes", value=False, key="import_require_factor"
    )

    validation_key = f"import_validation_{company.id}"
    editor_key = f"import_editor_{company.id}"

    if st.button("Analyser le fichier", type="primary", key="import_analyze"):
        canonical = import_service.build_canonical(raw, mapping)
        with session_scope() as session:
            existing = ledger_service.operations_as_dicts(repo.list_operations(session, company.id))
        result = import_service.validate_dataframe(
            canonical,
            company,
            factors,
            existing,
            allow_missing_factor=not require_factor,
            include_duplicates=include_duplicates,
        )
        st.session_state[validation_key] = result.frame
        st.session_state[editor_key] = _editor_frame(result.frame)
        st.session_state[f"{validation_key}_summary"] = result.summary

    if validation_key in st.session_state:
        _render_import_preview(ctx, company, factors, validation_key, editor_key, include_warnings, include_duplicates)


def _editor_frame(frame: pd.DataFrame) -> pd.DataFrame:
    columns = ["designation", "categorie", "montant", "devise", "quantite", "unite", "periode", "fournisseur", "facteur", "methode", "notes"]
    editor = frame[columns].copy()
    editor["periode"] = editor["periode"].apply(import_service.parse_date)
    editor["montant"] = editor["montant"].apply(import_service.parse_number)
    editor["quantite"] = editor["quantite"].apply(import_service.parse_number)
    return editor.reset_index(drop=True)


def _render_import_preview(ctx, company, factors, validation_key: str, editor_key: str,
                           include_warnings: bool, include_duplicates: bool) -> None:
    frame = st.session_state[validation_key]
    summary = st.session_state.get(f"{validation_key}_summary", {})
    st.divider()
    kpi_row(
        [
            {"label": "Lignes", "value": str(summary.get("rows", len(frame))), "meta": "Fichier analysé"},
            {"label": "Valides", "value": str(summary.get("valid", 0)), "meta": "Prêtes à importer", "tone": "navy"},
            {"label": "Avertissements", "value": str(summary.get("warnings", 0)), "meta": "Facteur manquant ou doublon", "tone": "gold"},
            {"label": "Erreurs", "value": str(summary.get("errors", 0)), "meta": "À corriger avant import", "tone": "danger"},
        ]
    )
    if summary.get("duplicates"):
        callout(
            f"{summary['duplicates']} doublon(s) potentiel(s) détecté(s) (même désignation, période et montant). "
            "Ils sont exclus par défaut pour éviter un double comptage.",
            kind="warning",
        )
    if summary.get("emissions_kg"):
        st.caption(
            f"Émissions estimées sur les lignes analysées : {format_number(summary['emissions_kg'] / 1000, 2)} tCO₂e "
            "(avant import définitif)."
        )

    with st.expander("Aperçu et correction des données", expanded=True):
        st.caption(
            "Corrigez directement les cellules si nécessaire, puis cliquez sur « Revérifier » avant d'importer. "
            "Les lignes en erreur ne sont jamais importées."
        )
        edited = st.data_editor(
            st.session_state[editor_key],
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            key=f"{editor_key}_widget",
            column_config={
                "designation": st.column_config.TextColumn("Désignation", width="medium"),
                "categorie": st.column_config.SelectboxColumn("Catégorie", options=EXPENSE_CATEGORIES, width="medium"),
                "montant": st.column_config.NumberColumn("Montant", format="%.2f"),
                "devise": st.column_config.TextColumn("Devise", width="small"),
                "quantite": st.column_config.NumberColumn("Quantité", format="%.2f"),
                "unite": st.column_config.TextColumn("Unité", width="small"),
                "periode": st.column_config.DateColumn("Période", format="DD/MM/YYYY"),
                "fournisseur": st.column_config.TextColumn("Fournisseur"),
                "facteur": st.column_config.TextColumn("Facteur (nom ou identifiant)"),
                "methode": st.column_config.SelectboxColumn("Méthode", options=["physique", "monétaire"]),
                "notes": st.column_config.TextColumn("Notes"),
            },
        )
        st.session_state[editor_key] = edited

    col1, col2, col3 = st.columns([1, 1, 2])
    with col1:
        if st.button("Revérifier", key="import_revalidate"):
            with session_scope() as session:
                existing = ledger_service.operations_as_dicts(repo.list_operations(session, company.id))
            result = import_service.validate_dataframe(
                st.session_state[editor_key],
                company,
                factors,
                existing,
                allow_missing_factor=True,
                include_duplicates=include_duplicates,
            )
            st.session_state[validation_key] = result.frame
            st.session_state[editor_key] = _editor_frame(result.frame)
            st.session_state[f"{validation_key}_summary"] = result.summary
            st.rerun()
    with col2:
        if st.button("Importer les lignes valides", type="primary", key="import_confirm"):
            result = import_service.ValidationResult(
                frame=st.session_state[validation_key],
                summary=st.session_state.get(f"{validation_key}_summary", {}),
            )
            try:
                with session_scope() as session:
                    imported, errors = import_service.import_rows(
                        session,
                        company,
                        result,
                        ctx.user_id,
                        include_warnings=include_warnings,
                        include_duplicates=include_duplicates,
                    )
                    repo.log_action(
                        session, "import d'opérations", company_id=company.id, user_id=ctx.user_id,
                        detail=f"{imported} ligne(s) importée(s)",
                    )
            except Exception as exc:
                st.error(f"Import interrompu : {exc}")
                return
            st.session_state.pop(validation_key, None)
            st.session_state.pop(editor_key, None)
            st.session_state.pop(f"{validation_key}_summary", None)
            if errors:
                st.warning(f"{imported} ligne(s) importée(s). {len(errors)} ligne(s) ignorée(s) : " + " | ".join(errors[:3]))
            else:
                set_flash("success", f"{imported} opération(s) importée(s) avec calcul des émissions.")
            st.rerun()

    with st.expander("Contrôle détaillé par ligne"):
        display = frame.copy()
        display["Émissions (kgCO2e)"] = display["_emissions_kg"]
        display["Statut"] = display["_statut"]
        display["Message"] = display["_messages"]
        display = display[["designation", "categorie", "montant", "periode", "unite", "_methode", "Statut", "Émissions (kgCO2e)", "Message"]]
        display.columns = ["Désignation", "Catégorie", "Montant", "Période", "Unité", "Méthode", "Statut", "Émissions (kg)", "Message"]
        st.dataframe(display, width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Opérations
# ---------------------------------------------------------------------------

def _operations_tab(ctx: AppContext, company, factors: list[EmissionFactor], operations: list[Operation]) -> None:
    if not operations:
        empty_state("Aucune opération", "Saisissez une dépense ou importez un fichier pour commencer l'analyse.", icon="🧾")
        return

    section_header("Filtrer et consulter", "Les montants sont affichés en devise de l'entreprise.")
    col1, col2, col3 = st.columns([1, 1, 2])
    periods = [operation.period for operation in operations if operation.period]
    default_start = min(periods) if periods else date.today()
    default_end = max(periods) if periods else date.today()
    with col1:
        start = st.date_input("Du", value=default_start, key="ops_start", format="DD/MM/YYYY")
    with col2:
        end = st.date_input("Au", value=default_end, key="ops_end", format="DD/MM/YYYY")
    with col3:
        categories = st.multiselect("Catégories", EXPENSE_CATEGORIES, key="ops_categories")
    search = st.text_input("Rechercher une désignation ou un fournisseur", key="ops_search")

    filtered = [
        operation for operation in operations
        if operation.period and start <= operation.period <= end
        and (not categories or operation.category in categories)
        and (not search or search.lower() in operation.designation.lower() or search.lower() in (operation.supplier or "").lower())
    ]

    rows = [
        {
            "Date": operation.period.strftime("%d/%m/%Y") if operation.period else "",
            "Désignation": operation.designation,
            "Catégorie": operation.category,
            "Fournisseur": operation.supplier or "",
            "Montant": operation.amount_company,
            "Devise": company.currency,
            "Quantité": operation.quantity,
            "Unité": operation.unit or "",
            "Méthode": operation.method,
            "Facteur": operation.factor_name or "Aucun",
            "Émissions (tCO2e)": (operation.emissions_kg or 0) / 1000 if operation.emissions_kg is not None else None,
        }
        for operation in filtered
    ]
    frame = pd.DataFrame(rows)
    tables.show_table(
        frame,
        column_config={
            "Montant": st.column_config.NumberColumn(f"Montant ({company.currency})", format="%.2f"),
            "Quantité": st.column_config.NumberColumn("Quantité", format="%.2f"),
            "Émissions (tCO2e)": st.column_config.NumberColumn("Émissions (tCO2e)", format="%.3f"),
        },
    )
    total = sum(operation.amount_company or 0 for operation in filtered)
    emissions = sum(operation.emissions_kg or 0 for operation in filtered)
    st.caption(
        f"{len(filtered)} opération(s) · {format_money(total, company.currency)} · "
        f"{format_number(emissions / 1000, 2)} tCO₂e estimées."
    )
    tables.download_excel(
        "Exporter les opérations filtrées (Excel)",
        {"Opérations": frame},
        f"carbonledger_operations_{company.id}.xlsx",
        key="ops_export",
    )

    if not ctx.can("edit_operations"):
        return

    section_header("Modifier ou supprimer", "Toute modification recalcule les émissions avec le facteur choisi.")
    options = {f"{operation.period.strftime('%d/%m/%Y')} — {operation.designation} — {format_money(operation.amount_company, company.currency)}": operation.id for operation in filtered}
    if not options:
        st.caption("Aucune opération dans la sélection.")
        return
    selected_label = st.selectbox("Opération", list(options.keys()), key="ops_selected")
    selected_id = options[selected_label]
    operation = next((item for item in filtered if item.id == selected_id), None)
    if operation is None:
        return

    with st.expander("Modifier l'opération sélectionnée", expanded=False):
        with st.form(f"edit_operation_{operation.id}"):
            col1, col2 = st.columns(2)
            with col1:
                designation = st.text_input("Désignation", value=operation.designation)
                category = st.selectbox("Catégorie", EXPENSE_CATEGORIES, index=_index(EXPENSE_CATEGORIES, operation.category))
                amount = st.number_input("Montant", min_value=0.0, value=float(operation.amount or 0), format="%.2f")
                period = st.date_input("Période", value=operation.period, format="DD/MM/YYYY")
                supplier = st.text_input("Fournisseur", value=operation.supplier or "")
            with col2:
                method = st.selectbox(
                    "Méthode", ["physique", "monétaire"],
                    index=0 if operation.method == "physique" else 1,
                )
                quantity = st.number_input("Quantité", min_value=0.0, value=float(operation.quantity or 0), format="%.2f")
                unit = st.text_input("Unité", value=operation.unit or "")
                factor_choices = [None] + factors
                factor_index = next((index + 1 for index, factor in enumerate(factors) if factor.id == operation.factor_id), 0)
                factor = st.selectbox(
                    "Facteur d'émission", factor_choices, index=factor_index,
                    format_func=lambda item: "Aucun facteur" if item is None else f"{item.name} · {item.unit}",
                )
                notes = st.text_area("Notes", value=operation.notes or "", height=70)
            submitted = st.form_submit_button("Enregistrer les modifications", type="primary")
        if submitted:
            try:
                with session_scope() as session:
                    fresh_company = repo.get_company(session, company.id)
                    fresh_factor = repo.get_factor(session, factor.id) if factor is not None else None
                    payload = ledger_service.build_operation_payload(
                        fresh_company,
                        fresh_factor,
                        designation=designation,
                        category=category,
                        amount=amount,
                        currency=operation.currency,
                        fx_rate=operation.fx_rate,
                        quantity=quantity if method == "physique" else None,
                        unit=unit if method == "physique" else None,
                        period=period,
                        supplier=supplier,
                        method=method,
                        notes=notes,
                    )
                    repo.update_operation(session, operation.id, payload)
                    repo.log_action(session, "modification d'une opération", company_id=company.id, user_id=ctx.user_id,
                                    detail=designation)
                set_flash("success", "Opération mise à jour ; les émissions ont été recalculées.")
                st.rerun()
            except ledger_service.LedgerError as exc:
                st.error(str(exc))

    with st.expander("Supprimer l'opération sélectionnée", expanded=False):
        confirm = st.checkbox("Je confirme la suppression définitive de cette opération.", key=f"delete_confirm_{operation.id}")
        if st.button("Supprimer", type="primary", disabled=not confirm, key=f"delete_op_{operation.id}"):
            with session_scope() as session:
                repo.delete_operation(session, operation.id)
                repo.log_action(session, "suppression d'une opération", company_id=company.id, user_id=ctx.user_id,
                                detail=operation.designation)
            set_flash("success", "Opération supprimée.")
            st.rerun()

    st.divider()
    if st.button("Recalculer toutes les émissions avec les facteurs actuels", key="recalc_ops"):
        with session_scope() as session:
            fresh_company = repo.get_company(session, company.id)
            updated, errors = ledger_service.recalculate_operations(session, fresh_company)
        if errors:
            st.warning(f"{updated} opération(s) recalculée(s). Problèmes : " + " | ".join(errors[:5]))
        else:
            st.success(f"{updated} opération(s) recalculée(s) avec les facteurs actuels.")


# ---------------------------------------------------------------------------
# Synthèse
# ---------------------------------------------------------------------------

def _synthesis_tab(ctx: AppContext, company, operations: list[Operation]) -> None:
    if not operations:
        empty_state("Pas encore de synthèse", "Enregistrez des opérations pour visualiser les répartitions et la qualité des données.", icon="📊")
        return
    rows = ledger_service.operations_as_dicts(operations)
    categories = ledger_service.category_breakdown(rows)
    quality = ledger_service.data_quality(rows)
    monthly = ledger_service.monthly_series(rows)
    uncertainty = carbon.uncertainty_summary(rows)

    kpi_row(
        [
            {"label": "Dépenses analysées", "value": format_money(sum(row["amount_company"] or 0 for row in rows), company.currency), "meta": f"{len(rows)} opérations"},
            {"label": "Émissions estimées", "value": f"{format_number(uncertainty['total_kg'] / 1000, 1)} tCO₂e", "meta": "Somme des lignes calculées"},
            {"label": "Couverture facteurs", "value": f"{format_number(quality['coverage_pct'], 0)} %", "meta": f"{quality['missing_factor']} ligne(s) sans facteur", "tone": "gold"},
            {"label": "Approche physique", "value": f"{format_number(quality['physical_share_pct'], 0)} %", "meta": "des lignes couvertes", "tone": "navy"},
        ]
    )
    if uncertainty["low_kg"] is not None:
        st.caption(
            f"Fourchette d'incertitude cumulée des facteurs documentés : "
            f"{format_number(uncertainty['low_kg'] / 1000, 1)} à {format_number(uncertainty['high_kg'] / 1000, 1)} tCO₂e "
            f"({uncertainty['covered_rows']} ligne(s) couvertes sur {uncertainty['rows']}). Les incertitudes non renseignées ne sont pas quantifiées."
        )

    col1, col2 = st.columns(2)
    with col1:
        figure = charts.bar_chart(
            [category["category"] for category in categories],
            [category["emissions_kg"] / 1000 for category in categories],
            "Émissions par catégorie (tCO₂e)",
            horizontal=True,
            color="#0B5D4F",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")
    with col2:
        figure = charts.bar_chart(
            [category["category"] for category in categories],
            [category["cost"] for category in categories],
            f"Dépenses par catégorie ({company.currency})",
            horizontal=True,
            color="#12263F",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")

    if monthly:
        figure = charts.multi_line_chart(
            [row["month"] for row in monthly],
            {
                "Dépenses (indice base 100)": _index_series([row["cost"] for row in monthly]),
                "Émissions (indice base 100)": _index_series([row["emissions_kg"] for row in monthly]),
            },
            "Évolution comparée des dépenses et des émissions (base 100)",
        )
        if figure:
            st.plotly_chart(figure, width="stretch")

    section_header("Détail par catégorie")
    frame = pd.DataFrame(
        [
            {
                "Catégorie": category["category"],
                "Dépenses": category["cost"],
                "Part dépenses (%)": category["cost"] / sum(item["cost"] for item in categories) * 100 if categories else 0,
                "Émissions (tCO2e)": category["emissions_kg"] / 1000,
                "Part émissions (%)": category["emissions_kg"] / max(uncertainty["total_kg"], 1e-9) * 100,
                "Opérations": category["count"],
            }
            for category in categories
        ]
    )
    tables.show_table(
        frame,
        column_config={
            "Dépenses": st.column_config.NumberColumn(f"Dépenses ({company.currency})", format="%.0f"),
            "Part dépenses (%)": st.column_config.NumberColumn("Part dépenses (%)", format="%.1f"),
            "Émissions (tCO2e)": st.column_config.NumberColumn("Émissions (tCO2e)", format="%.3f"),
            "Part émissions (%)": st.column_config.NumberColumn("Part émissions (%)", format="%.1f"),
        },
    )

    section_header("Traçabilité des facteurs utilisés")
    used = {}
    for row in rows:
        if row.get("factor_name"):
            used.setdefault(
                row["factor_name"],
                {
                    "Facteur": row["factor_name"],
                    "Valeur": row["factor_value"],
                    "Unité": row["factor_unit"],
                    "Source": row["factor_source"],
                    "Incertitude (%)": row["factor_uncertainty_pct"],
                },
            )
    if used:
        st.dataframe(list(used.values()), width="stretch", hide_index=True)
    else:
        st.caption("Aucun facteur utilisé.")
    callout(
        "Une modification de facteur ne réécrit pas automatiquement l'historique : les opérations conservent le "
        "facteur utilisé lors de la saisie. Le bouton de recalcul du module « Opérations enregistrées » permet de "
        "mettre à jour les calculs en connaissance de cause.",
        kind="info",
    )


def _index_series(values: list[float]) -> list[float]:
    if not values:
        return []
    base = next((value for value in values if value), None)
    if not base:
        return [0.0 for _ in values]
    return [value / base * 100 for value in values]


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

def _factor_denominator(factor: EmissionFactor) -> str:
    return factor.unit.split("/", 1)[1].strip() if "/" in factor.unit else ""


def _factor_family(factor: EmissionFactor) -> str | None:
    return carbon.unit_family(_factor_denominator(factor))


def _index(options: list, value) -> int:
    try:
        return options.index(value)
    except ValueError:
        return 0
