"""Exports d'une révision de rapport : CSV (machine), XLSX (tableur) et PDF (lecture). Générés à partir des chiffres STOCKÉS du rapport, jamais recalculés ici.

Chaque fichier porte la période, le fuseau, la révision, l'exécution et la version de `curated` : un export se relie toujours à son instantané. Les montants sont écrits en
centimes (exacts) ET en euros (lecture). Aucune bibliothèque n'est chargée tant qu'un format n'est pas demandé : un environnement sans reportlab produit quand même le CSV et le XLSX.
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime
from typing import Any

from .periods import TZ


def euros(cents: int | None, symbol: bool = True) -> str:
    """1234567 -> « 12 345,67 € » (espace ordinaire : les polices standard du PDF n'ont pas l'espace fine insécable)."""
    if cents is None:
        return "n/a"
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(int(cents)), 100)
    return f"{sign}{whole:,}".replace(",", " ") + f",{frac:02d}" + (" €" if symbol else "")


def local_time(value: Any) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.astimezone(TZ).strftime("%d/%m/%Y %H:%M")


def basename(report: dict[str, Any]) -> str:
    return f"ca-hebdomadaire-{report['week_label']}-rev{report['revision']}"


def _identity_lines(r: dict[str, Any]) -> list[tuple[str, str]]:
    return [("Semaine", f"{r['week_label']} (lundi {r['week_start']})"), ("Fuseau", r["tz"]),
            ("Période", f"du {local_time(r['period_start'])} inclus au {local_time(r['period_end'])} exclu (heure de Paris)"),
            ("Révision", str(r["revision"])), ("Calculé le", local_time(r["computed_at"])),
            ("Données ingérées jusqu'au", local_time(r["data_fresh_until"]) if r.get("data_fresh_until") else "inconnu"),
            ("Version de calcul", r["calc_version"]), ("Version de curated lue", str(r["curated_version"])), ("Exécution", r["run_id"]), ("Devise", r["currency"])]


def headline_rows(r: dict[str, Any]) -> list[tuple[str, str, int | None, str]]:
    """(libellé, clé, valeur, unité) : la même liste alimente les trois formats, pour qu'ils ne puissent pas diverger."""
    return [("CA payé brut", "gross_paid_cents", r["gross_paid_cents"], "cents"), ("Remboursements", "refunds_cents", r["refunds_cents"], "cents"),
            ("Encaissements nets", "net_cash_cents", r["net_cash_cents"], "cents"), ("Ventes de la semaine (commandes créées et payées)", "sales_cents", r["sales_cents"], "cents"),
            ("Commandes payées", "paid_orders", r["paid_orders"], "count"), ("Commandes créées", "created_orders", r["created_orders"], "count"),
            ("Panier moyen", "avg_basket_cents", r["avg_basket_cents"], "cents"), ("Tentatives refusées (exclues)", "declined_attempts", r["declined_attempts"], "count")]


