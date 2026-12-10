-- Une réparation peut réserver PLUSIEURS exemplaires (un par besoin : pièce principale et pièces complémentaires, et la quantité demandée) — ADR-032.
-- L'exclusivité qui compte est celle de l'EXEMPLAIRE (un exemplaire n'est réservé que par une réparation à la fois : verrou et statut IN_STOCK -> RESERVED), pas celle de la réparation.
DROP INDEX reservations_one_live_per_repair_idx;
CREATE INDEX reservations_live_by_repair_idx ON reservations (repair_id) WHERE repair_id IS NOT NULL AND status IN ('ACTIVE','CONFIRMED');
