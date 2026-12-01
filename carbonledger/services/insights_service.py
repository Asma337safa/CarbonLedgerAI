"""Construction du contexte analytique et réponses déterministes.

Ce module alimente l'assistant IA et les rapports avec **uniquement des faits
calculés** par les moteurs. La fonction `local_answer` fournit une synthèse
sans LLM, utile lorsque aucune clé API n'est configurée : elle ne fait que
mettre en forme des valeurs déjà calculées.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from carbonledger.config import (
    CATEGORY_ENERGY,
    CATEGORY_FUEL,
    CATEGORY_MATERIALS,
    CATEGORY_TRANSPORT,
    CATEGORY_TRAVEL,
    CATEGORY_WASTE,
    format_money,
    format_number,
)
from carbonledger.database import operations as repo
from carbonledger.database.models import Company
from carbonledger.services import ledger_service

RECOMMENDATION_BY_CATEGORY = {
    CATEGORY_ENERGY: "Réduire la consommation électrique : éclairage efficace, air comprimé, pilotage des usages.",
    CATEGORY_FUEL: "Optimiser l'usage des engins et véhicules : tournées, conduite, substitution lorsque pertinente.",
    CATEGORY_MATERIALS: "Réduire les chutes de matière et intégrer un taux de matière recyclée validé techniquement.",
    CATEGORY_TRANSPORT: "Améliorer le taux de chargement et arbitrer entre route et rail selon les flux.",
    CATEGORY_TRAVEL: "Limiter les déplacements évitables et privilégier le train ou la visioconférence.",
    CATEGORY_WASTE: "Mettre en place un tri à la source et une filière de valorisation tracée.",
    "Maintenance": "Structurer la maintenance préventive et suivre les consommations par équipement.",
    "Équipements": "Étudier le reconditionnement, la durée de vie et l'efficacité énergétique avant achat.",
}


def build_context(session: Session, company: Company, user_id: int | None = None) -> dict:
    operations = repo.list_operations(session, company.id)
    projects = repo.list_projects(session, company.id)
    actions = repo.list_actions(session, company.id)
    records = repo.list_performance_records(session, company.id)
    scenarios = repo.list_scenarios(session, company.id, limit=10)

    rows = ledger_service.operations_as_dicts(operations)
    kpis = ledger_service.financial_kpis(company, operations, projects, actions, records)
    categories = ledger_service.category_breakdown(rows)
    monthly = ledger_service.monthly_series(rows)
    quality = ledger_service.data_quality(rows)

    total_cost = kpis["total_cost"] or 1.0
    total_emissions = kpis["total_emissions_kg"] or 1.0
    for category in categories:
        category["cost_share_pct"] = category["cost"] / total_cost * 100.0
        category["emissions_share_pct"] = category["emissions_kg"] / total_emissions * 100.0

    investments = []
    for project in projects:
        results = ledger_service.investment_results(project)
        if not results:
            continue
        min_tco = min(result.tco_undiscounted for result in results)
        min_carbon = min(result.emissions_total_kg for result in results)
        investments.append(
            {
                "projet": project.name,
                "horizon_annees": project.analysis_years,
                "taux_actualisation_pct": project.discount_rate,
                "options": [
                    {
                        "nom": result.name,
                        "tco": result.tco_undiscounted,
                        "tco_actualise": result.tco_discounted,
                        "cout_annuel": result.annualized_undiscounted,
                        "emissions_t": result.emissions_total_kg / 1000.0,
                        "emissions_usage_t": result.emissions_use_total_kg / 1000.0,
                        "emissions_fabrication_t": result.emissions_manufacturing_kg / 1000.0,
                        "ecart_tco_vs_min": result.tco_undiscounted - min_tco,
                        "ecart_emissions_vs_min_t": (result.emissions_total_kg - min_carbon) / 1000.0,
                        "remplacements": result.replacements,
                    }
                    for result in results
                ],
            }
        )

    performance = ledger_service.performance_rows(records)
    objectives = ledger_service.objective_progress(records)
    used_factors: dict[str, dict] = {}
    for row in rows:
        if row.get("factor_name") and row["factor_name"] not in used_factors:
            used_factors[row["factor_name"]] = {
                "nom": row["factor_name"],
                "valeur": row["factor_value"],
                "unite": row["factor_unit"],
                "source": row["factor_source"],
                "incertitude_pct": row["factor_uncertainty_pct"],
            }

    limitations = []
    if company.is_demo:
        limitations.append("Les données affichées sont un jeu de démonstration fictif clairement identifié.")
    if not rows:
        limitations.append("Aucune opération n'est enregistrée : les indicateurs financiers et carbone sont vides.")
    if quality["missing_factor"]:
        limitations.append(
            f"{quality['missing_factor']} opération(s) sur {quality['rows']} n'ont pas de facteur d'émission : "
            "leurs émissions ne sont pas estimées."
        )
    if quality["monetary"]:
        limitations.append(
            f"{quality['monetary']} opération(s) utilisent l'approche monétaire, moins précise que l'approche physique."
        )
    if used_factors:
        limitations.append(
            "Les facteurs d'émission sont des valeurs documentées mais entachées d'incertitude ; "
            "vérifiez leur édition et leur périmètre avant usage réglementaire."
        )
    limitations.append(
        "Les économies et réductions d'émissions du plan d'action sont des estimations, pas des résultats garantis."
    )

    return {
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entreprise": {
            "nom": company.name,
            "secteur": company.sector,
            "pays": company.country,
            "devise": company.currency,
            "taille": company.size,
            "activite": company.main_activity,
            "periode_debut": company.period_start.isoformat() if company.period_start else None,
            "periode_fin": company.period_end.isoformat() if company.period_end else None,
            "objectif_financier": company.financial_goal,
            "objectif_environnemental": company.environmental_goal,
            "jeu_de_demonstration": bool(company.is_demo),
            "logo_path": company.logo_path,
        },
        "perimetre": {
            "operations": len(rows),
            "mois_analyses": kpis["months"],
            "qualite_donnees": quality,
        },
        "synthese": {
            "depenses_totales": kpis["total_cost"],
            "depenses_annuelles_estimees": kpis["annual_cost"],
            "cout_energetique": kpis["energy_cost"],
            "cout_carburant": kpis["fuel_cost"],
            "cout_maintenance": kpis["maintenance_cost"],
            "emissions_t": kpis["total_emissions_t"],
            "emissions_annuelles_estimees_t": kpis["annual_emissions_kg"] / 1000.0,
            "cout_par_tco2e": kpis["cost_per_tco2e"],
            "tco_minimum_cumule": kpis["tco_min_total"],
            "economies_potentielles": kpis["potential_savings"],
            "economies_realisees": kpis["realized_savings"],
            "reduction_carbone_potentielle_t": kpis["potential_reduction_t"],
            "actions_prioritaires": kpis["priority_actions"],
            "actions_total": kpis["actions_total"],
            "actions_realisees": kpis["actions_done"],
            "projets_investissement": kpis["projects_count"],
            "options_investissement": kpis["options_count"],
            "objectifs": objectives,
        },
        "categories": [
            {
                "categorie": category["category"],
                "depense": category["cost"],
                "emissions_t": category["emissions_kg"] / 1000.0,
                "part_depense_pct": category["cost_share_pct"],
                "part_emissions_pct": category["emissions_share_pct"],
                "operations": category["count"],
            }
            for category in categories
        ],
        "evolution_mensuelle": [
            {"mois": row["month"], "depense": row["cost"], "emissions_t": row["emissions_kg"] / 1000.0}
            for row in monthly
        ],
        "investissements": investments,
        "plan_action": [
            {
                "description": action.description,
                "categorie": action.category,
                "priorite": action.priority,
                "statut": action.status,
                "cout_estime": action.est_cost,
                "economie_potentielle": action.fin_savings,
                "reduction_carbone_t": (action.carbon_reduction_kg or 0.0) / 1000.0,
                "responsable": action.owner,
                "echeance": action.due_date.isoformat() if action.due_date else None,
            }
            for action in actions
        ],
        "ecarts": performance,
        "scenarios": [
            {
                "nom": scenario.name,
                "type": scenario.kind,
                "hypotheses": scenario.assumptions,
                "resultats": scenario.results,
            }
            for scenario in scenarios
        ],
        "facteurs_utilises": list(used_factors.values()),
        "limites": limitations,
    }


def suggested_questions(context: dict) -> list[str]:
    questions = []
    if context["investissements"]:
        questions.append("Quel investissement présente le meilleur compromis coût / carbone sur l'horizon analysé ?")
    if context["categories"]:
        questions.append("Quels sont les principaux postes qui contribuent à mes émissions ?")
        questions.append("Pourquoi mon coût énergétique évolue-t-il ainsi ?")
    if context["plan_action"]:
        questions.append("Quelles sont les trois actions que je devrais prioriser ?")
    if context["ecarts"]:
        questions.append("Où sont mes principaux écarts entre prévision et réalisation ?")
    questions.append("Comment réduire mes émissions sans augmenter significativement mes charges ?")
    return questions[:6]


def _money(context: dict, value: float | None, decimals: int = 0) -> str:
    return format_money(value, context["entreprise"]["devise"], decimals)


def _t(value: float | None, decimals: int = 1) -> str:
    return f"{format_number(value, decimals)} tCO₂e"


def local_answer(question: str, context: dict) -> dict:
    """Réponse structurée sans LLM, strictement fondée sur le contexte calculé."""
    normalized = _normalize(question)
    facts: list[str] = []
    hypotheses: list[str] = []
    recommendations: list[str] = []
    synthesis = context["synthese"]
    currency = context["entreprise"]["devise"]

    if not context["perimetre"]["operations"]:
        return {
            "answer": (
                "**Faits calculés**\n\nAucune opération n'est enregistrée pour cette entreprise. "
                "Il n'est donc pas possible de calculer des dépenses, des émissions ou des écarts.\n\n"
                "**Hypothèses**\n\nAucune.\n\n"
                "**Recommandations**\n\nCommencez par saisir ou importer vos dépenses dans le module "
                "« Analyse financière et carbone »."
            ),
            "mode": "local",
            "facts": ["Aucune opération enregistrée."],
            "hypotheses": [],
            "recommendations": ["Saisir ou importer les opérations de la période analysée."],
        }

    if any(keyword in normalized for keyword in ("investissement", "machine", "tco", "achat", "fournisseur")):
        if not context["investissements"]:
            facts.append("Aucun projet d'investissement n'est enregistré.")
            recommendations.append("Créez un projet dans le comparateur pour analyser le TCO et les émissions.")
        else:
            for project in context["investissements"]:
                facts.append(
                    f"**{project['projet']}** — horizon {project['horizon_annees']} ans, "
                    f"actualisation {format_number(project['taux_actualisation_pct'], 1)} %."
                )
                for option in project["options"]:
                    facts.append(
                        f"- {option['nom']} : TCO {_money(context, option['tco'])}, "
                        f"coût annuel moyen {_money(context, option['cout_annuel'])}, "
                        f"émissions cumulées {_t(option['emissions_t'])} "
                        f"(usage {_t(option['emissions_usage_t'])}, fabrication {_t(option['emissions_fabrication_t'])})."
                    )
            hypotheses.append(
                "Le TCO dépend de l'horizon, du taux d'actualisation, du prix de l'énergie et de la valeur "
                "résiduelle saisis. Les émissions de fabrication ne sont prises en compte que si elles ont été renseignées."
            )
            recommendations.append(
                "Aucune option n'est désignée automatiquement : arbitrez entre surcoût d'acquisition, "
                "économies d'exploitation, émissions d'usage et durée de vie au regard de vos objectifs."
            )
            cheapest = min(
                (option for project in context["investissements"] for option in project["options"]),
                key=lambda item: item["tco"],
            )
            lowest_carbon = min(
                (option for project in context["investissements"] for option in project["options"]),
                key=lambda item: item["emissions_t"],
            )
            if cheapest["nom"] == lowest_carbon["nom"]:
                facts.append(
                    f"Sur ce périmètre, **{cheapest['nom']}** est à la fois le TCO le plus bas et les "
                    "émissions cumulées les plus faibles."
                )
            else:
                facts.append(
                    f"Le TCO le plus bas concerne **{cheapest['nom']}**, tandis que les émissions les plus "
                    f"faibles concernent **{lowest_carbon['nom']}** : il existe donc un compromis à arbitrer."
                )

    elif any(keyword in normalized for keyword in ("emission", "carbone", "co2", "poste")):
        top = sorted(context["categories"], key=lambda item: item["emissions_t"], reverse=True)[:4]
        facts.append(
            f"Émissions estimées sur la période : **{_t(synthesis['emissions_t'])}**, soit environ "
            f"{_t(synthesis['emissions_annuelles_estimees_t'])} en rythme annuel."
        )
        for category in top:
            facts.append(
                f"- {category['categorie']} : {_t(category['emissions_t'])} "
                f"({format_number(category['part_emissions_pct'], 1)} % du total), "
                f"pour {_money(context, category['depense'])} de dépenses."
            )
        quality = context["perimetre"]["qualite_donnees"]
        hypotheses.append(
            f"Couverture des facteurs d'émission : {quality['with_factor']} opération(s) sur {quality['rows']}. "
            f"Part de l'approche physique : {format_number(quality['physical_share_pct'], 0)} % des lignes couvertes."
        )
        recommendations.append(
            "Priorisez les postes qui cumulent une forte part d'émissions et un coût significatif : "
            "c'est là que les gains financiers et carbone peuvent se rejoindre."
        )

    elif any(keyword in normalized for keyword in ("cout", "depense", "energie", "charge", "facture")):
        top = sorted(context["categories"], key=lambda item: item["depense"], reverse=True)[:4]
        facts.append(f"Dépenses analysées : **{_money(context, synthesis['depenses_totales'])}** sur "
                     f"{context['perimetre']['mois_analyses']} mois.")
        for category in top:
            facts.append(
                f"- {category['categorie']} : {_money(context, category['depense'])} "
                f"({format_number(category['part_depense_pct'], 1)} % du total)."
            )
        facts.append(
            f"Coût énergétique (électricité + carburant) : **{_money(context, synthesis['cout_energetique'] + synthesis['cout_carburant'])}**."
        )
        if synthesis["cout_par_tco2e"]:
            facts.append(
                f"Coût moyen rapporté aux émissions : **{_money(context, synthesis['cout_par_tco2e'])} / tCO₂e** "
                "(indicateur de cadrage, non comparable entre secteurs)."
            )
        hypotheses.append(
            "Les dépenses sont annualisées à partir du nombre de mois couverts par la période analysée ; "
            "une période incomplète peut fausser la comparaison."
        )
        recommendations.append(
            "Vérifiez d'abord les postes les plus élevés, puis les postes dont le prix ou le volume a le plus varié."
        )

    elif any(keyword in normalized for keyword in ("action", "reduire", "priorit", "recommand", "amelior")):
        pending = [action for action in context["plan_action"] if action["statut"] != "Réalisée"]
        if pending:
            facts.append(f"{len(pending)} action(s) ne sont pas encore réalisées.")
            for action in sorted(pending, key=lambda item: {"Haute": 0, "Moyenne": 1, "Basse": 2}.get(item["priorite"], 3))[:5]:
                facts.append(
                    f"- [{action['priorite']}] {action['description']} — économie estimée "
                    f"{_money(context, action['economie_potentielle'])}, réduction estimée "
                    f"{_t(action['reduction_carbone_t'])}."
                )
        else:
            facts.append("Aucune action en cours : le plan d'action est vide ou entièrement réalisé.")
        hypotheses.append(
            "Les économies et réductions affichées sont des estimations saisies ou proposées ; elles ne sont pas garanties."
        )
        recommendations.extend(
            [
                "Traiter d'abord les actions à forte économie et faible coût de mise en œuvre.",
                "Pour chaque action, désigner un responsable et une échéance, puis mesurer l'écart réel.",
            ]
        )

    elif any(keyword in normalized for keyword in ("ecart", "performance", "objectif", "prevision", "realisation")):
        measured = [row for row in context["ecarts"] if row.get("actual") is not None]
        if not measured:
            facts.append("Aucune réalisation n'est renseignée dans le suivi des performances.")
            recommendations.append("Renseignez les réalisations mensuelles pour calculer les écarts.")
        else:
            unfavorable = [row for row in measured if row["status"] == "Défavorable"]
            facts.append(
                f"{len(measured)} indicateur(s) mesuré(s), dont {len(unfavorable)} défavorable(s)."
            )
            for row in unfavorable[:5]:
                facts.append(
                    f"- {row['indicator']} ({row['period']}) : prévision {format_number(row['forecast'], 1)}, "
                    f"réalisation {format_number(row['actual'], 1)}, écart {format_number(row['absolute'], 1)}."
                )
            facts.append(
                f"Taux d'objectifs atteints : **{format_number(synthesis['objectifs']['rate_pct'], 0)} %**."
            )
        hypotheses.append(
            "Un écart défavorable signifie une réalisation supérieure à la prévision pour un coût ou une émission, "
            "et inférieure pour une économie."
        )

    else:
        facts.append(
            f"**{context['entreprise']['nom']}** — {_money(context, synthesis['depenses_totales'])} de dépenses "
            f"analysées et {_t(synthesis['emissions_t'])} estimées sur {context['perimetre']['mois_analyses']} mois."
        )
        facts.append(
            f"Économies potentielles du plan d'action : {_money(context, synthesis['economies_potentielles'])} "
            f"(dont {_money(context, synthesis['economies_realisees'])} déjà réalisées)."
        )
        if context["categories"]:
            top_cost = max(context["categories"], key=lambda item: item["depense"])
            top_carbon = max(context["categories"], key=lambda item: item["emissions_t"])
            facts.append(
                f"Premier poste de dépense : {top_cost['categorie']} ({format_number(top_cost['part_depense_pct'], 1)} %). "
                f"Premier poste d'émissions : {top_carbon['categorie']} ({format_number(top_carbon['part_emissions_pct'], 1)} %)."
            )
        recommendations.append("Consultez le comparateur d'investissements et le plan d'action pour passer aux décisions.")

    answer = _render_answer(facts, hypotheses, recommendations, context)
    return {
        "answer": answer,
        "mode": "local",
        "facts": facts,
        "hypotheses": hypotheses,
        "recommendations": recommendations,
    }


def _render_answer(facts: list[str], hypotheses: list[str], recommendations: list[str], context: dict) -> str:
    parts = ["**Faits calculés**", ""]
    parts.extend(facts)
    parts.extend(["", "**Hypothèses**", ""])
    parts.extend(f"- {item}" for item in hypotheses) if hypotheses else parts.append("Aucune hypothèse supplémentaire.")
    parts.extend(["", "**Recommandations**", ""])
    parts.extend(f"- {item}" for item in recommendations) if recommendations else parts.append("Aucune recommandation.")
    parts.extend(
        [
            "",
            "---",
            "*Synthèse déterministe produite à partir des données enregistrées, sans modèle de langage. "
            "Les chiffres proviennent du moteur de calcul de l'application.*",
        ]
    )
    return "\n".join(parts)


def suggest_actions(context: dict) -> list[dict]:
    """Propositions d'actions fondées sur les postes réels, avec hypothèse explicite."""
    suggestions: list[dict] = []
    categories = sorted(context["categories"], key=lambda item: item["emissions_t"] + item["depense"], reverse=True)
    for category in categories[:3]:
        if category["depense"] <= 0 and category["emissions_t"] <= 0:
            continue
        description = RECOMMENDATION_BY_CATEGORY.get(
            category["categorie"],
            "Analyser ce poste et définir un plan de réduction avec les équipes concernées.",
        )
        share = max(category["part_depense_pct"], category["part_emissions_pct"])
        priority = "Haute" if share >= 30 else "Moyenne" if share >= 12 else "Basse"
        suggestions.append(
            {
                "description": description,
                "category": category["categorie"],
                "est_cost": 0.0,
                "fin_savings": round(category["depense"] * 0.05, 2),
                "carbon_reduction_kg": round(category["emissions_t"] * 1000 * 0.05, 2),
                "priority": priority,
                "owner": "",
                "due_date": None,
                "origin": "Suggestion automatique — hypothèse de -5 % à valider",
                "hypothesis": (
                    f"Hypothèse de travail : -5 % sur la dépense et les émissions du poste "
                    f"« {category['categorie']} ». À ajuster avant mise en œuvre."
                ),
            }
        )
    return suggestions


def _normalize(value: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", (value or "").lower())
    return "".join(character for character in text if not unicodedata.combining(character))
