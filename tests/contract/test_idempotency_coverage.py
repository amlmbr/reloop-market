"""Chaque POST du contrat est relié à un test qui l'envoie deux fois (ou prouve son effet unique). Un nouveau POST sans entrée fait échouer ceci."""
import ast
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.contract

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
S, R, A = "tests/integration/services/", "tests/integration/repairs/", "tests/integration/assistant/"
STOCK, REPAIRS, ASSISTANT = S + "test_replay_stock.py", R + "test_replay_repairs.py", A + "test_replay_assistant.py"
ORDERS, AUTH = S + "test_orders_service.py", S + "test_auth_service.py"

COVERED = {
    "/v1/customers": (ORDERS, "test_customers_api"),
    "/v1/orders": (ORDERS, "test_same_key_same_body_returns_the_same_order_and_does_not_reserve_twice"),
    "/v1/orders/{id}/transitions": (ORDERS, "test_logistics_flow_ships_and_consumes_stock_once"),
    "/v1/payments": (S + "test_payment_service.py", "test_technical_repeat_with_same_key_creates_no_new_attempt"),
    "/v1/inventory": (STOCK, "test_receiving_stock_twice_with_the_same_key_adds_the_quantity_once"),
    "/v1/inventory/reservations": (STOCK, "test_reserving_twice_with_the_same_key_and_consuming_twice_touch_the_stock_once"),
    "/v1/inventory/reservations/{id}/confirm": (S + "test_stock_service.py", "test_confirm_then_consume_decrements_physical_stock"),
    "/v1/inventory/reservations/{id}/release": (S + "test_stock_service.py", "test_release_returns_stock_once_and_blocks_later_confirmation"),
    "/v1/inventory/reservations/{id}/consume": (STOCK, "test_reserving_twice_with_the_same_key_and_consuming_twice_touch_the_stock_once"),
    "/v1/inventory/units": (STOCK, "test_a_unit_serial_a_quality_check_a_release_and_an_installation_count_once"),
    "/v1/inventory/units/{id}/quality-checks": (STOCK, "test_a_unit_serial_a_quality_check_a_release_and_an_installation_count_once"),
    "/v1/inventory/units/{id}/reserve": (R + "test_units.py", "test_reservation_is_an_ordinary_reservation_with_consistent_stock_and_is_idempotent"),
    "/v1/inventory/units/{id}/release": (STOCK, "test_a_unit_serial_a_quality_check_a_release_and_an_installation_count_once"),
    "/v1/inventory/units/{id}/install": (STOCK, "test_a_unit_serial_a_quality_check_a_release_and_an_installation_count_once"),
    "/v1/repairs": (R + "test_repairs.py", "test_create_is_idempotent_and_the_key_cannot_be_reused_for_another_request"),
    "/v1/repairs/{id}/match": (REPAIRS, "test_matching_again_without_any_change_writes_nothing"),
    "/v1/repairs/{id}/proposals/{pid}/accept": (REPAIRS, "test_accepting_twice_with_the_same_key_reserves_once"),
    "/v1/repairs/{id}/proposals/{pid}/reject": (R + "test_repairs.py", "test_rejecting_a_proposal_reserves_nothing_and_keeps_the_others_open"),
    "/v1/repairs/{id}/cancel": (R + "test_repairs.py", "test_cancelling_an_accepted_request_returns_the_unit_to_stock"),
    "/v1/repairs/{id}/complete": (R + "test_repairs.py", "test_two_simultaneous_completions_write_one_history_line_and_one_event"),
    "/v1/assistant/chat": (A + "test_assistant.py", "test_same_idempotency_key_replays_the_same_task_without_a_second_run"),
    "/v1/customer-assistant/chat": (ASSISTANT, "test_the_customer_chat_key_replays_the_same_task"),
    **{f"/v1/{who}/{path}": (ASSISTANT, "test_cancel_resume_and_ack_cannot_act_twice") for who in ("assistant", "customer-assistant")
       for path in ("tasks/{task_id}/cancel", "tasks/{task_id}/resume", "actions/{action_id}/ack")},
    "/v1/assistant/reports": (A + "test_reports.py", "test_the_same_period_and_filters_give_the_same_report_not_a_duplicate"),
    "/v1/assistant/automations/run": (A + "test_reports.py", "test_a_manual_run_is_idempotent_per_window_and_scheduled_reports_are_shared_with_admin_and_analyst_only"),
    "/v1/assistant/receipts": (A + "test_receipts.py", "test_a_replayed_document_or_apply_never_doubles_the_stock"),
    "/v1/assistant/receipts/{bid}/apply": (A + "test_receipts.py", "test_a_replayed_document_or_apply_never_doubles_the_stock"),
    **{f"/v1/assistant/receipts/{{bid}}/{path}": (ASSISTANT, "test_receipt_revalidation_line_rejection_and_cancellation_never_move_stock")
       for path in ("revalidate", "cancel", "lines/{line_ref}/reject")},
    "/v1/assistant/proposals": (A + "test_proposals.py", "test_full_lifecycle_with_hash_binding_and_role_separation"),
    **{f"/v1/assistant/proposals/{{pid}}/{path}": (ASSISTANT, "test_a_draft_is_submitted_approved_or_rejected_only_once") for path in ("submit", "approve", "reject")},
    "/v1/assistant/proposals/{pid}/execute": (A + "test_multipart_proposals.py", "test_multi_cycle_roles_stale_hash_idempotent_execution_and_journal"),
    "/v1/assistant/local/probe": (ASSISTANT, "test_probing_twice_only_tests_the_provider_again"),
    "/v1/assistant/providers/{name}/probe": (ASSISTANT, "test_probing_twice_only_tests_the_provider_again"),
    "/v1/auth/token": (AUTH, "test_a_code_and_a_refresh_token_work_only_once"),
    "/v1/auth/refresh": (AUTH, "test_a_code_and_a_refresh_token_work_only_once"),
    "/v1/auth/logout": (AUTH, "test_full_login_refresh_and_logout_through_the_gateway"),
}


def test_every_post_of_the_contract_has_a_replay_test():
    posts = {p for p, v in SPEC["paths"].items() if "post" in v}
    assert posts == set(COVERED), f"sans test : {sorted(posts - set(COVERED))} ; entrées inutiles : {sorted(set(COVERED) - posts)}"


def test_the_referenced_tests_exist():
    missing = []
    for file, name in sorted(set(COVERED.values())):
        defined = {n.name for n in ast.parse((ROOT / file).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
        if name not in defined:
            missing.append(f"{file}::{name}")
    assert missing == []
