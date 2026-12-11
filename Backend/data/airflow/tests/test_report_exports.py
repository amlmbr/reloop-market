"""Exports du rapport hebdomadaire : chaque format est RELU après génération (CSV réanalysé, XLSX rouvert, PDF rendu et son texte extrait), et les montants concordent."""
import csv
import hashlib
import io
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))
from reloop_reporting import definitions as D  # noqa: E402
from reloop_reporting import exports as X  # noqa: E402
from reloop_reporting import periods as P  # noqa: E402

pypdfium2 = pytest.importorskip("pypdfium2", reason="pypdfium2 sert à relire le PDF produit")
openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("reportlab")

PERIOD = P.period_for_week(date(2026, 12, 7))
DAYS = [d.isoformat() for d in PERIOD.local_days()]


def sample_metrics(empty=False):
    m = {
        "by_provider": [] if empty else [
            {"currency": "EUR", "provider": "SIMULATED", "gross_cents": 1234567, "gross_count": 40, "refund_cents": 25000, "refund_count": 2},
            {"currency": "EUR", "provider": "STRIPE", "gross_cents": 100, "gross_count": 1, "refund_cents": 0, "refund_count": 0}],
        "by_day": [] if empty else [{"day": DAYS[0], "currency": "EUR", "gross_cents": 1000000, "refund_cents": 0, "paid_orders": 30},
                                    {"day": DAYS[3], "currency": "EUR", "gross_cents": 234667, "refund_cents": 25000, "paid_orders": 11}],
        "sales": [] if empty else [{"currency": "EUR", "sales_cents": 1200000}],
        "paid_orders": [] if empty else [{"currency": "EUR", "n": 41}], "created_orders": [] if empty else [{"currency": "EUR", "n": 45}], "declined": [{"currency": "EUR", "n": 3}],
        "quality": {"duplicate_payments": 1, "late_events": 2, "quarantined_events": 4, "synthetic_excluded": 9, "orphan_payments": 1,
                    "matching": {"payments": {"correlation": 30, "date_rule": 10, "none": 1}, "refunds": {"payment_id": 2, "date_rule": 0, "none": 0}}},
        "pilotage": {"repairs": {"requested": 5, "accepted": 3, "completed": 2, "cancelled": 1}, "low_stock_raised_in_week": 7,
                     "snapshot": {"active_low_stock": 4994, "critical_low_stock": 12}, "deliveries": {"available": False, "reason": "aucun événement de livraison publié"}},
    }
    return m


def report(empty=False, with_previous=True, revision=1):
    prev = {"week_label": "2026-W49", "gross_paid_cents": 1000000, "refunds_cents": 0, "net_cash_cents": 1000000, "sales_cents": 900000, "paid_orders": 30} if with_previous else None
    r = D.assemble(PERIOD.label, DAYS, sample_metrics(empty), prev)
    r.update(week_start=PERIOD.week_start.isoformat(), tz=P.TZ_NAME, period_start=PERIOD.start_utc, period_end=PERIOD.end_utc, revision=revision,
             calc_version=D.CALC_VERSION, curated_version=2283, run_id="scheduled__2026-12-14T08:00:00+01:00",
             computed_at=datetime(2026, 12, 14, 7, 5, tzinfo=timezone.utc), data_fresh_until=datetime(2026, 12, 14, 6, 59, tzinfo=timezone.utc))
    return r


def pdf_text(content: bytes) -> tuple[int, str]:
    pdf = pypdfium2.PdfDocument(content)
    return len(pdf), "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))


def test_money_formatting_is_exact_and_french():
    assert X.euros(1234567) == "12 345,67 €"
    assert X.euros(5) == "0,05 €" and X.euros(0) == "0,00 €" and X.euros(-150) == "-1,50 €" and X.euros(None) == "n/a"
    assert X.euros(100000000, symbol=False) == "1 000 000,00"


def test_the_csv_round_trips_to_the_same_figures():
    r = report()
    rows = list(csv.DictReader(io.StringIO(X.build_csv(r).decode("utf-8"))))
    synthese = {x["cle"]: x["valeur"] for x in rows if x["section"] == "synthese"}
    assert synthese["gross_paid_cents"] == str(r["gross_paid_cents"]) == "1234667"
    assert int(synthese["net_cash_cents"]) == int(synthese["gross_paid_cents"]) - int(synthese["refunds_cents"])
    assert synthese["avg_basket_cents"] == str(r["avg_basket_cents"])
    days = [x for x in rows if x["section"] == "jour" and x["indicateur"] == "gross_cents"]
    assert len(days) == 7 and sum(int(x["valeur"]) for x in days) == r["gross_paid_cents"]
    assert any(x["section"] == "anomalie" and x["cle"] == "ORPHAN_PAYMENTS" for x in rows)
    assert {x["unite"] for x in rows} <= {"cents", "count", "texte", "percent", "non defini"}


def test_the_xlsx_reopens_with_every_sheet_and_matching_amounts():
    r = report()
    wb = openpyxl.load_workbook(io.BytesIO(X.build_xlsx(r)))
    assert wb.sheetnames == ["Résumé", "Par jour", "Moyens de paiement", "Comparaison", "Qualité", "Pilotage", "Conventions"]
    ws = wb["Résumé"]
    by_label = {row[0].value: row for row in ws.iter_rows(min_row=2) if row[0].value}
    assert by_label["CA payé brut"][1].value == r["gross_paid_cents"]
    assert by_label["CA payé brut"][2].value == pytest.approx(r["gross_paid_cents"] / 100)
    assert by_label["Commandes payées"][3].value == r["paid_orders"]
    assert sum(row[1].value for row in wb["Par jour"].iter_rows(min_row=2)) == r["gross_paid_cents"]
    assert "n/a" not in str(by_label["Panier moyen"][1].value)


