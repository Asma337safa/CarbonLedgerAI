"""Import de fichiers Excel / CSV avec contrôle qualité.

Le service ne valide pas seulement la forme : il rapproche chaque ligne d'un
facteur d'émission documenté, calcule les émissions avec le moteur carbone et
signale doublons, unités incohérentes et valeurs manquantes. L'import définitif
est une action explicite de l'utilisateur.
"""

from __future__ import annotations

import re
import unicodedata
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO

import pandas as pd
from sqlalchemy.orm import Session

from carbonledger.calculations import carbon
from carbonledger.config import EXPENSE_CATEGORIES, UNIT_FAMILIES, UNIT_TO_REFERENCE
from carbonledger.database import operations as repo
from carbonledger.database.models import Company, EmissionFactor
from carbonledger.services import ledger_service

CANONICAL_COLUMNS = [
    "designation",
    "categorie",
    "montant",
    "devise",
    "quantite",
    "unite",
    "periode",
    "fournisseur",
    "facteur",
    "methode",
    "notes",
]

COLUMN_LABELS = {
    "designation": "Désignation",
    "categorie": "Catégorie",
    "montant": "Montant",
    "devise": "Devise",
    "quantite": "Quantité",
    "unite": "Unité",
    "periode": "Période",
    "fournisseur": "Fournisseur",
    "facteur": "Facteur d'émission",
    "methode": "Méthode",
    "notes": "Notes",
}

COLUMN_ALIASES = {
    "designation": ["designation", "libelle", "description", "poste", "intitule", "label", "operation"],
    "categorie": ["categorie", "category", "type", "nature", "famille"],
    "montant": ["montant", "amount", "cout", "cost", "depense", "valeur", "total"],
    "devise": ["devise", "currency", "monnaie"],
    "quantite": ["quantite", "quantity", "qty", "volume", "consommation", "quantite consommee"],
    "unite": ["unite", "unit", "unite de mesure", "uom"],
    "periode": ["periode", "period", "date", "mois", "month", "annee"],
    "fournisseur": ["fournisseur", "supplier", "vendeur", "prestataire"],
    "facteur": ["facteur", "facteur emission", "facteur d emission", "emission factor", "fe"],
    "methode": ["methode", "method", "approche"],
    "notes": ["notes", "commentaire", "comment", "remarque"],
}

CATEGORY_ALIASES = {
    "electricite": "Électricité",
    "electricity": "Électricité",
    "energie": "Électricité",
    "energie electrique": "Électricité",
    "carburant": "Carburant",
    "carburants": "Carburant",
    "fuel": "Carburant",
    "gasoil": "Carburant",
    "diesel": "Carburant",
    "essence": "Carburant",
    "transport": "Transport",
    "fret": "Transport",
    "logistique": "Transport",
    "matieres premieres": "Matières premières",
    "matiere premiere": "Matières premières",
    "matieres": "Matières premières",
    "materials": "Matières premières",
    "equipement": "Équipements",
    "equipements": "Équipements",
    "equipment": "Équipements",
    "machines": "Équipements",
    "maintenance": "Maintenance",
    "entretien": "Maintenance",
    "deplacement professionnel": "Déplacements professionnels",
    "deplacements professionnels": "Déplacements professionnels",
    "deplacement": "Déplacements professionnels",
    "voyage": "Déplacements professionnels",
    "travel": "Déplacements professionnels",
    "dechet": "Déchets",
    "dechets": "Déchets",
    "waste": "Déchets",
    "autre": "Autres dépenses",
    "autres": "Autres dépenses",
    "autres depenses": "Autres dépenses",
    "divers": "Autres dépenses",
    "other": "Autres dépenses",
}

UNIT_ALIASES = {
    "kwh": "kWh",
    "kw h": "kWh",
    "kilowattheure": "kWh",
    "mwh": "MWh",
    "gj": "GJ",
    "l": "L",
    "litre": "L",
    "litres": "L",
    "m3": "m3",
    "m³": "m3",
    "kg": "kg",
    "kgs": "kg",
    "tonne": "t",
    "tonnes": "t",
    "t": "t",
    "km": "km",
    "t.km": "t.km",
    "tkm": "t.km",
    "tonne.km": "t.km",
    "tonne-km": "t.km",
    "passager.km": "passager.km",
    "pkm": "passager.km",
    "unite": "unité",
    "unité": "unité",
    "poste": "poste",
    "m2": "m2",
    "m²": "m2",
    "heure": "heure",
    "jour": "jour",
}

