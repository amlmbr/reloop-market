"""Nettoyage des seules données de la recette A1–A10 : annule les dossiers « Machine ACC… » encore ouverts (via l'API, par leur propriétaire : l'exemplaire réservé est rendu)
et rejette les brouillons d'achat non terminaux créés pendant la recette. N'efface rien en base. Les produits RL-TST-ACC-* restent (purgés par le nettoyage habituel des tests)."""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_lib import OUT, T, Evidence, sql

ev = Evidence("cleanup", "Nettoyage de la recette")
subs = {T.sub(r): r for r in ("customer", "customer_b", "sales")}
rows = sql("SELECT id::text, created_by, status FROM repairs.repair_requests WHERE equipment_model LIKE 'Machine ACC%%' AND status NOT IN ('CANCELLED','COMPLETED')")
done = 0
for rid, by, st in rows:
    role = subs.get(by)
    if not role:
        continue
    r = ev.call("annuler", role, "POST", "repairs", f"/v1/repairs/{rid}/cancel", json_body={"reason": "fin de recette"})
    done += r.status_code == 200
ev.note(f"dossiers de recette ouverts : {len(rows)} ; annulés : {done}")
since = datetime(2026, 11, 8, 8, 0, tzinfo=timezone.utc)
props = sql("SELECT id::text, status FROM assistant.purchase_proposals WHERE status IN ('DRAFT','PENDING_APPROVAL','APPROVED') AND created_at >= %s", (since,))
rej = 0
for pid, st in props:
    r = ev.call("rejeter le brouillon de recette", "admin", "POST", "assistant", f"/v1/assistant/proposals/{pid}/reject", json_body={"note": "fin de recette"})
    rej += r.status_code == 200
ev.note(f"brouillons non terminaux de la recette : {len(props)} ; rejetés : {rej}")
left = sql("SELECT count(*) FROM repairs.repair_requests WHERE equipment_model LIKE 'Machine ACC%%' AND status NOT IN ('CANCELLED','COMPLETED')")[0][0]
ev.check("plus aucun dossier de recette ouvert", 0, left)
print(ev.save(), ev.notes)
