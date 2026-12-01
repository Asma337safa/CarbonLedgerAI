"""Couche d'accès aux données (repository).

Toutes les fonctions prennent une session SQLAlchemy explicite et ne
connaissent pas Streamlit. Les règles métier (calculs, validations) sont dans
`services/ledger_service.py`.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from carbonledger.config import ROLE_ADMIN
from carbonledger.database.models import (
    ActionItem,
    AuditLog,
    ChatMessage,
    Company,
    EmissionFactor,
    FactorChange,
    InvestmentOption,
    InvestmentProject,
    Membership,
    Operation,
    PerformanceRecord,
    ReportRecord,
    Scenario,
    User,
)

PBKDF2_ITERATIONS = 260_000


# ---------------------------------------------------------------------------
# Mots de passe
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# Utilisateurs et entreprises
# ---------------------------------------------------------------------------

def create_user(
    session: Session, email: str, password: str, full_name: str, company: Company | None = None,
    role: str = "Utilisateur standard",
) -> User:
    email = email.strip().lower()
    if not email or "@" not in email:
        raise ValueError("Adresse e-mail invalide.")
    if session.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise ValueError("Un compte existe déjà avec cette adresse e-mail.")
    user = User(email=email, password_hash=hash_password(password), full_name=full_name.strip())
    session.add(user)
    session.flush()
    if company is not None:
        session.add(Membership(user_id=user.id, company_id=company.id, role=role))
        session.flush()
    return user


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def get_user(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def authenticate(session: Session, email: str, password: str) -> User | None:
    user = get_user_by_email(session, email)
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return None
    user.last_login_at = datetime.now(timezone.utc)
    return user


def change_password(session: Session, user_id: int, new_password: str) -> None:
    user = session.get(User, user_id)
    if not user:
        raise ValueError("Utilisateur introuvable.")
    user.password_hash = hash_password(new_password)
    user.reset_token_hash = None
    user.reset_expires_at = None


def create_reset_token(session: Session, email: str, ttl_minutes: int = 30) -> str | None:
    user = get_user_by_email(session, email)
    if not user or not user.is_active:
        return None
    token = secrets.token_urlsafe(24)
    user.reset_token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    user.reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)
    return token


def consume_reset_token(session: Session, email: str, token: str, new_password: str) -> bool:
    user = get_user_by_email(session, email)
    if not user or not user.reset_token_hash or not user.reset_expires_at:
        return False
    expiry = user.reset_expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry < datetime.now(timezone.utc):
        return False
    candidate = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    if not hmac.compare_digest(candidate, user.reset_token_hash):
        return False
    user.password_hash = hash_password(new_password)
    user.reset_token_hash = None
    user.reset_expires_at = None
    return True


def create_company(
    session: Session,
    name: str,
    *,
    sector: str | None = None,
    country: str | None = None,
    currency: str = "MAD",
    size: str | None = None,
    main_activity: str | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
    is_demo: bool = False,
) -> Company:
    if not name or not name.strip():
        raise ValueError("Le nom de l'entreprise est obligatoire.")
    company = Company(
        name=name.strip(),
        sector=sector,
        country=country,
        currency=currency,
        size=size,
        main_activity=main_activity,
        period_start=period_start,
        period_end=period_end,
        is_demo=is_demo,
    )
    session.add(company)
    session.flush()
    return company


def update_company(session: Session, company_id: int, values: dict) -> Company:
    company = session.get(Company, company_id)
    if not company:
        raise ValueError("Entreprise introuvable.")
    allowed = {
        "name", "sector", "country", "currency", "size", "main_activity",
        "period_start", "period_end", "financial_goal", "environmental_goal", "logo_path",
    }
    for key, value in values.items():
        if key in allowed:
            setattr(company, key, value)
    return company


def get_company(session: Session, company_id: int) -> Company | None:
    return session.get(Company, company_id)


def list_companies_for_user(session: Session, user_id: int) -> list[tuple[Company, str]]:
    rows = session.execute(
        select(Company, Membership.role)
        .join(Membership, Membership.company_id == Company.id)
        .where(Membership.user_id == user_id)
        .order_by(Company.is_demo, Company.name)
    ).all()
    return [(company, role) for company, role in rows]


def get_membership(session: Session, user_id: int, company_id: int) -> Membership | None:
    return session.scalar(
        select(Membership).where(Membership.user_id == user_id, Membership.company_id == company_id)
    )


def list_members(session: Session, company_id: int) -> list[tuple[User, str]]:
    rows = session.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.company_id == company_id)
        .order_by(User.full_name)
    ).all()
    return [(user, role) for user, role in rows]


def add_member(session: Session, company_id: int, user_id: int, role: str) -> Membership:
    existing = get_membership(session, user_id, company_id)
    if existing:
        existing.role = role
        return existing
    membership = Membership(company_id=company_id, user_id=user_id, role=role)
    session.add(membership)
    session.flush()
    return membership


def remove_member(session: Session, company_id: int, user_id: int) -> None:
    session.execute(
        delete(Membership).where(Membership.company_id == company_id, Membership.user_id == user_id)
    )


def count_company_admins(session: Session, company_id: int) -> int:
    return int(
        session.scalar(
            select(func.count(Membership.id)).where(
                Membership.company_id == company_id, Membership.role == ROLE_ADMIN
            )
        )
        or 0
    )


def set_user_active(session: Session, user_id: int, active: bool) -> None:
    user = session.get(User, user_id)
    if user:
        user.is_active = active


# ---------------------------------------------------------------------------
# Facteurs d'émission
# ---------------------------------------------------------------------------

def list_factors(
    session: Session,
    company_id: int | None = None,
    *,
    include_global: bool = True,
    category: str | None = None,
    search: str | None = None,
) -> list[EmissionFactor]:
    conditions = []
    if include_global and company_id is not None:
        conditions.append(or_(EmissionFactor.company_id.is_(None), EmissionFactor.company_id == company_id))
    elif company_id is not None:
        conditions.append(EmissionFactor.company_id == company_id)
    else:
        conditions.append(EmissionFactor.company_id.is_(None))
    if category:
        conditions.append(EmissionFactor.category == category)
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(or_(EmissionFactor.name.ilike(pattern), EmissionFactor.source.ilike(pattern)))
    return list(
        session.scalars(
            select(EmissionFactor).where(*conditions).order_by(EmissionFactor.category, EmissionFactor.name)
        )
    )


def get_factor(session: Session, factor_id: int) -> EmissionFactor | None:
    return session.get(EmissionFactor, factor_id)


def create_factor(session: Session, payload: dict, user_id: int | None = None) -> EmissionFactor:
    factor = EmissionFactor(**payload)
    session.add(factor)
    session.flush()
    session.add(
        FactorChange(
            factor_id=factor.id,
            user_id=user_id,
            action="création",
            summary=f"Création du facteur « {factor.name} » ({factor.value} {factor.unit}).",
        )
    )
    return factor


def update_factor(session: Session, factor_id: int, values: dict, user_id: int | None = None) -> EmissionFactor:
    factor = session.get(EmissionFactor, factor_id)
    if not factor:
        raise ValueError("Facteur introuvable.")
    changes = []
    for key, value in values.items():
        if hasattr(factor, key) and getattr(factor, key) != value:
            changes.append(f"{key} : {getattr(factor, key)} → {value}")
            setattr(factor, key, value)
    if changes:
        session.add(
            FactorChange(
                factor_id=factor.id,
                user_id=user_id,
                action="modification",
                summary="; ".join(changes)[:2000],
            )
        )
    return factor


def delete_factor(session: Session, factor_id: int, user_id: int | None = None) -> None:
    factor = session.get(EmissionFactor, factor_id)
    if not factor:
        return
    if not factor.is_custom:
        raise ValueError("Les facteurs de la bibliothèque partagée ne peuvent pas être supprimés.")
    session.add(
        FactorChange(
            factor_id=factor.id,
            user_id=user_id,
            action="suppression",
            summary=f"Suppression du facteur « {factor.name} ».",
        )
    )
    session.delete(factor)


def factor_history(session: Session, factor_id: int, limit: int = 50) -> list[FactorChange]:
    return list(
        session.scalars(
            select(FactorChange)
            .where(FactorChange.factor_id == factor_id)
            .order_by(FactorChange.changed_at.desc())
            .limit(limit)
        )
    )


# ---------------------------------------------------------------------------
# Opérations
# ---------------------------------------------------------------------------

def add_operation(session: Session, company_id: int, payload: dict, user_id: int | None = None) -> Operation:
    operation = Operation(company_id=company_id, created_by=user_id, **payload)
    session.add(operation)
    session.flush()
    return operation


def update_operation(session: Session, operation_id: int, values: dict) -> Operation:
    operation = session.get(Operation, operation_id)
    if not operation:
        raise ValueError("Opération introuvable.")
    for key, value in values.items():
        if hasattr(operation, key) and key not in {"id", "company_id", "created_at"}:
            setattr(operation, key, value)
    return operation


def delete_operation(session: Session, operation_id: int) -> None:
    operation = session.get(Operation, operation_id)
    if operation:
        session.delete(operation)


def list_operations(
    session: Session,
    company_id: int,
    *,
    start: date | None = None,
    end: date | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[Operation]:
    conditions = [Operation.company_id == company_id]
    if start:
        conditions.append(Operation.period >= start)
    if end:
        conditions.append(Operation.period <= end)
    if category:
        conditions.append(Operation.category == category)
    statement = select(Operation).where(*conditions).order_by(Operation.period.desc(), Operation.id.desc())
    if limit:
        statement = statement.limit(limit)
    return list(session.scalars(statement))


# ---------------------------------------------------------------------------
# Investissements
# ---------------------------------------------------------------------------

def create_project(session: Session, company_id: int, name: str, analysis_years: int = 5,
                   discount_rate: float = 0.0, description: str | None = None) -> InvestmentProject:
    project = InvestmentProject(
        company_id=company_id, name=name.strip(), analysis_years=max(1, int(analysis_years)),
        discount_rate=max(0.0, float(discount_rate)), description=description,
    )
    session.add(project)
    session.flush()
    return project


def update_project(session: Session, project_id: int, values: dict) -> InvestmentProject:
    project = session.get(InvestmentProject, project_id)
    if not project:
        raise ValueError("Projet introuvable.")
    for key in ("name", "description", "analysis_years", "discount_rate"):
        if key in values and values[key] is not None:
            setattr(project, key, values[key])
    return project


def delete_project(session: Session, project_id: int) -> None:
    project = session.get(InvestmentProject, project_id)
    if project:
        session.delete(project)


def list_projects(session: Session, company_id: int) -> list[InvestmentProject]:
    return list(
        session.scalars(
            select(InvestmentProject)
            .where(InvestmentProject.company_id == company_id)
            .order_by(InvestmentProject.created_at.desc())
        )
    )


def add_option(session: Session, project_id: int, payload: dict) -> InvestmentOption:
    option = InvestmentOption(project_id=project_id, **payload)
    session.add(option)
    session.flush()
    return option


def update_option(session: Session, option_id: int, values: dict) -> InvestmentOption:
    option = session.get(InvestmentOption, option_id)
    if not option:
        raise ValueError("Option introuvable.")
    for key, value in values.items():
        if hasattr(option, key) and key not in {"id", "project_id"}:
            setattr(option, key, value)
    return option


def delete_option(session: Session, option_id: int) -> None:
    option = session.get(InvestmentOption, option_id)
    if option:
        session.delete(option)


def get_option(session: Session, option_id: int) -> InvestmentOption | None:
    return session.get(InvestmentOption, option_id)


# ---------------------------------------------------------------------------
# Scénarios
# ---------------------------------------------------------------------------

def save_scenario(session: Session, company_id: int, name: str, kind: str,
                  assumptions: dict, results: dict, user_id: int | None = None) -> Scenario:
    scenario = Scenario(
        company_id=company_id, name=name, kind=kind, assumptions=assumptions, results=results,
        created_by=user_id,
    )
    session.add(scenario)
    session.flush()
    return scenario


def list_scenarios(session: Session, company_id: int, limit: int = 50) -> list[Scenario]:
    return list(
        session.scalars(
            select(Scenario)
            .where(Scenario.company_id == company_id)
            .order_by(Scenario.created_at.desc())
            .limit(limit)
        )
    )


def delete_scenario(session: Session, scenario_id: int) -> None:
    scenario = session.get(Scenario, scenario_id)
    if scenario:
        session.delete(scenario)


# ---------------------------------------------------------------------------
# Plan d'action
# ---------------------------------------------------------------------------

def create_action(session: Session, company_id: int, payload: dict) -> ActionItem:
    action = ActionItem(company_id=company_id, **payload)
    session.add(action)
    session.flush()
    return action


def update_action(session: Session, action_id: int, values: dict) -> ActionItem:
    action = session.get(ActionItem, action_id)
    if not action:
        raise ValueError("Action introuvable.")
    for key, value in values.items():
        if hasattr(action, key) and key not in {"id", "company_id", "created_at"}:
            setattr(action, key, value)
    return action


def delete_action(session: Session, action_id: int) -> None:
    action = session.get(ActionItem, action_id)
    if action:
        session.delete(action)


def list_actions(session: Session, company_id: int) -> list[ActionItem]:
    return list(
        session.scalars(
            select(ActionItem)
            .where(ActionItem.company_id == company_id)
            .order_by(ActionItem.status, ActionItem.priority, ActionItem.due_date)
        )
    )


# ---------------------------------------------------------------------------
# Suivi des performances
# ---------------------------------------------------------------------------

def upsert_performance_record(
    session: Session,
    company_id: int,
    period: str,
    indicator: str,
    *,
    unit: str,
    forecast: float,
    actual: float | None,
    notes: str | None = None,
) -> PerformanceRecord:
    record = session.scalar(
        select(PerformanceRecord).where(
            PerformanceRecord.company_id == company_id,
            PerformanceRecord.period == period,
            PerformanceRecord.indicator == indicator,
        )
    )
    if record:
        record.unit = unit
        record.forecast = float(forecast)
        record.actual = None if actual is None else float(actual)
        record.notes = notes
    else:
        record = PerformanceRecord(
            company_id=company_id, period=period, indicator=indicator, unit=unit,
            forecast=float(forecast), actual=None if actual is None else float(actual), notes=notes,
        )
        session.add(record)
    session.flush()
    return record


def list_performance_records(session: Session, company_id: int) -> list[PerformanceRecord]:
    return list(
        session.scalars(
            select(PerformanceRecord)
            .where(PerformanceRecord.company_id == company_id)
            .order_by(PerformanceRecord.period, PerformanceRecord.indicator)
        )
    )


def delete_performance_record(session: Session, record_id: int) -> None:
    record = session.get(PerformanceRecord, record_id)
    if record:
        session.delete(record)


# ---------------------------------------------------------------------------
# Rapports, assistant, audit
# ---------------------------------------------------------------------------

def create_report_record(session: Session, company_id: int, title: str, period_start: date | None,
                         period_end: date | None, user_id: int | None, meta: dict) -> ReportRecord:
    record = ReportRecord(
        company_id=company_id, title=title, period_start=period_start, period_end=period_end,
        generated_by=user_id, meta=meta,
    )
    session.add(record)
    session.flush()
    return record


def list_reports(session: Session, company_id: int, limit: int = 30) -> list[ReportRecord]:
    return list(
        session.scalars(
            select(ReportRecord)
            .where(ReportRecord.company_id == company_id)
            .order_by(ReportRecord.generated_at.desc())
            .limit(limit)
        )
    )


def add_chat_message(session: Session, company_id: int, user_id: int | None, role: str,
                     content: str, mode: str | None = None) -> ChatMessage:
    message = ChatMessage(company_id=company_id, user_id=user_id, role=role, content=content, mode=mode)
    session.add(message)
    session.flush()
    return message


def list_chat_messages(session: Session, company_id: int, user_id: int, limit: int = 40) -> list[ChatMessage]:
    rows = list(
        session.scalars(
            select(ChatMessage)
            .where(ChatMessage.company_id == company_id, ChatMessage.user_id == user_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
    )
    return list(reversed(rows))


def clear_chat_messages(session: Session, company_id: int, user_id: int) -> None:
    session.execute(
        delete(ChatMessage).where(ChatMessage.company_id == company_id, ChatMessage.user_id == user_id)
    )


def log_action(session: Session, action: str, *, company_id: int | None = None,
               user_id: int | None = None, detail: str | None = None) -> None:
    session.add(AuditLog(company_id=company_id, user_id=user_id, action=action, detail=detail))


def list_audit_logs(session: Session, company_id: int, limit: int = 100) -> list[AuditLog]:
    return list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.company_id == company_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    )