QUALITY_RANK = {"Bonne": 3, "Moyenne": 2, "Faible": 1, None: 0}


@dataclass
class ValidationResult:
    frame: pd.DataFrame
    summary: dict
    errors: list[str] = field(default_factory=list)


def strip_accents(value: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(character)
    )


def normalize_header(value: str) -> str:
    text = strip_accents(str(value)).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def read_table(file_bytes: bytes, filename: str) -> pd.DataFrame:
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        return pd.read_excel(BytesIO(file_bytes), sheet_name=0)
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return pd.read_csv(BytesIO(file_bytes), sep=None, engine="python", encoding=encoding)
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise ValueError(
        "Impossible de lire le fichier CSV. Vérifiez l'encodage (UTF-8 recommandé) et le séparateur."
    )


def guess_mapping(columns: list[str]) -> dict[str, str | None]:
    normalized = {column: normalize_header(column) for column in columns}
    mapping: dict[str, str | None] = {canonical: None for canonical in CANONICAL_COLUMNS}
    for canonical, aliases in COLUMN_ALIASES.items():
        for column, header in normalized.items():
            if header in aliases or any(header.startswith(alias + " ") for alias in aliases):
                mapping[canonical] = column
                break
    return mapping


def build_canonical(df: pd.DataFrame, mapping: dict[str, str | None]) -> pd.DataFrame:
    data: dict[str, pd.Series] = {}
    for canonical in CANONICAL_COLUMNS:
        source = mapping.get(canonical)
        if source and source in df.columns:
            data[canonical] = df[source]
        else:
            data[canonical] = pd.Series([None] * len(df), index=df.index)
    return pd.DataFrame(data)


def parse_number(value) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("\u202f", "").replace("\xa0", "").replace(" ", "")
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    text = re.sub(r"[^0-9,.\-]", "", text)
    if not text:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def parse_date(value) -> date | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        if 20000 <= float(value) <= 80000:
            return (datetime(1899, 12, 30) + pd.Timedelta(days=float(value))).date()
        return None
    text = str(value).strip()
    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text[:10], date_format).date()
        except ValueError:
            continue
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


