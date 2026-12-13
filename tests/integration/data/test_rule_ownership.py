"""Propriétaire EXPLICITE de chaque règle d'alerte et garde de bascule (ADR-034, amendement ; migration V8).

  * chaque type d'alerte connu a un responsable (équipe), des moteurs ÉLIGIBLES et un moteur de repli ; le propriétaire actuel est éligible ;
  * une règle sans propriétaire explicite, ou un moteur qui ne produit pas la règle, ne peut pas devenir propriétaire (rien d'implicite, aucune règle « fantôme ») ;
  * un désaccord entre les deux moteurs (> 0,1 % des clés) bloque la bascule vers le moteur candidat ; le retour au moteur de repli n'est JAMAIS bloqué (retour arrière d'urgence) ;
  * les moteurs ne peuvent ni lire n'importe quoi en écriture ni se désigner : la table est en lecture seule pour eux.
Les essais de refus se font dans une transaction ANNULÉE : aucune règle réelle n'est modifiée.
"""
import pytest

from conftest import analytics, pg_connect, pg_superuser

KNOWN_RULES = {"LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED"}


def switch(c, rule, engine, reason="essai"):
    c.execute("SELECT set_alert_rule_engine(%s, %s, 'recette', %s)", (rule, engine, reason))


def test_every_known_rule_has_an_explicit_owner_and_the_current_engine_is_eligible():
    rows = {r[0]: r for r in analytics("SELECT o.alert_type, o.responsible_team, o.eligible_engines, o.fallback_engine, e.owner_engine, o.rationale FROM alert_rule_ownership o "
                                       "JOIN alert_rule_engines e USING (alert_type)")}
    assert set(rows) == KNOWN_RULES, "chaque règle connue a un propriétaire explicite, et rien d'autre"
    for rule, (_, team, eligible, fallback, current, rationale) in rows.items():
        assert team and rationale.strip(), rule
        assert current in eligible and fallback in eligible, rule
    assert rows["LOW_STOCK"][2] == ["SPARK", "FLINK"] and rows["LOW_STOCK"][1] == "logistics"
    for rule in ("WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED"):
        assert rows[rule][2] == ["SPARK"], f"{rule} n'est portée que par Spark : aucun propriétaire Flink possible"
    types = analytics("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'alerts_alert_type_check'")[0][0]
    assert all(r in types for r in KNOWN_RULES), "la liste des règles de la table des alertes est celle des propriétaires"


def test_a_rule_without_explicit_owner_or_with_an_engine_that_does_not_produce_it_cannot_switch():
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        with pytest.raises(Exception, match="moteur non éligible"):
            switch(c, "ORDER_SPIKE", "FLINK")
        c.rollback()
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM alert_rule_ownership WHERE alert_type = 'ORDER_SPIKE'")
        with pytest.raises(Exception, match="propriétaire explicite manquant"):
            switch(c, "ORDER_SPIKE", "FLINK")
        c.rollback()
    assert analytics("SELECT owner_engine FROM alert_rule_engines WHERE alert_type = 'ORDER_SPIKE'") == [("SPARK",)]


def test_disagreement_between_engines_blocks_the_switch_but_never_the_return_to_the_fallback():
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        current = c.execute("SELECT owner_engine FROM alert_rule_engines WHERE alert_type = 'LOW_STOCK'").fetchone()[0]
        c.execute("UPDATE alert_rule_engines SET owner_engine = 'SPARK' WHERE alert_type = 'LOW_STOCK'")           # dans la transaction : annulée à la fin
        c.execute("INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active) "
                  "SELECT 'LOW_STOCK:TST-DIS:' || g, 'LOW_STOCK', 'WARNING', 's', 'm', now(), now(), TRUE FROM generate_series(1, 50) g")
        total, apart = c.execute("SELECT count(*), count(*) FILTER (WHERE agreement <> 'MATCH') FROM alert_engine_comparison WHERE alert_type = 'LOW_STOCK'").fetchone()
        assert apart >= 50 and apart * 1000 > total, "50 clés vues par un seul moteur : désaccord au-dessus de 0,1 %"
        with pytest.raises(Exception, match="accord insuffisant"):
            switch(c, "LOW_STOCK", "FLINK")
        c.rollback()
        c.execute("SET search_path = analytics")
        c.execute("UPDATE alert_rule_engines SET owner_engine = 'FLINK' WHERE alert_type = 'LOW_STOCK'")
        c.execute("INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active) "
                  "SELECT 'LOW_STOCK:TST-DIS:' || g, 'LOW_STOCK', 'WARNING', 's', 'm', now(), now(), TRUE FROM generate_series(1, 50) g")
        switch(c, "LOW_STOCK", "SPARK", "retour d'urgence au moteur de repli")                       # jamais bloqué, même en plein désaccord
        assert c.execute("SELECT owner_engine FROM alert_rule_engines WHERE alert_type = 'LOW_STOCK'").fetchone()[0] == "SPARK"
        c.rollback()
    assert analytics("SELECT owner_engine FROM alert_rule_engines WHERE alert_type = 'LOW_STOCK'") == [(current,)], "rien n'a été modifié durablement"
    assert analytics("SELECT count(*) FROM alerts WHERE alert_key LIKE 'LOW_STOCK:TST-DIS:%%'") == [(0,)]


def test_engines_cannot_edit_ownership_and_only_read_it():
    with pg_connect("analytics_writer") as c:
        assert c.execute("SELECT count(*) FROM alert_rule_ownership").fetchone()[0] == len(KNOWN_RULES)
        for sql in ("UPDATE alert_rule_ownership SET eligible_engines = ARRAY['SPARK','FLINK']", "DELETE FROM alert_rule_ownership",
                    "INSERT INTO alert_rule_ownership VALUES ('X','admin',ARRAY['SPARK'],'SPARK','r','d',now())"):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(sql)
            c.rollback()
