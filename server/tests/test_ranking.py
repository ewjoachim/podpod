import random

import pytest
from podpod.ranking import DIGITS, key_between


def test_basic_ordering() -> None:
    first = key_between(None, None)
    after = key_between(first, None)
    before = key_between(None, first)
    middle = key_between(before, first)
    assert before < middle < first < after


def test_rejects_inverted_bounds() -> None:
    with pytest.raises(ValueError, match=">="):
        key_between("b", "a")


def test_random_inserts_stay_ordered_and_short() -> None:
    rng = random.Random(42)
    keys = [key_between(None, None)]
    for _ in range(2000):
        i = rng.randint(0, len(keys))
        before = keys[i - 1] if i > 0 else None
        after = keys[i] if i < len(keys) else None
        key = key_between(before, after)
        assert (before is None or before < key) and (after is None or key < after)
        assert not key.endswith(DIGITS[0])  # always leaves room in front
        keys.insert(i, key)
    assert keys == sorted(keys)
    assert max(map(len, keys)) < 20


def test_repeated_insert_at_front_and_back() -> None:
    keys = [key_between(None, None)]
    for _ in range(500):
        keys.insert(0, key_between(None, keys[0]))
        keys.append(key_between(keys[-1], None))
    assert keys == sorted(keys)
