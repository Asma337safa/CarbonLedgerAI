"""Génération des rapports PDF et des exports Excel.

Le PDF est construit avec ReportLab à partir des données calculées (aucune
donnée inventée) : page de couverture, sommaire paginé, tableaux, graphiques,
hypothèses, sources des facteurs, limites et plan d'action.
"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Iterable

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents
from sqlalchemy.orm import Session

from carbonledger.config import COLORS, format_money, format_number
from carbonledger.database import operations as repo
from carbonledger.database.models import Company
from carbonledger.services import insights_service, ledger_service

GREEN = colors.HexColor(COLORS["green"])
NAVY = colors.HexColor(COLORS["navy"])
GOLD = colors.HexColor(COLORS["gold"])
GREY = colors.HexColor("#5B6B7C")
LIGHT = colors.HexColor("#F5F7F7")
BORDER = colors.HexColor("#DDE4E3")
WHITE = colors.white


def build_bundle(session: Session, company: Company) -> dict:
    context = insights_service.build_context(session, company)
    operations = ledger_service.operations_as_dicts(repo.list_operations(session, company.id))
    actions = repo.list_actions(session, company.id)
    scenarios = repo.list_scenarios(session, company.id, limit=20)
    generated = datetime.now()
    period = "Période non renseignée"
    if company.period_start and company.period_end:
        period = f"{company.period_start.strftime('%d/%m/%Y')} – {company.period_end.strftime('%d/%m/%Y')}"
    return {
        "context": context,
        "operations": operations,
        "actions": [
            {
                "description": action.description,
                "categorie": action.category,
                "cout": action.est_cost,
                "economie": action.fin_savings,
                "reduction_t": (action.carbon_reduction_kg or 0.0) / 1000.0,
                "priorite": action.priority,
                "statut": action.status,
                "responsable": action.owner,
                "echeance": action.due_date,
                "origine": action.origin,
            }
            for action in actions
        ],
        "scenarios": [
            {
                "nom": scenario.name,
                "type": scenario.kind,
                "hypotheses": scenario.assumptions,
                "resultats": scenario.results,
                "date": scenario.created_at,
            }
            for scenario in scenarios
        ],
        "generated_at": generated,
        "period_label": period,
        "report_title": f"Rapport financier et carbone — {company.name}",
        "company_name": company.name,
        "is_demo": bool(company.is_demo),
        "currency": company.currency,
    }


# ---------------------------------------------------------------------------
# Styles PDF
# ---------------------------------------------------------------------------

def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "cover_eyebrow": ParagraphStyle(
            "CoverEyebrow", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9,
            textColor=GOLD, leading=14, spaceAfter=6,
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle", parent=base["Title"], fontName="Helvetica-Bold", fontSize=27,
            leading=33, textColor=WHITE, alignment=TA_LEFT, spaceAfter=12,
        ),
        "cover_sub": ParagraphStyle(
            "CoverSub", parent=base["Normal"], fontName="Helvetica", fontSize=12,
            leading=18, textColor=colors.HexColor("#DCEAE6"), spaceAfter=6,
        ),
        "cover_meta": ParagraphStyle(
            "CoverMeta", parent=base["Normal"], fontName="Helvetica", fontSize=9.5,
            leading=15, textColor=colors.HexColor("#C9D8D4"),
        ),
        "h1": ParagraphStyle(
            "CLH1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=15,
            leading=19, textColor=NAVY, spaceBefore=6, spaceAfter=8,
        ),
        "h2": ParagraphStyle(
            "CLH2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11,
            leading=15, textColor=GREEN, spaceBefore=10, spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "CLBody", parent=base["BodyText"], fontName="Helvetica", fontSize=9,
            leading=13.5, textColor=colors.HexColor("#243447"), alignment=TA_JUSTIFY, spaceAfter=5,
        ),
        "small": ParagraphStyle(
            "CLSmall", parent=base["Normal"], fontName="Helvetica", fontSize=7.6,
            leading=10.5, textColor=GREY,
        ),
        "cell": ParagraphStyle(
            "CLCell", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10,
            textColor=colors.HexColor("#243447"),
        ),
        "cell_right": ParagraphStyle(
            "CLCellRight", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10,
            textColor=colors.HexColor("#243447"), alignment=TA_RIGHT,
        ),
        "cell_header": ParagraphStyle(
            "CLCellHeader", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.6,
            leading=10, textColor=WHITE,
        ),
        "cell_bold": ParagraphStyle(
            "CLCellBold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.6,
            leading=10, textColor=NAVY,
        ),
        "toc0": ParagraphStyle(
            "TOC0", fontName="Helvetica-Bold", fontSize=10, leading=17, textColor=NAVY,
        ),
        "toc1": ParagraphStyle(
            "TOC1", fontName="Helvetica", fontSize=8.5, leading=13, textColor=GREY,
            leftIndent=12,
        ),
        "kpi_value": ParagraphStyle(
            "KPIValue", fontName="Helvetica-Bold", fontSize=14, leading=17, textColor=NAVY,
        ),
        "kpi_label": ParagraphStyle(
            "KPILabel", fontName="Helvetica", fontSize=7, leading=9, textColor=GREY,
        ),
    }


def _pdf_text(value) -> str:
    text = "" if value is None else str(value)
    text = (
        text.replace("₂", "2")
        .replace("₀", "0")
        .replace("\u202f", " ")
        .replace("\u00a0", " ")
        .replace("—", "-")
        .replace("’", "'")
    )
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _pdf_plain(value) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("₂", "2")
        .replace("₀", "0")
        .replace("\u202f", " ")
        .replace("\u00a0", " ")
        .replace("—", "-")
        .replace("’", "'")
    )


class _ReportDoc(BaseDocTemplate):
    def __init__(self, buffer, company_name: str, **kwargs):
        super().__init__(buffer, pagesize=A4, **kwargs)
        self.company_name = company_name
        width, height = A4
        cover_frame = Frame(24 * mm, 24 * mm, width - 48 * mm, height - 48 * mm, id="cover")
        body_frame = Frame(20 * mm, 20 * mm, width - 40 * mm, height - 36 * mm, id="body")
        self.addPageTemplates(
            [
                PageTemplate(id="cover", frames=[cover_frame], onPage=self._draw_cover),
                PageTemplate(id="main", frames=[body_frame], onPage=self._draw_footer),
            ]
        )

    def _draw_cover(self, canvas, doc):
        width, height = A4
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        canvas.setFillColor(GREEN)
        canvas.rect(0, 0, width, height * 0.42, fill=1, stroke=0)
        canvas.setFillColor(GOLD)
        canvas.rect(0, height * 0.42, width, 3, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor("#0E3B3A"))
        canvas.circle(width - 30 * mm, height - 35 * mm, 42 * mm, fill=1, stroke=0)
        canvas.restoreState()

    def _draw_footer(self, canvas, doc):
        width, _ = A4
        canvas.saveState()
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(20 * mm, 14 * mm, width - 20 * mm, 14 * mm)
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(GREY)
        canvas.drawString(20 * mm, 9.5 * mm, _pdf_text(f"{self.company_name} · CarbonLedger AI"))
        canvas.drawRightString(width - 20 * mm, 9.5 * mm, f"Page {doc.page}")
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if not isinstance(flowable, Paragraph):
            return
        style = flowable.style.name
        if style == "CLH1":
            self.notify("TOCEntry", (0, _pdf_plain(flowable.getPlainText()), self.page))
        elif style == "CLH2":
            self.notify("TOCEntry", (1, _pdf_plain(flowable.getPlainText()), self.page))


def _table(header: list[str], rows: list[list], widths: list[float], styles: dict,
           right_columns: Iterable[int] = ()) -> Table:
    right = set(right_columns)
    data = [[Paragraph(_pdf_text(cell), styles["cell_header"]) for cell in header]]
    for row in rows:
        data.append(
            [
                Paragraph(_pdf_text(cell), styles["cell_right"] if index in right else styles["cell"])
                for index, cell in enumerate(row)
            ]
        )
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREEN),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#FAFCFB")]),
    ]
    table.setStyle(TableStyle(commands))
    return table


def _kpi_table(items: list[tuple[str, str]], styles: dict, columns: int = 3) -> Table:
    cells = [[Paragraph(f"<b>{_pdf_text(value)}</b>", styles["kpi_value"]), Paragraph(_pdf_text(label), styles["kpi_label"])]
             for label, value in items]
    while len(cells) % columns:
        cells.append([Paragraph("", styles["kpi_value"]), Paragraph("", styles["kpi_label"])])
    rows = []
    for index in range(0, len(cells), columns):
        chunk = cells[index : index + columns]
        rows.append([item for pair in chunk for item in pair])
    widths = [42 * mm, 12 * mm] * columns
    table = Table(rows, colWidths=widths, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FBFDFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _chart(labels: list[str], values: list[float], width: float, height: float,
           horizontal: bool = True, color=GREEN) -> Drawing:
    drawing = Drawing(width, height)
    if not labels:
        return drawing
    chart = HorizontalBarChart() if horizontal else VerticalBarChart()
    chart.width = width - 4
    chart.height = height - 8
    chart.data = [list(values)]
    chart.categoryAxis.categoryNames = [_pdf_plain(label)[:26] for label in labels]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 6.5
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 6.5
    chart.valueAxis.valueMin = 0
    chart.bars[0].fillColor = color
    chart.bars[0].strokeColor = None
    if not horizontal:
        chart.categoryAxis.labels.angle = 35
        chart.categoryAxis.labels.boxAnchor = "ne"
        chart.categoryAxis.labels.dy = -3
    drawing.add(chart)
    return drawing


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def render_pdf(bundle: dict, include_operations: bool = True) -> bytes:
    context = bundle["context"]
    company = context["entreprise"]
    synthesis = context["synthese"]
    currency = bundle["currency"]
    styles = _styles()
    buffer = BytesIO()
    doc = _ReportDoc(buffer, bundle["company_name"], title=bundle["report_title"], author="CarbonLedger AI")

    story: list = []
    logo_path = company.get("logo_path")
    logo_added = False
    if logo_path and Path(logo_path).exists():
        try:
            logo = Image(logo_path)
            ratio = min((46 * mm) / logo.imageWidth, (22 * mm) / logo.imageHeight)
            logo.drawWidth = logo.imageWidth * ratio
            logo.drawHeight = logo.imageHeight * ratio
            logo.hAlign = "LEFT"
            story.append(logo)
            story.append(Spacer(1, 12 * mm))
            logo_added = True
        except Exception:
            logo_added = False
    if not logo_added:
        story.append(Spacer(1, 52 * mm))
    story.append(Paragraph("CARBONLEDGER AI · RAPPORT DE PILOTAGE", styles["cover_eyebrow"]))
    story.append(Paragraph(_pdf_text("Performance financière et environnementale"), styles["cover_title"]))
    story.append(HRFlowable(width="38%", thickness=2, color=GOLD, spaceBefore=2, spaceAfter=14, hAlign="LEFT"))
    story.append(Paragraph(_pdf_text(company["nom"]), styles["cover_sub"]))
    story.append(Paragraph(_pdf_text(bundle["period_label"]), styles["cover_meta"]))
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(_pdf_text(f"Secteur : {company.get('secteur') or 'non renseigné'} · Pays : {company.get('pays') or 'non renseigné'}"), styles["cover_meta"]))
    story.append(Paragraph(_pdf_text(f"Devise : {currency} · Généré le {bundle['generated_at'].strftime('%d/%m/%Y à %H:%M')}"), styles["cover_meta"]))
    if bundle["is_demo"]:
        story.append(Spacer(1, 6 * mm))
        story.append(
            Paragraph(
                "JEU DE DÉMONSTRATION — données fictives, ne pas présenter comme des résultats réels.",
                ParagraphStyle("Demo", parent=styles["cover_meta"], fontName="Helvetica-Bold", textColor=GOLD),
            )
        )
    story.append(Spacer(1, 42 * mm))
    story.append(
        Paragraph(
            "Document généré automatiquement à partir des données enregistrées. Les calculs sont réalisés "
            "par le moteur financier et le moteur carbone de l'application. Les facteurs d'émission et leurs "
            "sources sont documentés dans le rapport ; les estimations ne constituent pas des mesures exactes.",
            ParagraphStyle("CoverNote", parent=styles["cover_meta"], fontSize=7.8, leading=11.5),
        )
    )
    story.append(NextPageTemplate("main"))
    story.append(PageBreak())

    toc = TableOfContents()
    toc.levelStyles = [styles["toc0"], styles["toc1"]]
    toc.dotsMinLevel = 0
    story.append(Paragraph("Sommaire", styles["h1"]))
    story.append(Spacer(1, 3 * mm))
    story.append(toc)
    story.append(PageBreak())

    # 1. Entreprise
    story.append(Paragraph("1. Présentation de l'entreprise", styles["h1"]))
    rows = [
        ["Nom", company["nom"]],
        ["Secteur", company.get("secteur") or "Non renseigné"],
        ["Pays", company.get("pays") or "Non renseigné"],
        ["Taille", company.get("taille") or "Non renseignée"],
        ["Devise", currency],
        ["Activité principale", company.get("activite") or "Non renseignée"],
        ["Objectif financier", company.get("objectif_financier") or "Non renseigné"],
        ["Objectif environnemental", company.get("objectif_environnemental") or "Non renseigné"],
    ]
    story.append(_table(["Élément", "Valeur"], rows, [42 * mm, 128 * mm], styles))
    story.append(Spacer(1, 4 * mm))

    # 2. Périmètre
    story.append(Paragraph("2. Périmètre et période analysée", styles["h1"]))
    quality = context["perimetre"]["qualite_donnees"]
    story.append(
        Paragraph(
            _pdf_text(
                f"La période analysée est {bundle['period_label']}, soit {context['perimetre']['mois_analyses']} mois. "
                f"{quality['rows']} opération(s) sont enregistrées, dont {quality['with_factor']} couvertes par un "
                f"facteur d'émission. L'approche physique représente {format_number(quality['physical_share_pct'], 0)} % "
                f"des lignes couvertes et l'approche monétaire {quality['monetary']} ligne(s)."
            ),
            styles["body"],
        )
    )
    story.append(
        Paragraph(
            _pdf_text(
                "Les montants sont exprimés dans la devise de l'entreprise. Les dépenses en devises étrangères "
                "sont converties au taux saisi lors de l'enregistrement."
            ),
            styles["small"],
        )
    )

    # 3. Synthèse financière
    story.append(Paragraph("3. Synthèse financière", styles["h1"]))
    story.append(
        _kpi_table(
            [
                ("Dépenses analysées", format_money(synthesis["depenses_totales"], currency)),
                ("Coût énergétique", format_money(synthesis["cout_energetique"] + synthesis["cout_carburant"], currency)),
                ("Maintenance", format_money(synthesis["cout_maintenance"], currency)),
                ("TCO minimum cumulé", format_money(synthesis["tco_minimum_cumule"], currency)),
                ("Économies potentielles", format_money(synthesis["economies_potentielles"], currency)),
                ("Économies réalisées", format_money(synthesis["economies_realisees"], currency)),
            ],
            styles,
        )
    )
    story.append(Spacer(1, 4 * mm))
    if context["evolution_mensuelle"]:
        story.append(
            _chart(
                [row["mois"] for row in context["evolution_mensuelle"]],
                [row["depense"] for row in context["evolution_mensuelle"]],
                165 * mm, 50 * mm, horizontal=False, color=GREEN,
            )
        )
        story.append(Paragraph("Évolution mensuelle des dépenses analysées (devise de l'entreprise).", styles["small"]))
    story.append(Spacer(1, 3 * mm))
    if context["categories"]:
        rows = [
            [category["categorie"], format_money(category["depense"], currency),
             format_number(category["part_depense_pct"], 1) + " %"]
            for category in context["categories"]
        ]
        story.append(_table(["Catégorie", "Dépense", "Part"], rows, [95 * mm, 45 * mm, 30 * mm], styles, right_columns=(1, 2)))

    # 4. Synthèse environnementale
    story.append(Paragraph("4. Synthèse environnementale", styles["h1"]))
    story.append(
        _kpi_table(
            [
                ("Émissions estimées", f"{format_number(synthesis['emissions_t'], 1)} tCO2e"),
                ("Émissions annualisées", f"{format_number(synthesis['emissions_annuelles_estimees_t'], 1)} tCO2e"),
                ("Réduction potentielle", f"{format_number(synthesis['reduction_carbone_potentielle_t'], 1)} tCO2e"),
            ],
            styles,
        )
    )
    story.append(Spacer(1, 4 * mm))
    if context["categories"]:
        story.append(
            _chart(
                [category["categorie"] for category in context["categories"]],
                [category["emissions_t"] for category in context["categories"]],
                165 * mm, 50 * mm, horizontal=True, color=GOLD,
            )
        )
        story.append(Paragraph("Émissions estimées par catégorie (tCO2e).", styles["small"]))
        rows = [
            [category["categorie"], format_number(category["emissions_t"], 2),
             format_number(category["part_emissions_pct"], 1) + " %"]
            for category in context["categories"]
        ]
        story.append(_table(["Catégorie", "Émissions (tCO2e)", "Part"], rows, [95 * mm, 45 * mm, 30 * mm], styles, right_columns=(1, 2)))
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            _pdf_text(
                "Les émissions sont calculées par le moteur carbone à partir des quantités et des facteurs documentés. "
                "Elles ne constituent pas une mesure directe et ne couvrent pas nécessairement le cycle de vie complet."
            ),
            styles["small"],
        )
    )

    # 5. Indicateurs
    story.append(Paragraph("5. Principaux indicateurs de pilotage", styles["h1"]))
    objectives = synthesis["objectifs"]
    rows = [
        ["Projets d'investissement analysés", str(synthesis["projets_investissement"])],
        ["Options comparées", str(synthesis["options_investissement"])],
        ["Actions prioritaires ouvertes", str(synthesis["actions_prioritaires"])],
        ["Actions réalisées", f"{synthesis['actions_realisees']} / {synthesis['actions_total']}"],
        ["Objectifs mesurés atteints", f"{objectives['achieved']} / {objectives['measured']}" if objectives["measured"] else "Non mesuré"],
        ["Taux d'objectifs atteints", f"{format_number(objectives['rate_pct'], 0)} %" if objectives["rate_pct"] is not None else "Non mesuré"],
        ["Coût par tCO2e", format_money(synthesis["cout_par_tco2e"], currency) if synthesis["cout_par_tco2e"] else "Non calculable"],
    ]
    story.append(_table(["Indicateur", "Valeur"], rows, [110 * mm, 60 * mm], styles, right_columns=(1,)))

    # 6. Investissements
    story.append(Paragraph("6. Comparaison des investissements", styles["h1"]))
    if not context["investissements"]:
        story.append(Paragraph("Aucun projet d'investissement n'est enregistré.", styles["body"]))
    for project in context["investissements"]:
        story.append(
            Paragraph(
                _pdf_text(
                    f"{project['projet']} — horizon {project['horizon_annees']} ans, "
                    f"actualisation {format_number(project['taux_actualisation_pct'], 1)} %"
                ),
                styles["h2"],
            )
        )
        rows = [
            [
                option["nom"],
                format_money(option["tco"], currency),
                format_money(option["tco_actualise"], currency),
                format_number(option["emissions_t"], 2),
                format_number(option["emissions_usage_t"], 2),
                format_number(option["emissions_fabrication_t"], 2),
            ]
            for option in project["options"]
        ]
        story.append(
            _table(
                ["Option", "TCO", "TCO actualisé", "Émissions totales (t)", "dont usage", "dont fabrication"],
                rows,
                [48 * mm, 26 * mm, 28 * mm, 24 * mm, 20 * mm, 22 * mm],
                styles,
                right_columns=(1, 2, 3, 4, 5),
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            Paragraph(
                _pdf_text(
                    "Aucune option n'est désignée automatiquement comme meilleure : le choix dépend du prix, "
                    "des émissions, de la durée de vie et des objectifs de l'entreprise. Le TCO actualisé repose "
                    "sur les flux et le taux indiqués."
                ),
                styles["small"],
            )
        )
        story.append(Spacer(1, 3 * mm))

    # 7. Hypothèses
    story.append(Paragraph("7. Hypothèses utilisées", styles["h1"]))
    rows = [
        ["Période analysée", bundle["period_label"]],
        ["Mois couverts", str(context["perimetre"]["mois_analyses"])],
        ["Annualisation", "Dépenses et émissions ramenées à 12 mois à partir des mois couverts"],
        ["Approche carbone", "Physique lorsque la quantité et l'unité sont disponibles ; monétaire sinon"],
        ["Incertitudes", "Reprises du facteur lorsqu'elles sont documentées ; sinon non quantifiées"],
    ]
    for project in context["investissements"]:
        rows.append(
            [
                f"Investissement — {project['projet']}",
                f"Horizon {project['horizon_annees']} ans ; actualisation {format_number(project['taux_actualisation_pct'], 1)} % ; "
                "remplacements comptés si l'horizon dépasse la durée de vie",
            ]
        )
    for scenario in bundle["scenarios"][:5]:
        assumptions = scenario.get("hypotheses") or {}
        summary = ", ".join(
            f"{key} = {value}" for key, value in assumptions.items()
            if isinstance(value, (int, float)) and value
        ) or "aucune variation"
        rows.append([f"Scénario — {scenario['nom']}", summary])
    story.append(_table(["Hypothèse", "Valeur"], rows, [55 * mm, 115 * mm], styles))

    # 8. Sources des facteurs
    story.append(Paragraph("8. Sources des facteurs d'émission", styles["h1"]))
    factors = context.get("facteurs_utilises") or []
    if factors:
        rows = [
            [
                factor["nom"],
                f"{format_number(factor['valeur'], 4)} {factor['unite']}",
                factor.get("source") or "Non renseignée",
                f"± {format_number(factor['incertitude_pct'], 0)} %" if factor.get("incertitude_pct") is not None else "Non quantifiée",
            ]
            for factor in factors
        ]
        story.append(_table(["Facteur", "Valeur", "Source", "Incertitude"], rows, [52 * mm, 30 * mm, 65 * mm, 23 * mm], styles))
    else:
        story.append(Paragraph("Aucun facteur d'émission n'a été utilisé pour les opérations enregistrées.", styles["body"]))
    story.append(Spacer(1, 2 * mm))
    story.append(
        Paragraph(
            _pdf_text(
                "Les valeurs doivent être vérifiées dans l'édition en cours de la source citée avant tout usage "
                "réglementaire. Les facteurs marqués « Faible » sont des ordres de grandeur."
            ),
            styles["small"],
        )
    )

    # 9. Limites
    story.append(Paragraph("9. Incertitudes et limites", styles["h1"]))
    for limitation in context.get("limites") or []:
        story.append(Paragraph(f"• {_pdf_text(limitation)}", styles["body"]))
    if quality["monetary"]:
        story.append(
            Paragraph(
                _pdf_text(
                    "L'approche monétaire applique un ratio économique aux dépenses : elle est utile pour un premier "
                    "cadrage mais ne remplace pas une mesure physique. Les résultats des deux approches ne doivent pas "
                    "être présentés comme de précision équivalente."
                ),
                styles["body"],
            )
        )
    if quality["missing_factor"]:
        story.append(
            Paragraph(
                _pdf_text(
                    f"{quality['missing_factor']} opération(s) sans facteur d'émission ne contribuent pas au total carbone. "
                    "Le total est donc un minorant tant que ces lignes ne sont pas complétées."
                ),
                styles["body"],
            )
        )

    # 10. Recommandations
    story.append(Paragraph("10. Recommandations", styles["h1"]))
    recommendations = _recommendations(context)
    for item in recommendations:
        story.append(Paragraph(f"• {_pdf_text(item)}", styles["body"]))
    story.append(
        Paragraph(
            _pdf_text(
                "Ces recommandations sont des propositions fondées sur les données disponibles. Elles ne constituent "
                "ni une garantie de résultat ni un conseil financier personnalisé."
            ),
            styles["small"],
        )
    )

    # 11. Plan d'action
    story.append(Paragraph("11. Plan d'action", styles["h1"]))
    actions = bundle["actions"]
    if actions:
        rows = [
            [
                action["description"],
                action["priorite"],
                action["statut"],
                format_money(action["cout"], currency),
                format_money(action["economie"], currency),
                format_number(action["reduction_t"], 2),
                action["responsable"] or "Non affecté",
                action["echeance"].strftime("%d/%m/%Y") if action["echeance"] else "—",
            ]
            for action in actions
        ]
        story.append(
            _table(
                ["Action", "Priorité", "Statut", "Coût", "Économie estimée", "Réduction (t)", "Responsable", "Échéance"],
                rows,
                [44 * mm, 14 * mm, 16 * mm, 18 * mm, 21 * mm, 16 * mm, 21 * mm, 15 * mm],
                styles,
                right_columns=(3, 4, 5),
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            Paragraph(
                "Les économies et réductions sont des estimations, pas des résultats garantis.",
                styles["small"],
            )
        )
    else:
        story.append(Paragraph("Aucune action n'est enregistrée.", styles["body"]))

    if include_operations and bundle["operations"]:
        story.append(PageBreak())
        story.append(Paragraph("Annexe — Détail des opérations", styles["h1"]))
        rows = []
        for operation in bundle["operations"][:250]:
            rows.append(
                [
                    operation["period"].strftime("%d/%m/%Y") if operation.get("period") else "—",
                    operation["designation"],
                    operation["category"],
                    format_money(operation["amount_company"], currency),
                    format_number((operation["emissions_kg"] or 0) / 1000.0, 2) if operation.get("emissions_kg") is not None else "n.d.",
                    operation.get("factor_name") or "Aucun facteur",
                ]
            )
        story.append(
            _table(
                ["Date", "Désignation", "Catégorie", "Montant", "Émissions (t)", "Facteur"],
                rows,
                [19 * mm, 47 * mm, 28 * mm, 22 * mm, 18 * mm, 36 * mm],
                styles,
                right_columns=(3, 4),
            )
        )
        if len(bundle["operations"]) > 250:
            story.append(Paragraph(f"Seules les 250 premières lignes sur {len(bundle['operations'])} sont affichées.", styles["small"]))

    doc.multiBuild(story)
    return buffer.getvalue()


def _recommendations(context: dict) -> list[str]:
    synthesis = context["synthese"]
    currency = context["entreprise"]["devise"]
    recommendations: list[str] = []
    if context["categories"]:
        top_cost = max(context["categories"], key=lambda item: item["depense"])
        top_carbon = max(context["categories"], key=lambda item: item["emissions_t"])
        recommendations.append(
            f"Concentrer l'analyse sur « {top_cost['categorie']} » ({format_number(top_cost['part_depense_pct'], 1)} % "
            f"des dépenses) et « {top_carbon['categorie']} » ({format_number(top_carbon['part_emissions_pct'], 1)} % "
            "des émissions), où les leviers financiers et carbone peuvent se rejoindre."
        )
    pending = [action for action in context["plan_action"] if action["statut"] != "Réalisée"]
    if pending:
        high = [action for action in pending if action["priorite"] == "Haute"]
        recommendations.append(
            f"Traiter en priorité les {len(high)} action(s) de priorité haute, en commençant par les plus faibles "
            "coûts de mise en œuvre et les économies les plus robustes."
        )
    if context["investissements"]:
        recommendations.append(
            "Arbitrer les investissements sur le TCO, les émissions d'usage et de fabrication, la durée de vie et "
            "les objectifs de l'entreprise ; aucune option n'est optimale sur tous les critères."
        )
    quality = context["perimetre"]["qualite_donnees"]
    if quality["missing_factor"] or quality["monetary"]:
        recommendations.append(
            "Fiabiliser les données : compléter les facteurs manquants et privilégier les quantités physiques pour "
            "les postes significatifs."
        )
    if not recommendations:
        recommendations.append(
            "Commencer par enregistrer des opérations et un projet d'investissement pour produire une analyse exploitable."
        )
    return recommendations


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def export_excel(bundle: dict) -> bytes:
    context = bundle["context"]
    company = context["entreprise"]
    currency = bundle["currency"]
    synthesis = context["synthese"]

    workbook = Workbook()
    workbook.remove(workbook.active)

    _sheet(workbook, "Entreprise", ["Élément", "Valeur"], [
        ["Nom", company["nom"]],
        ["Secteur", company.get("secteur") or ""],
        ["Pays", company.get("pays") or ""],
        ["Taille", company.get("taille") or ""],
        ["Devise", currency],
        ["Activité principale", company.get("activite") or ""],
        ["Période", bundle["period_label"]],
        ["Objectif financier", company.get("objectif_financier") or ""],
        ["Objectif environnemental", company.get("objectif_environnemental") or ""],
        ["Jeu de démonstration", "Oui" if company.get("jeu_de_demonstration") else "Non"],
        ["Généré le", bundle["generated_at"].strftime("%d/%m/%Y %H:%M")],
    ], widths=[30, 90])

    _sheet(workbook, "Synthèse", ["Indicateur", "Valeur", "Unité"], [
        ["Dépenses analysées", synthesis["depenses_totales"], currency],
        ["Dépenses annualisées estimées", synthesis["depenses_annuelles_estimees"], currency],
        ["Coût énergétique", synthesis["cout_energetique"], currency],
        ["Coût carburant", synthesis["cout_carburant"], currency],
        ["Coût maintenance", synthesis["cout_maintenance"], currency],
        ["Émissions estimées", synthesis["emissions_t"], "tCO2e"],
        ["Émissions annualisées estimées", synthesis["emissions_annuelles_estimees_t"], "tCO2e"],
        ["Coût par tCO2e", synthesis["cout_par_tco2e"], currency],
        ["TCO minimum cumulé", synthesis["tco_minimum_cumule"], currency],
        ["Économies potentielles", synthesis["economies_potentielles"], currency],
        ["Économies réalisées", synthesis["economies_realisees"], currency],
        ["Réduction carbone potentielle", synthesis["reduction_carbone_potentielle_t"], "tCO2e"],
        ["Actions prioritaires", synthesis["actions_prioritaires"], "nombre"],
        ["Actions réalisées", synthesis["actions_realisees"], "nombre"],
    ], widths=[42, 20, 12])

    operation_rows = [
        [
            operation["period"].isoformat() if operation.get("period") else "",
            operation["designation"],
            operation["category"],
            operation.get("supplier") or "",
            operation["amount"],
            operation["currency"],
            operation["amount_company"],
            operation.get("quantity"),
            operation.get("unit") or "",
            operation.get("method"),
            operation.get("factor_name") or "",
            operation.get("factor_value"),
            operation.get("factor_unit") or "",
            operation.get("factor_source") or "",
            operation.get("factor_uncertainty_pct"),
            operation.get("emissions_kg"),
            (operation.get("emissions_kg") or 0) / 1000.0 if operation.get("emissions_kg") is not None else None,
            operation.get("notes") or "",
        ]
        for operation in bundle["operations"]
    ]
    _sheet(
        workbook,
        "Opérations",
        [
            "Période", "Désignation", "Catégorie", "Fournisseur", "Montant", "Devise", "Montant devise entreprise",
            "Quantité", "Unité", "Méthode", "Facteur", "Valeur facteur", "Unité facteur", "Source facteur",
            "Incertitude (%)", "Émissions (kgCO2e)", "Émissions (tCO2e)", "Notes",
        ],
        operation_rows,
        widths=[12, 34, 24, 24, 14, 8, 20, 12, 10, 12, 40, 14, 18, 42, 12, 18, 14, 30],
        number_formats={"E": "#,##0.00", "G": "#,##0.00", "P": "#,##0.00", "Q": "#,##0.00"},
    )

    factor_rows = [
        [factor["nom"], factor["valeur"], factor["unite"], factor.get("source") or "", factor.get("incertitude_pct")]
        for factor in context.get("facteurs_utilises") or []
    ]
    _sheet(workbook, "Facteurs utilisés", ["Facteur", "Valeur", "Unité", "Source", "Incertitude (%)"], factor_rows, widths=[45, 12, 18, 55, 14])

    investment_rows = []
    for project in context["investissements"]:
        for option in project["options"]:
            investment_rows.append(
                [
                    project["projet"], project["horizon_annees"], project["taux_actualisation_pct"],
                    option["nom"], option["tco"], option["tco_actualise"], option["cout_annuel"],
                    option["emissions_t"], option["emissions_usage_t"], option["emissions_fabrication_t"],
                    option["remplacements"],
                ]
            )
    _sheet(
        workbook, "Investissements",
        ["Projet", "Horizon (ans)", "Actualisation (%)", "Option", "TCO", "TCO actualisé", "Coût annuel moyen",
         "Émissions totales (t)", "dont usage (t)", "dont fabrication (t)", "Remplacements"],
        investment_rows,
        widths=[32, 12, 14, 34, 16, 16, 18, 18, 15, 18, 14],
        number_formats={"E": "#,##0", "F": "#,##0", "G": "#,##0", "H": "#,##0.00", "I": "#,##0.00", "J": "#,##0.00"},
    )

    scenario_rows = []
    for scenario in bundle["scenarios"]:
        assumptions = scenario.get("hypotheses") or {}
        results = scenario.get("resultats") or {}
        scenario_rows.append(
            [
                scenario["nom"], scenario["type"],
                scenario["date"].strftime("%d/%m/%Y") if scenario.get("date") else "",
                assumptions.get("energy_price_pct"), assumptions.get("fuel_price_pct"),
                assumptions.get("production_volume_pct"), assumptions.get("energy_consumption_pct"),
                assumptions.get("material_price_pct"), assumptions.get("emission_factor_pct"),
                assumptions.get("duration_years"), assumptions.get("carbon_price_per_t"),
                results.get("cost_with_carbon"), results.get("emissions_total_kg"),
                results.get("delta_cost"), results.get("delta_emissions_kg"),
            ]
        )
    _sheet(
        workbook, "Simulations",
        ["Nom", "Type", "Date", "Prix électricité (%)", "Prix carburants (%)", "Volume (%)",
         "Consommation (%)", "Matières (%)", "Facteurs émission (%)", "Durée (ans)",
         "Prix carbone (t)", "Coût avec carbone", "Émissions (kg)", "Écart coût", "Écart émissions (kg)"],
        scenario_rows,
        widths=[26, 14, 12, 18, 18, 12, 16, 14, 18, 12, 16, 18, 16, 14, 20],
    )

    variance_rows = [
        [
            row["period"], row["indicator"], row["unit"], row["forecast"], row["actual"],
            row["absolute"], row["relative_pct"], row["status"],
        ]
        for row in context.get("ecarts") or []
    ]
    _sheet(
        workbook, "Écarts",
        ["Période", "Indicateur", "Unité", "Prévision", "Réalisation", "Écart absolu", "Écart relatif (%)", "Statut"],
        variance_rows,
        widths=[12, 24, 10, 14, 14, 14, 16, 14],
        number_formats={"D": "#,##0.00", "E": "#,##0.00", "F": "#,##0.00", "G": "#,##0.0"},
    )

    action_rows = [
        [
            action["description"], action["categorie"], action["priorite"], action["statut"],
            action["cout"], action["economie"], action["reduction_t"], action["responsable"] or "",
            action["echeance"].isoformat() if action.get("echeance") else "", action.get("origine") or "",
        ]
        for action in bundle["actions"]
    ]
    _sheet(
        workbook, "Plan d'action",
        ["Action", "Catégorie", "Priorité", "Statut", "Coût estimé", "Économie potentielle",
         "Réduction carbone (t)", "Responsable", "Échéance", "Origine"],
        action_rows,
        widths=[48, 24, 10, 12, 14, 18, 18, 22, 12, 32],
        number_formats={"E": "#,##0", "F": "#,##0", "G": "#,##0.00"},
    )

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _sheet(workbook: Workbook, title: str, header: list[str], rows: list[list],
           widths: list[int] | None = None, number_formats: dict[str, str] | None = None) -> None:
    worksheet = workbook.create_sheet(title=title[:31])
    worksheet.append(header)
    header_fill = PatternFill("solid", fgColor="0B5D4F")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    thin = Side(style="thin", color="DDE4E3")
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    worksheet.row_dimensions[1].height = 30
    for row in rows:
        worksheet.append(row)
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    if widths:
        for index, width in enumerate(widths, start=1):
            worksheet.column_dimensions[get_column_letter(index)].width = width
    for row in worksheet.iter_rows(min_row=2):
        for cell in row:
            cell.border = Border(bottom=thin)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    if number_formats:
        for column, number_format in number_formats.items():
            for cell in worksheet[column][1:]:
                cell.number_format = number_format