# ---- CSV -----------------------------------------------------------------------------------------------------------------------------------------
def build_csv(r: dict[str, Any]) -> bytes:
    """Format long « section, clé, indicateur, valeur, unité » : lisible par n'importe quel outil, sans cellule fusionnée."""
    d = r["detail"]
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["section", "cle", "indicateur", "valeur", "unite"])
    for k, v in _identity_lines(r):
        w.writerow(["identite", k, k, v, "texte"])
    for label, key, value, unit in headline_rows(r):
        w.writerow(["synthese", key, label, "" if value is None else value, unit])
    for day in d["daily"]:
        for key, unit in (("gross_cents", "cents"), ("refund_cents", "cents"), ("net_cash_cents", "cents"), ("paid_orders", "count")):
            w.writerow(["jour", day["day"], key, day[key], unit])
    for p in d["providers"]:
        for key, unit in (("gross_cents", "cents"), ("gross_count", "count"), ("refund_cents", "cents"), ("refund_count", "count")):
            w.writerow(["moyen_de_paiement", p["provider"], key, p[key], unit])
    comp = d["comparison"]
    if comp.get("available"):
        for key in ("gross_paid_cents", "refunds_cents", "net_cash_cents", "sales_cents", "paid_orders"):
            c = comp[key]
            w.writerow(["comparaison", key, "semaine precedente", c["previous"], "cents" if key.endswith("cents") else "count"])
            w.writerow(["comparaison", key, "ecart", c["delta"], "cents" if key.endswith("cents") else "count"])
            w.writerow(["comparaison", key, "ecart en pourcentage", "" if c["percent"] is None else c["percent"], "percent" if c["percent"] is not None else "non defini"])
    q = d["quality"]
    for k, v in (("doublons paiements ecartes", q["duplicates_removed"]["payments"]), ("doublons remboursements ecartes", q["duplicates_removed"]["refunds"]),
                 ("evenements tardifs", q["late_events"]), ("evenements en quarantaine", q["quarantined_events"]), ("evenements synthetiques exclus", q["synthetic_excluded"])):
        w.writerow(["qualite", k, k, v, "count"])
    for k, v in (("paiements rattaches par identifiant durable", q["matching"]["payments"]["correlation"]), ("paiements rattaches par la regle de date", q["matching"]["payments"]["date_rule"]),
                 ("paiements sans commande connue", q["matching"]["payments"]["none"]), ("remboursements rattaches par identifiant de paiement", q["matching"]["refunds"]["payment_id"]),
                 ("remboursements rattaches par la regle de date", q["matching"]["refunds"]["date_rule"])):
        w.writerow(["rattachement", k, k, v, "count"])
    for a in q["anomalies"]:
        w.writerow(["anomalie", a["code"], a["message"], a.get("count", ""), "count"])
    rep = d["pilotage"]["repairs"]
    for k in ("requested", "accepted", "completed", "cancelled"):
        w.writerow(["pilotage_reparations", k, k, rep.get(k, 0), "count"])
    snap = d["pilotage"]["snapshot"]
    w.writerow(["pilotage_stock", "references_sous_le_seuil_cette_semaine", "references passees sous le seuil pendant la semaine", d["pilotage"]["low_stock_raised_in_week"], "count"])
    w.writerow(["pilotage_stock", "actives_au_calcul", "alertes de stock bas actives au moment du calcul", snap["active_low_stock"], "count"])
    w.writerow(["pilotage_livraisons", "disponible", d["pilotage"]["deliveries"]["reason"], "non", "texte"])
    return buf.getvalue().encode("utf-8")