def normalize_category(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = normalize_header(str(value))
    if not text:
        return None
    if text in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[text]
    for category in EXPENSE_CATEGORIES:
        if normalize_header(category) == text:
            return category
    return None


def normalize_unit(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().lower()
    if text in UNIT_ALIASES:
        return UNIT_ALIASES[text]
    for unit in UNIT_TO_REFERENCE:
        if unit.lower() == text:
            return unit
    return None


def normalize_method(value) -> str:
    text = normalize_header(str(value or ""))
    if text in {"monetaire", "monetary", "depense", "spend"}:
        return "monétaire"
    return "physique"


def match_factor(
    row: dict, factors: list[EmissionFactor], currency: str
) -> EmissionFactor | None:
    explicit = row.get("facteur")
    if explicit not in (None, "") and not (isinstance(explicit, float) and pd.isna(explicit)):
        text = str(explicit).strip().lower()
        for factor in factors:
            if text == str(factor.id):
                return factor
        exact = [factor for factor in factors if factor.name.lower() == text]
        if exact:
            return exact[0]
        partial = [factor for factor in factors if text in factor.name.lower()]
        if len(partial) == 1:
            return partial[0]

    method = normalize_method(row.get("methode"))
    unit = normalize_unit(row.get("unite"))
    category = normalize_category(row.get("categorie"))
    candidates: list[EmissionFactor] = []
    for factor in factors:
        denominator = factor.unit.split("/", 1)[1].strip() if "/" in factor.unit else ""
        if method == "monétaire":
            if denominator != currency:
                continue
        else:
            family = carbon.unit_family(denominator)
            if not unit or family != carbon.unit_family(unit):
                continue
        if category and factor.category == category:
            candidates.append(factor)
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda factor: (QUALITY_RANK.get(factor.quality, 0), factor.company_id is not None),
        reverse=True,
    )[0]


def validate_dataframe(
    df: pd.DataFrame,
    company: Company,
    factors: list[EmissionFactor],
    existing_operations: list[dict] | None = None,
    *,
    allow_missing_factor: bool = True,
    include_duplicates: bool = False,
) -> ValidationResult:
    frame = df.copy().reset_index(drop=True)
    existing_keys = {
        (
            str(item.get("designation", "")).strip().lower(),
            item.get("period"),
            round(float(item.get("amount_company") or 0.0), 2),
        )
        for item in (existing_operations or [])
    }
    seen: set[tuple] = set()
    statuses: list[str] = []
    messages: list[str] = []
    emissions: list[float | None] = []
    factor_ids: list[int | None] = []
    factor_names: list[str | None] = []
    factor_units: list[str | None] = []
    methods: list[str] = []
    clean_amounts: list[float | None] = []
    clean_dates: list[date | None] = []
    clean_categories: list[str | None] = []
    clean_units: list[str | None] = []
    clean_quantities: list[float | None] = []

    for _, raw in frame.iterrows():
        row = raw.to_dict()
        row_errors: list[str] = []
        row_warnings: list[str] = []

        designation = str(row.get("designation") or "").strip()
        if not designation:
            row_errors.append("Désignation manquante")

        category = normalize_category(row.get("categorie"))
        if not category:
            row_errors.append(f"Catégorie non reconnue : « {row.get('categorie')} »")

        amount = parse_number(row.get("montant"))
        if amount is None:
            row_errors.append("Montant manquant ou illisible")
        elif amount < 0:
            row_errors.append("Montant négatif")

        period = parse_date(row.get("periode"))
        if period is None:
            row_errors.append("Période manquante ou illisible")

        unit = normalize_unit(row.get("unite"))
        quantity = parse_number(row.get("quantite"))
        method = normalize_method(row.get("methode"))

        factor = match_factor(row, factors, company.currency) if category else None
        if factor is None:
            if allow_missing_factor:
                row_warnings.append("Aucun facteur d'émission rapproché : ligne importable sans estimation carbone")
            else:
                row_errors.append("Aucun facteur d'émission rapproché")

        row_emissions: float | None = None
        if factor is not None:
            factor_denominator = factor.unit.split("/", 1)[1].strip() if "/" in factor.unit else ""
            factor_currency = carbon.unit_family(factor_denominator) == "monétaire"
            if factor_currency:
                method = "monétaire"
            if method == "physique":
                if quantity is None or quantity <= 0:
                    row_errors.append("Quantité manquante pour une approche physique")
                elif not unit:
                    row_errors.append("Unité manquante pour une approche physique")
                else:
                    try:
                        row_emissions = carbon.compute_physical_emissions(
                            quantity, unit, factor.value, factor.unit, factor.uncertainty_pct
                        ).emissions_kg
                    except carbon.CarbonCalculationError as exc:
                        row_errors.append(str(exc))
            else:
                if factor_denominator != company.currency:
                    row_errors.append(
                        f"Facteur monétaire en {factor_denominator} incompatible avec la devise {company.currency}"
                    )
                elif amount and amount > 0:
                    try:
                        row_emissions = carbon.compute_monetary_emissions(
                            amount, company.currency, factor.value, factor.unit, factor.uncertainty_pct
                        ).emissions_kg
                    except carbon.CarbonCalculationError as exc:
                        row_errors.append(str(exc))

        duplicate = False
        if designation and period and amount is not None:
            key = (designation.lower(), period, round(amount, 2))
            if key in existing_keys or key in seen:
                duplicate = True
                row_warnings.append("Doublon potentiel (même désignation, période et montant)")
            seen.add(key)

        if row_errors:
            status = "Erreur"
        elif duplicate and not include_duplicates:
            status = "Doublon"
        elif row_warnings:
            status = "Avertissement"
        else:
            status = "Valide"

        statuses.append(status)
        messages.append(" · ".join(row_errors + row_warnings))
        emissions.append(row_emissions)
        factor_ids.append(factor.id if factor else None)
        factor_names.append(factor.name if factor else None)
        factor_units.append(factor.unit if factor else None)
        methods.append(method)
        clean_amounts.append(amount)
        clean_dates.append(period)
        clean_categories.append(category)
        clean_units.append(unit)
        clean_quantities.append(quantity)

    frame["_statut"] = statuses
    frame["_messages"] = messages
    frame["_emissions_kg"] = emissions
    frame["_factor_id"] = factor_ids
    frame["_factor_name"] = factor_names
    frame["_factor_unit"] = factor_units
    frame["_methode"] = methods
    frame["montant_clean"] = clean_amounts
    frame["periode_clean"] = clean_dates
    frame["categorie_clean"] = clean_categories
    frame["unite_clean"] = clean_units
    frame["quantite_clean"] = clean_quantities

    summary = {
        "rows": len(frame),
        "valid": statuses.count("Valide"),
        "warnings": statuses.count("Avertissement"),
        "errors": statuses.count("Erreur"),
        "duplicates": statuses.count("Doublon"),
        "with_factor": sum(1 for value in factor_ids if value),
        "emissions_kg": sum(value for value in emissions if value),
        "importable": sum(1 for status in statuses if status in {"Valide", "Avertissement"}),
    }
    return ValidationResult(frame=frame, summary=summary)


def import_rows(
    session: Session,
    company: Company,
    validation: ValidationResult,
    user_id: int,
    *,
    include_warnings: bool = True,
    include_duplicates: bool = False,
) -> tuple[int, list[str]]:
    frame = validation.frame
    imported = 0
    errors: list[str] = []
    allowed = {"Valide"}
    if include_warnings:
        allowed.add("Avertissement")
    if include_duplicates:
        allowed.add("Doublon")

    for _, row in frame.iterrows():
        if row["_statut"] not in allowed:
            continue
        factor = repo.get_factor(session, int(row["_factor_id"])) if pd.notna(row["_factor_id"]) else None
        if row["_factor_id"] and not factor:
            errors.append(f"Facteur introuvable pour « {row['designation']} »")
            continue
        try:
            payload = ledger_service.build_operation_payload(
                company,
                factor,
                designation=str(row["designation"] or ""),
                category=row["categorie_clean"],
                amount=float(row["montant_clean"] or 0.0),
                currency=str(row.get("devise") or company.currency).strip().upper()[:3],
                fx_rate=1.0,
                quantity=row["quantite_clean"],
                unit=row["unite_clean"],
                period=row["periode_clean"],
                supplier=row.get("fournisseur"),
                method=row["_methode"],
                notes=row.get("notes"),
            )
        except (ledger_service.LedgerError, TypeError, ValueError) as exc:
            errors.append(f"{row.get('designation')} : {exc}")
            continue
        repo.add_operation(session, company.id, payload, user_id)
        imported += 1
    return imported, errors


def template_excel() -> bytes:
    frame = pd.DataFrame(
        [
            {
                "Désignation": "Consommation électrique du site",
                "Catégorie": "Électricité",
                "Montant": 75000,
                "Devise": "MAD",
                "Quantité": 60000,
                "Unité": "kWh",
                "Période": "2025-01-31",
                "Fournisseur": "Fournisseur d'électricité",
                "Facteur d'émission": "Électricité – réseau Maroc",
                "Méthode": "physique",
                "Notes": "Ligne d'exemple à remplacer",
            }
        ]
    )
    notice = pd.DataFrame(
        {
            "Colonne": list(COLUMN_LABELS.values()),
            "Obligatoire": ["Oui", "Oui", "Oui", "Non", "Physique : oui", "Physique : oui", "Oui", "Non", "Recommandé", "Non", "Non"],
            "Format attendu": [
                "Texte libre",
                "Une des catégories de l'application",
                "Nombre (point ou virgule décimale)",
                "Code devise (MAD, EUR, USD…)",
                "Nombre positif",
                "kWh, L, kg, t, km, t.km, passager.km…",
                "AAAA-MM-JJ ou JJ/MM/AAAA",
                "Texte libre",
                "Nom exact du facteur ou identifiant",
                "physique ou monétaire",
                "Texte libre",
            ],
        }
    )
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Saisie", index=False)
        notice.to_excel(writer, sheet_name="Notice", index=False)
    return buffer.getvalue()