def test_the_pdf_renders_and_contains_the_figures():
    r = report()
    pages, text = pdf_text(X.build_pdf(r))
    assert pages >= 1
    for expected in ("2026-W50", "12 346,67 €", "révision 1", "SIMULATED", "Qualité des données", "scheduled__2026-12-14T08:00:00+01:00", "curated v2283"):
        assert expected in text, f"absent du PDF : {expected}"
    assert "aucun encaissement réel" in text
    assert "30 par identifiant durable" in text and "10 par la règle de date" in text and "1 sans commande connue" in text


def test_an_empty_week_produces_three_valid_files_without_undefined_values():
    r = report(empty=True, with_previous=False)
    files = X.build_all(r)
    assert set(files) == {"csv", "xlsx", "pdf"}
    _pages, text = pdf_text(files["pdf"][2])
    assert "0,00 €" in text and "n/a" in text and "aucune donnée pour la semaine précédente" in text
    assert openpyxl.load_workbook(io.BytesIO(files["xlsx"][2]))["Résumé"]["B2"].value == 0


def test_a_zero_previous_week_is_shown_as_undefined_not_zero_percent_in_the_pdf():
    prev = {"week_label": "2026-W49", "gross_paid_cents": 0, "refunds_cents": 0, "net_cash_cents": 0, "sales_cents": 0, "paid_orders": 0}
    r = D.assemble(PERIOD.label, DAYS, sample_metrics(), prev)
    r.update(week_start="2026-12-07", tz=P.TZ_NAME, period_start=PERIOD.start_utc, period_end=PERIOD.end_utc, revision=1, calc_version=D.CALC_VERSION, curated_version=1, run_id="x",
             computed_at=datetime.now(timezone.utc), data_fresh_until=None)
    _p, text = pdf_text(X.build_pdf(r))
    assert "non défini" in text and "inconnu" in text


def test_a_revision_states_which_revision_it_replaces():
    _p, text = pdf_text(X.build_pdf(report(revision=3)))
    assert "révision 3" in text and "remplace la révision 2" in text


def test_every_format_has_a_name_a_mime_type_and_a_matching_checksum():
    files = X.build_all(report(revision=2))
    assert {f: v[0] for f, v in files.items()} == {"csv": "ca-hebdomadaire-2026-W50-rev2.csv", "xlsx": "ca-hebdomadaire-2026-W50-rev2.xlsx", "pdf": "ca-hebdomadaire-2026-W50-rev2.pdf"}
    for _name, mime, content, digest in files.values():
        assert mime and content and hashlib.sha256(content).hexdigest() == digest
    assert files["pdf"][2][:5] == b"%PDF-" and files["xlsx"][2][:2] == b"PK"


def test_the_three_formats_agree_on_the_headline_figures():
    r = report()
    csv_net = next(x["valeur"] for x in csv.DictReader(io.StringIO(X.build_csv(r).decode())) if x["cle"] == "net_cash_cents")
    xlsx_net = next(row[1].value for row in openpyxl.load_workbook(io.BytesIO(X.build_xlsx(r)))["Résumé"].iter_rows(min_row=2) if row[0].value == "Encaissements nets")
    _p, text = pdf_text(X.build_pdf(r))
    assert int(csv_net) == xlsx_net == r["net_cash_cents"] and X.euros(r["net_cash_cents"]) in text


# ---- relecture avant publication : un export défectueux ne produit jamais un faux succès ---------------------------------------------------------
pytest.importorskip("pypdf", reason="pypdf relit le PDF avant publication")


def test_verification_accepts_the_files_it_just_produced():
    r = report()
    X.verify(X.build_all(r), r)


def test_a_corrupted_or_wrong_export_is_refused_before_publication():
    r = report()
    good = X.build_all(r)

    def replaced(fmt, content):
        name, mime, _old, _digest = good[fmt]
        return {**good, fmt: (name, mime, content, hashlib.sha256(content).hexdigest())}

    with pytest.raises(ValueError, match="PDF"):
        X.verify(replaced("pdf", b"%PDF-1.4 pas un vrai pdf"), r)
    with pytest.raises(ValueError, match="XLSX"):
        X.verify(replaced("xlsx", b"PK pas un classeur"), r)
    wrong = X.build_csv({**r, "gross_paid_cents": r["gross_paid_cents"] + 1})
    with pytest.raises(ValueError, match="CSV"):
        X.verify(replaced("csv", wrong), r)
    stale = {**good, "csv": (good["csv"][0], good["csv"][1], good["csv"][2], "0" * 64)}
    with pytest.raises(ValueError, match="empreinte"):
        X.verify(stale, r)


def test_a_report_for_another_amount_does_not_pass_verification():
    r = report()
    other = {**r, "gross_paid_cents": r["gross_paid_cents"] + 100, "net_cash_cents": r["net_cash_cents"] + 100}
    with pytest.raises(ValueError):
        X.verify(X.build_all(r), other)
