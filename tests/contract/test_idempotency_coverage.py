"""Chaque POST du contrat est relié à un test qui l'envoie deux fois à la suite ET à un test qui l'envoie plusieurs fois au même instant.
Un nouveau POST sans ces deux entrées fait échouer ceci."""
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
AL = "tests/integration/data/test_alert_center.py"
WR = "tests/integration/data/test_weekly_report.py"

COVERED = {
    "/v1/carts/activity": (S + "test_cart_activity.py", "test_the_same_cart_signal_sent_twice_writes_one_event"),
    "/v1/catalog/products/{product_id}/images": (S + "test_product_images.py", "test_the_same_photo_sent_twice_is_stored_once"),
    "/v1/catalog/library": (S + "test_image_library.py", "test_the_same_image_imported_twice_exists_once"),
    "/v1/catalog/products/{product_id}/images/library": (S + "test_image_library.py", "test_an_image_is_reused_on_two_products_and_removing_it_from_one_keeps_it"),
    "/v1/catalog/referentials/{kind}": (S + "test_image_library.py", "test_a_sector_added_without_redeploying_is_usable_on_a_product_and_an_image"),
    "/v1/customers": (ORDERS, "test_customers_api"),
    "/v1/orders": (ORDERS, "test_same_key_same_body_returns_the_same_order_and_does_not_reserve_twice"),
    "/v1/orders/{id}/transitions": (ORDERS, "test_logistics_flow_ships_and_consumes_stock_once"),
    "/v1/orders/{id}/cancel": (S + "test_delivery.py", "test_cancelling_twice_refunds_and_releases_once"),
    "/v1/payments": (S + "test_payment_service.py", "test_technical_repeat_with_same_key_creates_no_new_attempt"),
    "/v1/payments/{id}/refund": (S + "test_delivery.py", "test_refunding_twice_with_the_same_key_refunds_once"),
    "/v1/payments/{id}/checkout-session": (S + "test_stripe_flow.py", "test_the_payment_session_is_replayed_not_duplicated"),
    "/v1/orders/{id}/payment-session": (S + "test_stripe_flow.py", "test_the_payment_session_is_replayed_not_duplicated"),
    "/v1/orders/{id}/payment-check": (S + "test_stripe_flow.py", "test_checking_the_payment_twice_pays_once"),
    "/v1/couriers": (S + "test_deliveries.py", "test_a_courier_profile_is_admin_only_and_one_identity_cannot_have_two_profiles"),
    **{f"/v1/deliveries/{{id}}/{a}": (S + "test_deliveries.py", "test_the_whole_delivery_flow_moves_the_order_and_consumes_the_stock_once") for a in ("ready", "assign", "pickup", "start", "confirm")},
    "/v1/deliveries/{id}/reassign": (S + "test_deliveries.py", "test_assignment_rules_capacity_availability_and_reassignment_are_traced"),
    "/v1/deliveries/{id}/unassign": (S + "test_deliveries.py", "test_the_server_refuses_transitions_out_of_order"),
    **{f"/v1/deliveries/{{id}}/{a}": (S + "test_deliveries.py", "test_failed_attempts_retry_then_return_and_no_early_restock") for a in ("incident", "return", "return/receive")},
    **{f"/v1/alert-incidents/{{id}}/{a}": (AL, "test_every_human_action_can_be_replayed_without_a_second_effect") for a in ("acknowledge", "assign", "comment", "defer", "dismiss")},
    "/v1/alert-subscriptions": (AL, "test_subscriptions_are_admin_only_validated_and_a_deactivated_one_receives_nothing"),
    "/v1/reports/weekly-revenue/requests": (WR, "test_a_rerun_of_the_same_week_creates_no_duplicate_and_sends_no_new_email"),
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
    "/v1/assistant/providers/{name}/probe": (ASSISTANT, "test_probing_twice_only_tests_the_provider_again"),
    "/v1/auth/token": (AUTH, "test_a_code_and_a_refresh_token_work_only_once"),
    "/v1/auth/refresh": (AUTH, "test_a_code_and_a_refresh_token_work_only_once"),
    "/v1/auth/logout": (AUTH, "test_full_login_refresh_and_logout_through_the_gateway"),
}


BS, BR, BA = S + "test_burst_services.py", R + "test_burst_repairs.py", A + "test_burst_assistant.py"
UNITS = (BS, "test_unit_reception_check_reservation_release_and_installation_sent_at_once_count_once")
STOCKING = (BS, "test_a_stock_receipt_confirmation_and_consumption_sent_at_once_count_once")
LOGIN = (BS, "test_a_code_a_refresh_token_and_a_logout_sent_at_once_are_used_once")
TASKS = (BA, "test_resume_cancel_and_ack_sent_at_once_act_once")
RECEIPT_ADMIN = (BA, "test_receipt_revalidation_rejection_and_cancellation_sent_at_once_move_no_stock")
DRAFT = (BA, "test_a_purchase_draft_created_decided_and_executed_at_once_counts_once")