# ---- XLSX ----------------------------------------------------------------------------------------------------------------------------------------
def build_xlsx(r: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    d = r["detail"]
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F6F5C")

    def sheet(name: str, header: list[str], rows: list[list[Any]], widths: list[int]):
        ws = wb.create_sheet(name)
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head, fill, Alignment(wrap_text=True, vertical="center")
        for row in rows:
            ws.append(row)
        for i, wdt in enumerate(widths, start=1):
            ws.column_dimensions[chr(64 + i)].width = wdt
        ws.freeze_panes = "A2"
        return ws

    wb.remove(wb.active)
    ws = sheet("Résumé", ["Indicateur", "Montant (centimes)", "Montant (€)", "Nombre"],
               [[label, v if unit == "cents" else None, (v / 100 if unit == "cents" and v is not None else None), v if unit == "count" else None]
                for label, _k, v, unit in headline_rows(r)] + [[], ["Identité du rapport"]] + [[k, v] for k, v in _identity_lines(r)], [58, 22, 16, 12])
    for row in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        for c in row:
            c.number_format = '#,##0.00 "€"'
    sheet("Par jour", ["Jour (Paris)", "CA brut (centimes)", "Remboursements (centimes)", "Net (centimes)", "Commandes payées"],
          [[x["day"], x["gross_cents"], x["refund_cents"], x["net_cash_cents"], x["paid_orders"]] for x in d["daily"]], [16, 20, 24, 18, 18])
    sheet("Moyens de paiement", ["Moyen", "CA brut (centimes)", "Paiements", "Remboursements (centimes)", "Remboursements"],
          [[p["provider"], p["gross_cents"], p["gross_count"], p["refund_cents"], p["refund_count"]] for p in d["providers"]], [18, 20, 12, 26, 16])
    comp = d["comparison"]
    rows = []
    if comp.get("available"):
        for key, label in (("gross_paid_cents", "CA brut"), ("refunds_cents", "Remboursements"), ("net_cash_cents", "Net"), ("sales_cents", "Ventes"), ("paid_orders", "Commandes payées")):
            c = comp[key]
            rows.append([label, c["previous"], c["delta"], c["percent"] if c["percent"] is not None else "non défini (semaine précédente à zéro)"])
    sheet("Comparaison", ["Indicateur", "Semaine précédente", "Écart", "Écart (%)"], rows or [["aucune donnée pour la semaine précédente"]], [28, 20, 16, 40])
    q = d["quality"]
    sheet("Qualité", ["Contrôle", "Valeur"], [["Doublons de paiements écartés", q["duplicates_removed"]["payments"]], ["Doublons de remboursements écartés", q["duplicates_removed"]["refunds"]],
                                              ["Événements tardifs", q["late_events"]], ["Événements en quarantaine (toutes catégories)", q["quarantined_events"]],
                                              ["Événements synthétiques exclus", q["synthetic_excluded"]],
                                              ["Paiements rattachés à leur commande par identifiant durable", q["matching"]["payments"]["correlation"]],
                                              ["Paiements rattachés par la règle de date (secours)", q["matching"]["payments"]["date_rule"]], ["Paiements sans commande connue (comptés, non exclus)", q["matching"]["payments"]["none"]],
                                              ["Remboursements rattachés par identifiant de paiement", q["matching"]["refunds"]["payment_id"]], ["Remboursements rattachés par la règle de date", q["matching"]["refunds"]["date_rule"]]]
                                             + [[a["message"], a.get("count", "")] for a in q["anomalies"]], [66, 14])
    p = d["pilotage"]
    sheet("Pilotage", ["Indicateur", "Valeur"], [["Réparations demandées", p["repairs"].get("requested", 0)], ["Réparations acceptées", p["repairs"].get("accepted", 0)],
                                                 ["Réparations terminées", p["repairs"].get("completed", 0)], ["Réparations annulées", p["repairs"].get("cancelled", 0)],
                                                 ["Références passées sous le seuil de stock pendant la semaine", p["low_stock_raised_in_week"]],
                                                 ["Alertes de stock bas actives au moment du calcul", p["snapshot"]["active_low_stock"]],
                                                 ["Livraisons", p["deliveries"]["reason"]]], [64, 40])
    sheet("Conventions", ["Sujet", "Règle"], [[k, v] for k, v in d["conventions"].items()] + [["limite", x] for x in d["limits"]], [20, 120])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---- PDF -----------------------------------------------------------------------------------------------------------------------------------------
def build_pdf(r: dict[str, Any]) -> bytes:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    d = r["detail"]
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#444444"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=colors.HexColor("#1F6F5C"), spaceBefore=10, spaceAfter=4)
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"Chiffre d'affaires hebdomadaire {r['week_label']} (révision {r['revision']})", author="ReLoop Market")

    def table(rows, widths, header=True):
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        style = [("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BBBBBB")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("ALIGN", (1, 0), (-1, -1), "RIGHT")]
        if header:
            style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F6F5C")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        t.setStyle(TableStyle(style))
        return t

    story: list[Any] = [Paragraph(f"Chiffre d'affaires hebdomadaire — semaine {r['week_label']}", styles["Title"]),
                        Paragraph(f"Du {local_time(r['period_start'])} inclus au {local_time(r['period_end'])} exclu, heure de Paris · révision {r['revision']}"
                                  f"{' (remplace la révision ' + str(r['revision'] - 1) + ')' if r['revision'] > 1 else ''}", styles["BodyText"]),
                        Paragraph(f"Calculé le {local_time(r['computed_at'])} · données ingérées jusqu'au "
                                  f"{local_time(r['data_fresh_until']) if r.get('data_fresh_until') else 'inconnu'} · version {r['calc_version']} · "
                                  f"curated v{r['curated_version']} · exécution {r['run_id']}", small),
                        Paragraph("Paiements simulés ou en mode test : ces montants ne correspondent à aucun encaissement réel.", small)]
    story += [Paragraph("Synthèse", h2)]
    story.append(table([["Indicateur", "Valeur"]] + [[label, euros(v) if unit == "cents" else str(v)] for label, _k, v, unit in headline_rows(r)], [110 * mm, 60 * mm]))

    comp = d["comparison"]
    story.append(Paragraph("Comparaison avec la semaine précédente", h2))
    if comp.get("available"):
        rows = [["Indicateur", "Semaine précédente", "Écart", "Écart (%)"]]
        for key, label, cents in (("gross_paid_cents", "CA brut", True), ("refunds_cents", "Remboursements", True), ("net_cash_cents", "Encaissements nets", True),
                                  ("sales_cents", "Ventes", True), ("paid_orders", "Commandes payées", False)):
            c = comp[key]
            rows.append([label, euros(c["previous"]) if cents else str(c["previous"]), euros(c["delta"]) if cents else str(c["delta"]),
                         f"{c['percent']:+.2f} %".replace(".", ",") if c["percent"] is not None else "non défini"])
        story.append(table(rows, [60 * mm, 40 * mm, 35 * mm, 35 * mm]))
        if any(comp[k]["percent"] is None for k in ("gross_paid_cents", "paid_orders")):
            story.append(Paragraph("« non défini » : la semaine précédente est à zéro, une variation en pourcentage n'a pas de sens.", small))
    else:
        story.append(Paragraph(comp["reason"], styles["BodyText"]))

    chart = Drawing(170 * mm, 44 * mm)
    bars = VerticalBarChart()
    bars.x, bars.y, bars.width, bars.height = 20 * mm, 8 * mm, 140 * mm, 32 * mm
    bars.data = [[x["net_cash_cents"] / 100 for x in d["daily"]]]
    bars.categoryAxis.categoryNames = [x["day"][5:] for x in d["daily"]]
    bars.categoryAxis.labels.fontSize = 7
    bars.valueAxis.labels.fontSize = 7
    bars.bars[0].fillColor = colors.HexColor("#1F6F5C")
    chart.add(bars)
    story.append(KeepTogether([Paragraph("Encaissements nets par jour, en euros (heure de Paris)", h2), chart]))        # un titre n'est jamais séparé de son graphique
    story.append(KeepTogether([table([["Jour", "CA brut", "Remboursements", "Net", "Commandes"]] + [[x["day"], euros(x["gross_cents"]), euros(x["refund_cents"]), euros(x["net_cash_cents"]), str(x["paid_orders"])]
                                                                                                  for x in d["daily"]], [30 * mm, 38 * mm, 40 * mm, 38 * mm, 24 * mm])]))   # ni le tableau coupé en deux : s'il ne tient pas, il passe entier à la page suivante

    story.append(Paragraph("Moyens de paiement", h2))
    story.append(table([["Moyen", "CA brut", "Paiements", "Remboursements"]] + [[p["provider"], euros(p["gross_cents"]), str(p["gross_count"]), euros(p["refund_cents"])] for p in d["providers"]]
                       if d["providers"] else [["Aucun paiement confirmé cette semaine"]], [50 * mm, 45 * mm, 30 * mm, 45 * mm] if d["providers"] else [170 * mm], header=bool(d["providers"])))

    q, p = d["quality"], d["pilotage"]
    story.append(Paragraph("Qualité des données", h2))
    story.append(Paragraph(f"Doublons écartés : {q['duplicates_removed']['payments']} paiement(s), {q['duplicates_removed']['refunds']} remboursement(s) · événements tardifs : {q['late_events']} · "
                           f"en quarantaine : {q['quarantined_events']} · synthétiques exclus : {q['synthetic_excluded']}", styles["BodyText"]))
    m = q["matching"]
    story.append(Paragraph(f"Rattachement des paiements à leur commande : {m['payments']['correlation']} par identifiant durable, {m['payments']['date_rule']} par la règle de date (secours), "
                           f"{m['payments']['none']} sans commande connue (comptés, jamais exclus) · remboursements : {m['refunds']['payment_id']} par identifiant de paiement, {m['refunds']['date_rule']} par la règle de date.", small))
    for a in q["anomalies"]:
        story.append(Paragraph(f"• Anomalie : {a['message']}", styles["BodyText"]))
    if not q["anomalies"]:
        story.append(Paragraph("Aucune anomalie de rapprochement détectée.", styles["BodyText"]))

    story.append(Paragraph("Pilotage", h2))
    rep = p["repairs"]
    story.append(Paragraph(f"Réparations : {rep.get('requested', 0)} demandée(s), {rep.get('accepted', 0)} acceptée(s), {rep.get('completed', 0)} terminée(s), {rep.get('cancelled', 0)} annulée(s). "
                           f"Stock : {p['low_stock_raised_in_week']} référence(s) passée(s) sous le seuil pendant la semaine ; {p['snapshot']['active_low_stock']} alerte(s) active(s) au moment du calcul. "
                           f"Livraisons : {p['deliveries']['reason']}.", styles["BodyText"]))

    story.append(Paragraph("Conventions et limites", h2))
    for k, v in d["conventions"].items():
        story.append(Paragraph(f"<b>{k.replace('_', ' ')}</b> : {v}", small))
    for x in d["limits"]:
        story.append(Paragraph(f"Limite : {x}", small))

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(16 * mm, 10 * mm, f"ReLoop Market · {r['week_label']} révision {r['revision']} · exécution {r['run_id']}")
        canvas.drawRightString(194 * mm, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


FORMATS = {"csv": ("text/csv; charset=utf-8", build_csv), "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", build_xlsx), "pdf": ("application/pdf", build_pdf)}


