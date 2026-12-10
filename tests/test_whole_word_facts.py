"""Part 18 (P6): the added-fact check matches whole words and whole numbers only."""

import pytest

from app.validation.checks import added_facts


@pytest.mark.parametrize("draft, notes", [
    ("Worked 5 hours", "worked 15 hours"),          # 5 is not in 15
    ("Worked 15 hours", "worked 5 hours"),
    ("Met on 17/08", "met on 117/08"),
    ("Met on 17/08", "met on 17/080"),
    ("Started at 9:00", "started at 19:00"),
    ("Started at 10:30", "started at 10:300"),
    ("Called Bob", "called bobby"),                 # a name inside a longer word
])
def test_a_part_of_a_longer_number_or_word_is_not_a_match(draft, notes):
    assert added_facts(draft, notes) != []


@pytest.mark.parametrize("draft, notes", [
    ("Worked 5 hours", "worked 5 hours"),
    ("Met on 17/08", "met on 17/08"),
    ("Started at 09:00", "started at 9:00"),        # same time, written differently
    ("Started at 9:00", "started at 09:00"),
    ("Called Bob", "called bob about it"),
    ("Fixed the Login-page", "fixed the login-page"),
])
def test_the_same_whole_number_or_word_still_matches(draft, notes):
    assert added_facts(draft, notes) == []


def test_only_the_missing_parts_are_listed():
    assert added_facts("Met Bob on 17/08 at 9:00", "met bob on 17/8 at 19:00") == ["9:00"]