# Envois simultanés : la même requête libérée au même instant.
CONCURRENT = {
    "/v1/carts/activity": (S + "test_cart_activity.py", "test_the_same_cart_signal_sent_at_once_writes_one_event"),
    "/v1/catalog/products/{product_id}/images": (S + "test_product_images.py", "test_the_same_photo_sent_at_once_is_stored_once"),
    "/v1/catalog/library": (S + "test_image_library.py", "test_the_same_image_imported_at_once_exists_once"),
    "/v1/catalog/products/{product_id}/images/library": (S + "test_image_library.py", "test_attaching_the_same_image_at_once_associates_it_once"),
    "/v1/catalog/referentials/{kind}": (S + "test_image_library.py", "test_the_same_sector_added_at_once_creates_one"),
    "/v1/customers": (BS, "test_the_same_customer_sent_at_once_is_created_once"),
    "/v1/orders": (ORDERS, "test_same_key_sent_concurrently_creates_a_single_order"),
    "/v1/orders/{id}/transitions": (BS, "test_order_transitions_sent_at_once_move_the_order_and_the_stock_once"),
    "/v1/orders/{id}/cancel": (BS, "test_cancellations_sent_at_once_refund_and_release_once"),
    "/v1/payments/{id}/refund": (BS, "test_cancellations_sent_at_once_refund_and_release_once"),
    "/v1/payments/{id}/checkout-session": (S + "test_stripe_flow.py", "test_payment_sessions_asked_at_once_create_one_session"),
    "/v1/orders/{id}/payment-session": (S + "test_stripe_flow.py", "test_payment_sessions_asked_at_once_create_one_session"),
    "/v1/orders/{id}/payment-check": (S + "test_stripe_flow.py", "test_payment_checks_sent_at_once_pay_once"),
    "/v1/payments": (S + "test_payment_service.py", "test_concurrent_payments_for_one_order_charge_once"),
    "/v1/couriers": (BS, "test_the_same_courier_identity_created_at_once_makes_one_profile"),
    "/v1/deliveries/{id}/assign": (BS, "test_two_couriers_assigned_at_once_only_one_assignment_wins"),
    **{f"/v1/deliveries/{{id}}/{a}": (BS, "test_delivery_actions_sent_at_once_act_once") for a in ("ready", "reassign", "unassign", "pickup", "start", "confirm", "incident", "return", "return/receive")},
    **{f"/v1/alert-incidents/{{id}}/{a}": (AL, "test_human_actions_sent_at_once_act_once") for a in ("acknowledge", "assign", "comment", "defer", "dismiss")},
    "/v1/alert-subscriptions": (AL, "test_the_same_subscription_created_at_once_is_created_once"),
    "/v1/reports/weekly-revenue/requests": (WR, "test_simultaneous_requests_for_one_week_create_exactly_one_request"),
    "/v1/inventory": STOCKING,
    "/v1/inventory/reservations": (S + "test_stock_service.py", "test_same_idempotency_key_sent_concurrently_reserves_once"),
    "/v1/inventory/reservations/{id}/confirm": STOCKING,
    "/v1/inventory/reservations/{id}/release": (S + "test_stock_service.py", "test_concurrent_releases_decrement_only_once"),
    "/v1/inventory/reservations/{id}/consume": STOCKING,
    **{f"/v1/inventory/units{path}": UNITS for path in ("", "/{id}/quality-checks", "/{id}/reserve", "/{id}/release", "/{id}/install")},
    "/v1/repairs": (BR, "test_the_same_request_sent_at_once_creates_one_repair"),
    "/v1/repairs/{id}/match": (BR, "test_matching_sent_at_once_writes_one_new_round"),
    "/v1/repairs/{id}/proposals/{pid}/accept": (BR, "test_accepting_at_once_reserves_once_and_keeps_the_reservation"),
    "/v1/repairs/{id}/proposals/{pid}/reject": (BR, "test_rejecting_at_once_records_one_refusal"),
    "/v1/repairs/{id}/cancel": (BR, "test_cancelling_at_once_releases_once"),
    "/v1/repairs/{id}/complete": (R + "test_repairs.py", "test_two_simultaneous_completions_write_one_history_line_and_one_event"),
    "/v1/assistant/chat": (BA, "test_the_same_message_sent_at_once_creates_one_task"),
    "/v1/customer-assistant/chat": (BA, "test_the_same_message_sent_at_once_creates_one_task"),
    **{f"/v1/{who}/{path}": TASKS for who in ("assistant", "customer-assistant") for path in ("tasks/{task_id}/cancel", "tasks/{task_id}/resume", "actions/{action_id}/ack")},
    "/v1/assistant/reports": (BA, "test_the_same_report_asked_at_once_is_stored_once"),
    "/v1/assistant/automations/run": (BA, "test_automations_run_at_once_process_each_window_once"),
    "/v1/assistant/receipts": (BA, "test_a_receipt_uploaded_and_applied_at_once_adds_the_stock_once"),
    "/v1/assistant/receipts/{bid}/apply": (BA, "test_a_receipt_uploaded_and_applied_at_once_adds_the_stock_once"),
    **{f"/v1/assistant/receipts/{{bid}}/{path}": RECEIPT_ADMIN for path in ("revalidate", "cancel", "lines/{line_ref}/reject")},
    "/v1/assistant/proposals": DRAFT,
    **{f"/v1/assistant/proposals/{{pid}}/{path}": DRAFT for path in ("submit", "approve", "reject", "execute")},
    "/v1/assistant/providers/{name}/probe": (BA, "test_probes_sent_at_once_only_test_the_provider"),
    **{f"/v1/auth/{path}": LOGIN for path in ("token", "refresh", "logout")},
}


@pytest.mark.parametrize("table", [COVERED, CONCURRENT], ids=["successifs", "simultanés"])
def test_every_post_of_the_contract_has_a_replay_test(table):
    posts = {p for p, v in SPEC["paths"].items() if "post" in v}
    assert posts == set(table), f"sans test : {sorted(posts - set(table))} ; entrées inutiles : {sorted(set(table) - posts)}"


def test_the_referenced_tests_exist():
    missing = []
    for file, name in sorted(set(COVERED.values()) | set(CONCURRENT.values())):
        defined = {n.name for n in ast.parse((ROOT / file).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
        if name not in defined:
            missing.append(f"{file}::{name}")
    assert missing == []
