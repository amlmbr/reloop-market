"""Les événements d'outbox seedés respectent Backend/contracts/events/envelope.v1.json."""
import json
from pathlib import Path

import jsonschema
import pytest

ENVELOPE = json.loads((Path(__file__).resolve().parents[3] / "Backend" / "contracts" / "events" / "envelope.v1.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("schema", ["orders", "inventory", "payments"])
def test_outbox_rows_conform_to_envelope_contract(su, schema):
    with su.cursor() as cur:
        cur.execute(f"SELECT event_id::text, event_type, schema_version, occurred_at, aggregate_id, correlation_id, payload FROM {schema}.outbox_events")
        rows = cur.fetchall()
    assert rows
    validator = jsonschema.Draft202012Validator(ENVELOPE, format_checker=jsonschema.FormatChecker())
    for event_id, etype, ver, occurred, agg, corr, payload in rows:
        validator.validate({"event_id": event_id, "event_type": etype, "schema_version": ver,
                            "occurred_at": occurred.isoformat(), "aggregate_id": agg, "correlation_id": corr, "payload": payload})
        assert occurred.tzinfo is not None
        assert "email" not in json.dumps(payload).lower(), "données personnelles minimisées"
