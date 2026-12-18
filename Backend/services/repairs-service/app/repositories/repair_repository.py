"""Accès SQL au schéma `repairs` (seul propriétaire : repairs-service). Aucune règle métier ici : chaque méthode exécute UNE requête.

La connexion `c` (et sa transaction éventuelle) est ouverte par la couche services : toutes les écritures d'un cas d'usage
(état, historique append-only, événement d'outbox) restent dans la MÊME transaction.
"""
from __future__ import annotations

import uuid
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


class RepairRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def connection(self):
        return self.pool.connection()

    def ping(self) -> None:
        with self.pool.connection() as c:
            c.execute("SELECT 1")

    # ---- primitives ---------------------------------------------------------------------------------------------
    @staticmethod
    def one(c, sql, params=()):
        with c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    @staticmethod
    def all(c, sql, params=()):
        with c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    # ---- historique et outbox (écrits avec chaque changement d'état) -----------------------------------------------
    def history(self, c, rid, etype, frm, to, actor, detail=None):
        c.execute("INSERT INTO repair_events (request_id, event_type, from_status, to_status, actor, detail) VALUES (%s,%s,%s,%s,%s,%s)",
                  (rid, etype, frm, to, actor, Jsonb(detail or {})))

    def outbox(self, c, etype, rid, payload, cid="n/a"):
        c.execute("INSERT INTO outbox_events (event_id, event_type, schema_version, aggregate_type, aggregate_id, correlation_id, occurred_at, payload) "
                  "VALUES (%s,%s,1,'repair',%s,%s,now(),%s)", (uuid.uuid4(), etype, str(rid), cid, Jsonb({"repair_id": str(rid), **payload})))

    def events_of(self, c, rid):
        return self.all(c, "SELECT event_type, from_status, to_status, actor, detail, occurred_at FROM repair_events WHERE request_id = %s ORDER BY occurred_at, id", (rid,))

    # ---- idempotence --------------------------------------------------------------------------------------------
    def find_idempotency(self, c, scope, actor, key):
        c.execute("DELETE FROM idempotency_keys WHERE expires_at < now()")      # clés valables 24 h : les périmées sont supprimées
        return self.one(c, "SELECT request_hash, response_body FROM idempotency_keys WHERE scope=%s AND actor=%s AND idem_key=%s", (scope, actor, key))

    def insert_idempotency(self, c, scope, actor, key, request_hash, rid) -> bool:
        """False : un envoi simultané vient d'écrire la même clé (l'insertion attend sa validation, puis n'écrit rien)."""
        return c.execute("INSERT INTO idempotency_keys (scope, actor, idem_key, request_hash, response_status, response_body, expires_at) VALUES (%s,%s,%s,%s,201,%s,now()+interval '24 hours') "
                         "ON CONFLICT DO NOTHING", (scope, actor, key, request_hash, Jsonb({"id": str(rid)}))).rowcount == 1

    # ---- demandes -----------------------------------------------------------------------------------------------
    def insert_request(self, c, rid, sub, username, body: dict[str, Any]):
        c.execute("INSERT INTO repair_requests (id, created_by, requester_label, equipment_model, equipment_serial, category, additional_categories, symptom, budget_cents, quantity, urgency, due_date, documents, sector) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (rid, sub, username, body["equipment_model"].strip(), body.get("equipment_serial"), body.get("category"), list(body.get("additional_categories") or []), body["symptom"].strip(), body.get("budget_cents"),
                   body.get("quantity") or 1, body.get("urgency") or "NORMAL", body.get("due_date"), Jsonb(body.get("documents") or []), body.get("sector")))

    def find_request(self, c, rid, lock: bool = False):
        return self.one(c, "SELECT * FROM repair_requests WHERE id = %s" + (" FOR UPDATE" if lock else ""), (rid,))

    def request_status_for_update(self, c, rid):
        return self.one(c, "SELECT status FROM repair_requests WHERE id=%s FOR UPDATE", (rid,))

    def count_requests(self, c, where: str, params):
        return self.one(c, f"SELECT count(*) AS n FROM repair_requests WHERE {where}", params)["n"]

    PRIORITY = "CASE urgency WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'NORMAL' THEN 2 ELSE 3 END, due_date NULLS LAST, created_at"

    def page_requests(self, c, where: str, params, limit: int, offset: int, priority: bool = False):
        order = self.PRIORITY if priority else "created_at DESC"
        return self.all(c, f"SELECT * FROM repair_requests WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s", [*params, limit, offset])

    def waiting_requests(self, c):
        return self.all(c, "SELECT id, equipment_model, category, additional_categories, budget_cents, quantity FROM repair_requests WHERE status IN ('SUBMITTED','NO_MATCH') ORDER BY created_at LIMIT 100")

    def workshop_history(self, c, sub):
        return self.all(c, "SELECT equipment_model, category FROM repair_requests WHERE created_by = %s AND status <> 'CANCELLED' ORDER BY created_at DESC LIMIT 50", [sub])

    def demand_rows(self, c, states):
        return self.all(c, "SELECT id, requester_label, equipment_model, category, additional_categories, budget_cents, created_at FROM repair_requests WHERE status = ANY(%s) ORDER BY created_at",
                        [list(states)])

    def set_match_error(self, c, rid, message):
        c.execute("UPDATE repair_requests SET match_error = %s WHERE id = %s", (message, rid))

    def set_matched(self, c, rid, status, report):
        c.execute("UPDATE repair_requests SET status=%s, match_report=%s, match_error=NULL, matched_at=now(), version=version+1 WHERE id=%s", (status, Jsonb(report), rid))

    def set_status(self, c, rid, status):
        c.execute("UPDATE repair_requests SET status=%s, version=version+1 WHERE id=%s", (status, rid))

    def set_cancelled(self, c, rid):
        c.execute("UPDATE repair_requests SET status='CANCELLED', cancelled_at=now(), version=version+1 WHERE id=%s", (rid,))

    def set_completed(self, c, rid):
        c.execute("UPDATE repair_requests SET status='COMPLETED', completed_at=now(), version=version+1 WHERE id=%s", (rid,))

    # ---- propositions -------------------------------------------------------------------------------------------
    def proposals_of(self, c, rid):
        return self.all(c, "SELECT * FROM repair_proposals WHERE request_id = %s ORDER BY rank, created_at", (rid,))

    def find_proposal(self, c, pid, rid):
        return self.one(c, "SELECT * FROM repair_proposals WHERE id=%s AND request_id=%s", (pid, rid))

    def proposal_status(self, c, pid, rid):
        return self.one(c, "SELECT status FROM repair_proposals WHERE id=%s AND request_id=%s", (pid, rid))

    def accepted_proposals(self, c, rid):
        """Propositions acceptées d'une demande : UNE PAR BESOIN (pièce principale et pièces complémentaires)."""
        return self.all(c, "SELECT id, unit_id, unit_ids, unit_serial, product_id, need_category FROM repair_proposals WHERE request_id=%s AND status='ACCEPTED' ORDER BY rank", (rid,))

    def accepted_counts(self, c):
        return {r["product_id"]: r["n"] for r in self.all(c, "SELECT product_id, count(*) AS n FROM repair_proposals WHERE status = 'ACCEPTED' AND decided_at > now() - interval '180 days' GROUP BY product_id")}

    def supersede_for_new_round(self, c, rid):
        """Une nouvelle recherche remplace tout l'ancien tour (ouvert, refusé ou devenu indisponible) ; l'historique garde la trace."""
        c.execute("UPDATE repair_proposals SET status='SUPERSEDED', decided_at=coalesce(decided_at, now()) WHERE request_id=%s AND status IN ('PROPOSED','REJECTED','UNAVAILABLE')", (rid,))

    def insert_proposal(self, c, rid, rank, p):
        c.execute("INSERT INTO repair_proposals (id, request_id, rank, product_id, product_sku, product_name, unit_id, unit_serial, warehouse_id, grade, price_cents, match_type, score, explanation, need_category, unit_ids) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (uuid.uuid4(), rid, rank, p.product_id, p.product_sku, p.product_name, p.unit_id, p.unit_serial, p.warehouse_id, p.grade, p.price_cents, p.match_type, p.score, Jsonb(p.explanation),
                   p.need_category, [uuid.UUID(u) for u in p.unit_ids]))

    def mark_unavailable(self, c, pid):
        c.execute("UPDATE repair_proposals SET status='UNAVAILABLE', decided_at=now() WHERE id=%s", (pid,))

    def mark_unavailable_if_proposed(self, c, pid):
        c.execute("UPDATE repair_proposals SET status='UNAVAILABLE', decided_at=now() WHERE id=%s AND status='PROPOSED'", (pid,))

    def accept_proposal(self, c, pid, reservation_id):
        c.execute("UPDATE repair_proposals SET status='ACCEPTED', reservation_id=%s, decided_at=now() WHERE id=%s", (reservation_id, pid))

    def supersede_other_proposals(self, c, rid, pid, need_category):
        """Les autres propositions du MÊME besoin deviennent sans objet ; celles des autres besoins restent ouvertes."""
        c.execute("UPDATE repair_proposals SET status='SUPERSEDED', decided_at=now() WHERE request_id=%s AND status='PROPOSED' AND id<>%s AND coalesce(need_category,'*') = coalesce(%s,'*')", (rid, pid, need_category))

    def supersede_proposed(self, c, rid):
        c.execute("UPDATE repair_proposals SET status='SUPERSEDED', decided_at=now() WHERE request_id=%s AND status='PROPOSED'", (rid,))

    def reject_proposal(self, c, pid):
        c.execute("UPDATE repair_proposals SET status='REJECTED', decided_at=now() WHERE id=%s", (pid,))

    # ---- réparateurs partenaires et interventions (ADR-044) ----------------------------------------------------------------------------------------
    def upsert_repairer(self, c, rid, d: dict[str, Any]):
        """Crée ou remplace la fiche : l'identifiant vient de l'appelant (PUT), donc rejouer la même demande ne crée jamais de doublon."""
        return self.one(c, "INSERT INTO repairers (id, name, contact_name, email, phone, city, country, sectors, categories, specialties, certifications, availability, max_open_jobs, active) "
                           "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                           "ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, contact_name=EXCLUDED.contact_name, email=EXCLUDED.email, phone=EXCLUDED.phone, city=EXCLUDED.city, country=EXCLUDED.country, "
                           "sectors=EXCLUDED.sectors, categories=EXCLUDED.categories, specialties=EXCLUDED.specialties, certifications=EXCLUDED.certifications, availability=EXCLUDED.availability, "
                           "max_open_jobs=EXCLUDED.max_open_jobs, active=EXCLUDED.active, version=repairers.version+1, updated_at=now() RETURNING (xmax = 0) AS created",
                        (rid, d["name"].strip(), d.get("contact_name"), d.get("email"), d.get("phone"), d.get("city"), d.get("country") or "FR", list(d["sectors"]), list(d.get("categories") or []),
                         d.get("specialties"), d.get("certifications"), d.get("availability") or "AVAILABLE", d.get("max_open_jobs") or 5, d.get("active", True)))

    def set_repairer_availability(self, c, rid, availability):
        return self.one(c, "UPDATE repairers SET availability=%s, version=version+1, updated_at=now() WHERE id=%s RETURNING id", (availability, rid))

    OPEN_JOBS = "(SELECT count(*) FROM repair_assignments a WHERE a.repairer_id = r.id AND a.status IN ('CONTACTED','ACCEPTED','IN_PROGRESS'))"

    def find_repairer(self, c, rid):
        return self.one(c, f"SELECT r.*, {self.OPEN_JOBS} AS open_jobs FROM repairers r WHERE r.id = %s", (rid,))

    def repairers(self, c, where: str, params, limit: int, offset: int):
        total = self.one(c, f"SELECT count(*) AS n FROM repairers r WHERE {where}", params)["n"]
        rows = self.all(c, f"SELECT r.*, {self.OPEN_JOBS} AS open_jobs FROM repairers r WHERE {where} ORDER BY r.active DESC, r.name LIMIT %s OFFSET %s", [*params, limit, offset])
        return total, rows

    def candidate_repairers(self, c):
        return self.all(c, f"SELECT r.*, {self.OPEN_JOBS} AS open_jobs FROM repairers r ORDER BY r.name")

    def active_assignment(self, c, request_id, lock: bool = False):
        return self.one(c, "SELECT a.*, r.name AS repairer_name FROM repair_assignments a JOIN repairers r ON r.id = a.repairer_id "
                           "WHERE a.request_id=%s AND a.status IN ('CONTACTED','ACCEPTED','IN_PROGRESS')" + (" FOR UPDATE OF a" if lock else ""), (request_id,))

    def latest_assignment(self, c, request_id):
        return self.one(c, "SELECT a.*, r.name AS repairer_name, r.city AS repairer_city, r.country AS repairer_country, r.sectors AS repairer_sectors, r.contact_name, r.phone, r.email, r.availability "
                           "FROM repair_assignments a JOIN repairers r ON r.id = a.repairer_id WHERE a.request_id=%s ORDER BY (a.status IN ('CONTACTED','ACCEPTED','IN_PROGRESS')) DESC, a.created_at DESC LIMIT 1",
                        (request_id,))

    def assignments_of(self, c, request_id):
        return self.all(c, "SELECT a.id, a.status, a.note, a.created_by, a.created_at, a.updated_at, r.name AS repairer_name FROM repair_assignments a JOIN repairers r ON r.id = a.repairer_id "
                           "WHERE a.request_id=%s ORDER BY a.created_at", (request_id,))

    def insert_assignment(self, c, aid, request_id, repairer_id, note, actor, notified):
        c.execute("INSERT INTO repair_assignments (id, request_id, repairer_id, status, note, created_by, repairer_notified) VALUES (%s,%s,%s,'CONTACTED',%s,%s,%s)",
                  (aid, request_id, repairer_id, note, actor, notified))

    def set_assignment_status(self, c, aid, status, note):
        c.execute("UPDATE repair_assignments SET status=%s, note=coalesce(%s, note), updated_at=now() WHERE id=%s", (status, note, aid))
