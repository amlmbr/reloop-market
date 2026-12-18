"""Trous d'offsets, front de progression et conditions de publication de l'instantané (sans Spark)."""
import pytest

import offsets as O


def stat(partition, first, last, count, topic="t"):
    return {"topic": topic, "partition": partition, "first": first, "last": last, "count": count}


def test_a_batch_that_continues_exactly_where_the_previous_one_stopped_has_no_gap():
    assert O.detect_gaps([stat(0, 10, 19, 10)], {("t", 0): 10}) == []


def test_messages_deleted_by_kafka_before_being_read_are_reported_with_their_number():
    gaps = O.detect_gaps([stat(0, 40, 49, 10)], {("t", 0): 10})
    assert gaps == [{"topic": "t", "partition": 0, "expected": 10, "first_available": 40, "lost": 30}]


def test_a_hole_inside_a_batch_is_reported():
    assert O.detect_gaps([stat(1, 0, 9, 7)], {}) == [{"topic": "t", "partition": 1, "expected": None, "first_available": 0, "lost": 3}]


def test_a_new_partition_without_history_has_no_gap_before_its_first_message():
    assert O.detect_gaps([stat(2, 5, 5, 1)], {}) == []


def test_the_front_never_goes_backwards_when_a_batch_is_replayed():
    known = {("t", 0): 50}
    assert O.front({("t", 0): 19}, known) == {("t", 0): 50}
    assert O.front({("t", 0): 59, ("t", 1): 3}, known) == {("t", 0): 60, ("t", 1): 4}


def test_the_snapshot_waits_for_curated_to_have_processed_the_prefix_even_when_raw_is_ahead():
    cut = {0: 100, 1: 40}
    assert O.snapshot_ready(cut, {0: 100, 1: 40}, [0, 1]) == []
    assert O.snapshot_ready(cut, {0: 90, 1: 40}, [0, 1]) == ["partition 0 : traitement à l'offset 90, coupure 100"]


def test_an_empty_partition_is_expected_and_needs_nothing_but_an_unprocessed_one_blocks():
    assert O.snapshot_ready({0: 5}, {0: 5}, [0, 1, 2]) == []                  # partitions 1 et 2 vides : coupure 0
    assert O.snapshot_ready({0: 5, 2: 3}, {0: 5}, [0, 1, 2]) == ["partition 2 : traitement à l'offset 0, coupure 3"]
