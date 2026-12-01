"""Service de l'assistant IA.

Séparation stricte : les calculs sont faits par les moteurs Python. Le modèle
de langage ne reçoit qu'un contexte déjà calculé et ne doit ni inventer de
chiffres ni effectuer de calcul. Si aucune clé API n'est configurée, l'application
utilise la synthèse déterministe (`insights_service.local_answer`).
"""

from __future__ import annotations

import json
import logging
import re

import requests

from carbonledger.config import get_secret
from carbonledger.services import insights_service

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Tu es l'analyste de CarbonLedger AI, spécialisé en finance d'entreprise, contrôle de gestion et performance environnementale.

RÈGLES ABSOLUES :
1. Tu ne calcules JAMAIS toi-même. Tous les chiffres doivent provenir du contexte JSON fourni.
2. Tu n'inventes aucun chiffre, aucune source, aucun facteur d'émission, aucun résultat financier.
3. Si une donnée est absente du contexte, tu l'écris explicitement (« donnée non disponible »).
4. Tu distingues toujours trois blocs : « Faits calculés », « Hypothèses », « Recommandations ».
5. Tu ne désignes pas automatiquement un investissement comme « le meilleur » : tu expliques les compromis.
6. Tu présentes les économies et réductions comme des estimations, jamais comme des garanties.
7. Tu réponds en français, de façon concise, structurée et compréhensible par un dirigeant.
8. Tu ne modifies jamais les résultats calculés et tu ne proposes pas de les recalculer autrement.

Le contexte JSON est la seule source de vérité. Les données sont celles d'une entreprise ; ne les mélange pas avec des références externes."""

MAX_CONTEXT_CHARS = 18_000


def is_configured() -> bool:
    return bool(get_secret("AI_API_KEY") or get_secret("OPENAI_API_KEY"))


def model_name() -> str:
    return get_secret("AI_MODEL", "gpt-4o-mini") or "gpt-4o-mini"


def base_url() -> str:
    return (get_secret("AI_BASE_URL", "https://api.openai.com/v1") or "https://api.openai.com/v1").rstrip("/")


def ask(question: str, context: dict, history: list[dict] | None = None) -> dict:
    """Retourne {answer, mode, warning, unverified_numbers}."""
    question = (question or "").strip()
    if not question:
        return {
            "answer": "Posez une question sur vos coûts, vos émissions, vos investissements ou vos écarts.",
            "mode": "local",
            "warning": None,
            "unverified_numbers": [],
        }

    if not is_configured():
        result = insights_service.local_answer(question, context)
        result["warning"] = (
            "Aucune clé API de modèle de langage n'est configurée : réponse produite par la synthèse "
            "déterministe de l'application (aucune génération de texte par IA)."
        )
        result["unverified_numbers"] = []
        return result

    try:
        answer = _call_llm(question, context, history or [])
    except Exception as exc:  # réseau, quota, clé invalide…
        logger.warning("Appel au modèle de langage impossible : %s", exc)
        result = insights_service.local_answer(question, context)
        result["warning"] = (
            "Le service de modèle de langage est indisponible. Une synthèse déterministe a été produite "
            f"à partir des données calculées. Détail technique : {type(exc).__name__}."
        )
        result["unverified_numbers"] = []
        return result

    unverified = find_unverified_numbers(answer, context)
    footer = (
        "\n\n---\n*Réponse générée à partir des données calculées par CarbonLedger AI. "
        "Les chiffres proviennent du contexte fourni ; vérifiez-les dans les modules concernés.*"
    )
    return {
        "answer": answer.strip() + footer,
        "mode": "llm",
        "warning": None,
        "unverified_numbers": unverified,
    }


def _compact_context(context: dict) -> str:
    compact = {
        "entreprise": context.get("entreprise"),
        "perimetre": context.get("perimetre"),
        "synthese": context.get("synthese"),
        "categories": context.get("categories"),
        "investissements": context.get("investissements"),
        "plan_action": context.get("plan_action"),
        "ecarts": context.get("ecarts"),
        "facteurs_utilises": context.get("facteurs_utilises"),
        "limites": context.get("limites"),
    }
    payload = json.dumps(compact, ensure_ascii=False, default=str)
    if len(payload) > MAX_CONTEXT_CHARS:
        payload = payload[:MAX_CONTEXT_CHARS] + "…[contexte tronqué]"
    return payload


def _call_llm(question: str, context: dict, history: list[dict]) -> str:
    api_key = get_secret("AI_API_KEY") or get_secret("OPENAI_API_KEY")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.append(
        {
            "role": "system",
            "content": "Contexte calculé (source de vérité unique) :\n" + _compact_context(context),
        }
    )
    for message in history[-6:]:
        role = "assistant" if message.get("role") == "assistant" else "user"
        content = str(message.get("content") or "")[:2000]
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": question})

    response = requests.post(
        f"{base_url()}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model_name(),
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 900,
        },
        timeout=45,
    )
    if response.status_code != 200:
        detail = response.text[:300]
        raise RuntimeError(f"Erreur API {response.status_code} : {detail}")
    payload = response.json()
    try:
        return payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as exc:
        raise RuntimeError("Réponse du modèle illisible.") from exc


def find_unverified_numbers(answer: str, context: dict) -> list[str]:
    """Repère les nombres de la réponse absents du contexte calculé.

    Contrôle de cohérence : un chiffre significatif qui n'existe pas dans le
    contexte est signalé à l'utilisateur. Cela ne bloque pas la réponse mais
    évite de laisser passer une valeur inventée sans avertissement.
    """
    context_numbers = set()
    for match in re.finditer(r"-?\d+(?:[.,]\d+)?", json.dumps(context, ensure_ascii=False, default=str)):
        context_numbers.add(_to_float(match.group(0)))

    suspicious: list[str] = []
    for match in re.finditer(r"\d[\d\s\u202f\u00a0]*(?:[.,]\d+)?", answer):
        token = match.group(0).strip()
        value = _to_float(token)
        if value is None or abs(value) < 10:
            continue
        if not any(abs(value - candidate) <= max(0.02, abs(candidate) * 0.002) for candidate in context_numbers):
            if token not in suspicious:
                suspicious.append(token)
    return suspicious[:8]


def _to_float(token: str) -> float | None:
    cleaned = token.replace("\u202f", "").replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None
