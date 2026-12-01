"""Configuration centrale de CarbonLedger AI.

Ce module ne contient aucune donnée métier calculée : uniquement des
référentiels (devises, secteurs, catégories, unités, rôles) et des constantes
d'affichage. Les facteurs d'émission, eux, vivent en base de données et sont
tracés (source, année, qualité).
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "CarbonLedger AI"
APP_TAGLINE = "Transformer les données financières et environnementales en décisions éclairées."

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CARBONLEDGER_DATA_DIR", BASE_DIR / "data"))
ASSETS_DIR = BASE_DIR / "assets"

# ---------------------------------------------------------------------------
# Charte graphique
# ---------------------------------------------------------------------------
COLORS = {
    "green": "#0B5D4F",
    "green_light": "#147A67",
    "green_soft": "#E6F2EF",
    "navy": "#12263F",
    "navy_soft": "#E8EDF4",
    "gold": "#D9A441",
    "gold_soft": "#FBF3E2",
    "white": "#FFFFFF",
    "grey": "#F5F7F7",
    "grey_border": "#DDE4E3",
    "text": "#12263F",
    "muted": "#5B6B7C",
    "danger": "#B42318",
    "warning": "#B54708",
    "success": "#067647",
}

PLOTLY_COLORWAY = [
    COLORS["green"],
    COLORS["navy"],
    COLORS["gold"],
    "#4C9F8A",
    "#7A8FA6",
    "#E4C27D",
    "#2E7D6E",
]

# ---------------------------------------------------------------------------
# Devises
# ---------------------------------------------------------------------------
CURRENCIES: dict[str, dict[str, str]] = {
    "MAD": {"symbol": "DH", "label": "Dirham marocain (MAD / DH)"},
    "EUR": {"symbol": "€", "label": "Euro (EUR)"},
    "USD": {"symbol": "$", "label": "Dollar américain (USD)"},
    "GBP": {"symbol": "£", "label": "Livre sterling (GBP)"},
    "CHF": {"symbol": "CHF", "label": "Franc suisse (CHF)"},
    "TND": {"symbol": "DT", "label": "Dinar tunisien (TND)"},
    "DZD": {"symbol": "DA", "label": "Dinar algérien (DZD)"},
    "CAD": {"symbol": "C$", "label": "Dollar canadien (CAD)"},
    "XOF": {"symbol": "FCFA", "label": "Franc CFA (XOF)"},
}

SECTORS = [
    "Industrie manufacturière",
    "Agroalimentaire",
    "Bâtiment et travaux publics",
    "Transport et logistique",
    "Commerce et distribution",
    "Services aux entreprises",
    "Énergie et utilities",
    "Chimie et pharmacie",
    "Textile et cuir",
    "Mines et carrières",
    "Agriculture et pêche",
    "Tourisme et hôtellerie",
    "Santé",
    "Éducation",
    "Autre",
]

COMPANY_SIZES = ["TPE (< 10 salariés)", "PME (10 à 249 salariés)", "ETI (250 à 4 999 salariés)", "Grande entreprise (5 000 salariés et +)"]

COUNTRIES = [
    "Maroc",
    "France",
    "Espagne",
    "Belgique",
    "Suisse",
    "Tunisie",
    "Algérie",
    "Sénégal",
    "Côte d'Ivoire",
    "Canada",
    "Autre",
]

# ---------------------------------------------------------------------------
# Catégories de dépenses (référentiel commun finance / carbone)
# ---------------------------------------------------------------------------
CATEGORY_ENERGY = "Électricité"
CATEGORY_FUEL = "Carburant"
CATEGORY_TRANSPORT = "Transport"
CATEGORY_MATERIALS = "Matières premières"
CATEGORY_EQUIPMENT = "Équipements"
CATEGORY_MAINTENANCE = "Maintenance"
CATEGORY_TRAVEL = "Déplacements professionnels"
CATEGORY_WASTE = "Déchets"
CATEGORY_OTHER = "Autres dépenses"

EXPENSE_CATEGORIES = [
    CATEGORY_ENERGY,
    CATEGORY_FUEL,
    CATEGORY_TRANSPORT,
    CATEGORY_MATERIALS,
    CATEGORY_EQUIPMENT,
    CATEGORY_MAINTENANCE,
    CATEGORY_TRAVEL,
    CATEGORY_WASTE,
    CATEGORY_OTHER,
]

CATEGORY_HELP = {
    CATEGORY_ENERGY: "Consommation électrique du site (réseau, contrat, etc.).",
    CATEGORY_FUEL: "Gazole, essence, GPL, fioul, gaz naturel consommés sur site.",
    CATEGORY_TRANSPORT: "Fret entrant/sortant, transport de marchandises facturé.",
    CATEGORY_MATERIALS: "Achats de matières premières et consommables physiques.",
    CATEGORY_EQUIPMENT: "Achats d'équipements et d'immobilisations.",
    CATEGORY_MAINTENANCE: "Entretien, pièces, prestations de maintenance.",
    CATEGORY_TRAVEL: "Déplacements de collaborateurs (voiture, train, avion).",
    CATEGORY_WASTE: "Élimination et traitement des déchets.",
    CATEGORY_OTHER: "Dépenses hors catégories précédentes.",
}

CATEGORY_COLORS = {
    CATEGORY_ENERGY: COLORS["gold"],
    CATEGORY_FUEL: COLORS["navy"],
    CATEGORY_TRANSPORT: "#4C9F8A",
    CATEGORY_MATERIALS: COLORS["green"],
    CATEGORY_EQUIPMENT: "#7A8FA6",
    CATEGORY_MAINTENANCE: "#E4C27D",
    CATEGORY_TRAVEL: "#9BB7AE",
    CATEGORY_WASTE: "#B54708",
    CATEGORY_OTHER: "#AAB6C2",
}

# ---------------------------------------------------------------------------
# Unités
# ---------------------------------------------------------------------------
# Chaque unité est décrite par sa famille physique. Le dénominateur d'un
# facteur d'émission (ex. « kgCO2e/kWh ») doit appartenir à la même famille
# que l'unité de la quantité saisie, sinon le calcul est refusé.
UNIT_FAMILIES: dict[str, list[str]] = {
    "énergie": ["kWh", "MWh", "GJ"],
    "volume": ["L", "m3", "gal"],
    "masse": ["kg", "t"],
    "distance": ["km", "100 km"],
    "transport": ["t.km", "tonne.km"],
    "personne_distance": ["passager.km", "p.km"],
    "unité": ["unité", "poste"],
    "surface": ["m2"],
    "temps": ["heure", "jour"],
    "monétaire": ["MAD", "EUR", "USD", "GBP", "CHF", "TND", "DZD", "CAD", "XOF"],
}

UNITS = [unit for units in UNIT_FAMILIES.values() for unit in units]

UNIT_LABELS = {
    "kWh": "kWh (kilowattheure)",
    "MWh": "MWh (mégawattheure)",
    "GJ": "GJ (gigajoule)",
    "L": "L (litre)",
    "m3": "m³ (mètre cube)",
    "gal": "gal (gallon)",
    "kg": "kg (kilogramme)",
    "t": "t (tonne)",
    "km": "km (kilomètre)",
    "100 km": "100 km",
    "t.km": "t.km (tonne-kilomètre)",
    "tonne.km": "tonne.km",
    "passager.km": "passager.km",
    "p.km": "p.km",
    "unité": "unité",
    "poste": "poste",
    "m2": "m²",
    "heure": "heure",
    "jour": "jour",
}

# Coefficients de conversion vers l'unité de référence de chaque famille.
# Références : 1 MWh = 1 000 kWh ; 1 GJ = 277,778 kWh ; 1 t = 1 000 kg ;
# 1 m3 = 1 000 L ; 1 gal (US) = 3,78541 L ; 1 tonne.km = 1 t.km.
UNIT_TO_REFERENCE: dict[str, tuple[str, float]] = {
    "kWh": ("kWh", 1.0),
    "MWh": ("kWh", 1000.0),
    "GJ": ("kWh", 277.7777778),
    "L": ("L", 1.0),
    "m3": ("L", 1000.0),
    "gal": ("L", 3.78541),
    "kg": ("kg", 1.0),
    "t": ("kg", 1000.0),
    "km": ("km", 1.0),
    "100 km": ("km", 100.0),
    "t.km": ("t.km", 1.0),
    "tonne.km": ("t.km", 1.0),
    "passager.km": ("passager.km", 1.0),
    "p.km": ("passager.km", 1.0),
    "unité": ("unité", 1.0),
    "poste": ("unité", 1.0),
    "m2": ("m2", 1.0),
    "heure": ("heure", 1.0),
    "jour": ("heure", 24.0),
}

# ---------------------------------------------------------------------------
# Rôles et permissions
# ---------------------------------------------------------------------------
ROLE_ADMIN = "Administrateur"
ROLE_FINANCE = "Responsable financier"
ROLE_ENVIRONMENT = "Responsable environnemental"
ROLE_STANDARD = "Utilisateur standard"

ROLES = [ROLE_ADMIN, ROLE_FINANCE, ROLE_ENVIRONMENT, ROLE_STANDARD]

ROLE_DESCRIPTIONS = {
    ROLE_ADMIN: "Gère les utilisateurs, les paramètres, les données et la bibliothèque des facteurs.",
    ROLE_FINANCE: "Analyses financières, investissements, simulations, rapports et suivi des performances.",
    ROLE_ENVIRONMENT: "Données carbone, objectifs environnementaux, facteurs de l'entreprise et plan d'action.",
    ROLE_STANDARD: "Consultation et saisie des informations autorisées.",
}

ALL_PERMISSIONS = {
    "view",
    "manage_company",
    "manage_users",
    "manage_factors",
    "edit_operations",
    "manage_investments",
    "manage_scenarios",
    "manage_actions",
    "manage_performance",
    "generate_reports",
    "use_ai",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    ROLE_ADMIN: set(ALL_PERMISSIONS),
    ROLE_FINANCE: {
        "view",
        "edit_operations",
        "manage_investments",
        "manage_scenarios",
        "manage_performance",
        "generate_reports",
        "use_ai",
    },
    ROLE_ENVIRONMENT: {
        "view",
        "edit_operations",
        "manage_actions",
        "manage_factors",
        "manage_performance",
        "generate_reports",
        "use_ai",
    },
    ROLE_STANDARD: {"view", "edit_operations"},
}

# ---------------------------------------------------------------------------
# Statuts et priorités
# ---------------------------------------------------------------------------
ACTION_STATUSES = ["À faire", "En cours", "Réalisée"]
ACTION_PRIORITIES = ["Haute", "Moyenne", "Basse"]

INDICATOR_LABELS = {
    "Coût énergétique": "Coût énergétique",
    "Coût de maintenance": "Coût de maintenance",
    "Dépenses totales": "Dépenses totales",
    "Émissions": "Émissions",
    "Économies": "Économies",
}

PERFORMANCE_INDICATORS = [
    {"name": "Coût énergétique", "unit": "currency", "kind": "cost"},
    {"name": "Coût de maintenance", "unit": "currency", "kind": "cost"},
    {"name": "Dépenses totales", "unit": "currency", "kind": "cost"},
    {"name": "Émissions", "unit": "tCO2e", "kind": "emission"},
    {"name": "Économies", "unit": "currency", "kind": "saving"},
]

DEMO_MARKER = "Jeu de démonstration"

# ---------------------------------------------------------------------------
# Paramètres d'environnement
# ---------------------------------------------------------------------------

def get_secret(name: str, default: str | None = None) -> str | None:
    """Lit un secret depuis st.secrets puis l'environnement (sans jamais l'exposer)."""
    value = os.getenv(name)
    if value:
        return value
    try:  # Streamlit n'est pas disponible dans les tests unitaires
        import streamlit as st

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


def ai_is_configured() -> bool:
    return bool(get_secret("AI_API_KEY") or get_secret("OPENAI_API_KEY"))


def smtp_is_configured() -> bool:
    return bool(get_secret("SMTP_HOST") and get_secret("SMTP_USER") and get_secret("SMTP_PASSWORD"))


def database_url() -> str:
    return get_secret("DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'carbonledger.db').as_posix()}"


def currency_symbol(code: str) -> str:
    return CURRENCIES.get(code, {}).get("symbol", code)


def format_money(value: float | None, currency: str = "MAD", decimals: int = 0) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    formatted = f"{number:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")
    return f"{formatted} {currency_symbol(currency)}"


def format_number(value: float | None, decimals: int = 1, suffix: str = "") -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    formatted = f"{number:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")
    return f"{formatted}{(' ' + suffix) if suffix else ''}"


def format_percent(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "—"
    return f"{format_number(value, decimals)} %"