def build_all(report: dict[str, Any]) -> dict[str, tuple[str, str, bytes, str]]:
    """{format: (nom de fichier, type MIME, contenu, SHA-256)} pour les trois formats."""
    out = {}
    for fmt, (mime, builder) in FORMATS.items():
        content = builder(report)
        out[fmt] = (f"{basename(report)}.{fmt}", mime, content, hashlib.sha256(content).hexdigest())
    return out


def verify(files: dict[str, tuple[str, str, bytes, str]], report: dict[str, Any]) -> None:
    """RELIT chaque export produit : un fichier illisible, vide ou sans les bons montants lève `ValueError` AVANT toute publication (donc aucun faux rapport « réussi », aucun e-mail de succès)."""
    from pypdf import PdfReader
    from openpyxl import load_workbook

    name, _mime, pdf, digest = files["pdf"]
    if not pdf.startswith(b"%PDF-") or hashlib.sha256(pdf).hexdigest() != digest:
        raise ValueError(f"PDF {name} : contenu invalide ou empreinte différente")
    try:
        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages)
    except Exception as e:  # noqa: BLE001 : un PDF illisible est un échec, quelle que soit l'erreur de la bibliothèque
        raise ValueError(f"PDF {name} illisible : {type(e).__name__}") from e
    for needle in (report["week_label"], euros(report["gross_paid_cents"]), euros(report["net_cash_cents"])):
        if needle not in text:
            raise ValueError(f"PDF {name} : « {needle} » introuvable après relecture")
    try:
        wb = load_workbook(io.BytesIO(files["xlsx"][2]), read_only=True)
    except Exception as e:  # noqa: BLE001 : tout fichier illisible est un échec
        raise ValueError(f"XLSX illisible : {type(e).__name__}") from e
    if "Résumé" not in wb.sheetnames:
        raise ValueError("XLSX sans feuille Résumé")
    rows = list(csv.DictReader(io.StringIO(files["csv"][2].decode("utf-8"))))
    gross = next((r["valeur"] for r in rows if r["cle"] == "gross_paid_cents"), None)
    if gross != str(report["gross_paid_cents"]):
        raise ValueError("CSV : CA brut différent du rapport")
    for fmt, (_n, _m, content, d) in files.items():
        if not content or hashlib.sha256(content).hexdigest() != d:
            raise ValueError(f"{fmt} : fichier vide ou empreinte différente")
