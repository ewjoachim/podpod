"""Fractional indexing: order keys you can always insert between, so a move writes one row.

Keys are strings over a base-62 alphabet, compared as plain strings (which is how SQLite
sorts TEXT). A key never ends with the lowest digit, which guarantees there's always room
before it.
"""

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_INDEX = {c: i for i, c in enumerate(DIGITS)}


def _midpoint(a: str, b: str | None) -> str:
    """A key strictly between a and b (a < b; "" = start, None = end)."""
    if b is not None:
        n = 0
        while n < len(b) and (a[n] if n < len(a) else DIGITS[0]) == b[n]:
            n += 1
        if n > 0:
            return b[:n] + _midpoint(a[n:], b[n:])
    da = _INDEX[a[0]] if a else 0
    db = _INDEX[b[0]] if b else len(DIGITS)
    if db - da > 1:
        return DIGITS[(da + db) // 2]
    if b is not None and len(b) > 1:
        return b[0]
    return DIGITS[da] + _midpoint(a[1:], None)


def key_between(before: str | None, after: str | None) -> str:
    """A key that sorts after ``before`` and before ``after`` (either may be None)."""
    if before is not None and after is not None and before >= after:
        msg = f"{before!r} >= {after!r}"
        raise ValueError(msg)
    return _midpoint(before or "", after)
