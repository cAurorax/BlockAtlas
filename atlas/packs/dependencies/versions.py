"""Fabric predicates. Return None if a constraint cannot be interpreted safely."""

import re
from functools import lru_cache
from itertools import zip_longest


@lru_cache(maxsize=4096)
def _parse(text):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)*)(?:-([a-zA-Z0-9.-]*))?(?:\+.*)?", text)
    if not match or len(text) > 256:
        return None
    numbers, pre = match.groups()
    return tuple(map(int, numbers.split("."))), pre


def _cmp(a, b):
    for left, right in zip_longest(a[0], b[0], fillvalue=0):
        if left != right:
            return 1 if left > right else -1
    if a[1] == b[1]:
        return 0
    if a[1] is None or b[1] is None:
        return 1 if a[1] is None else -1
    for left, right in zip_longest(a[1].split("."), b[1].split(".")):
        if left == right:
            continue
        if left is None or right is None:
            return 1 if right is None else -1
        if left.isdigit() and right.isdigit():
            if int(left) == int(right):
                continue
            return 1 if int(left) > int(right) else -1
        if left.isdigit() != right.isdigit():
            return -1 if left.isdigit() else 1
        return 1 if left > right else -1
    return 0


def _term(actual, term):
    if term == "*":
        return True
    op, expected = re.fullmatch(r"(>=|<=|>|<|=|~|\^)?(.*)", term).groups()
    if not expected or expected[0] in "<>~=^!|" or "," in expected:
        return None
    left = _parse(actual)
    wildcard = re.fullmatch(r"(\d+(?:\.\d+)*)(?:\.[xX*])+", expected)
    if wildcard:
        if not left or op not in (None, "="):
            return None
        prefix = tuple(map(int, wildcard[1].split(".")))
        return (left[0] + (0,) * len(prefix))[: len(prefix)] == prefix
    right = _parse(expected)
    if not left or not right:
        return actual == expected if op in (None, "=") else None
    value = _cmp(left, right)
    if op in ("~", "^"):
        count = 2 if op == "~" else 1
        return value >= 0 and (left[0] + (0,))[:count] == (right[0] + (0,))[:count]
    return {
        None: value == 0,
        "=": value == 0,
        ">": value > 0,
        ">=": value >= 0,
        "<": value < 0,
        "<=": value <= 0,
    }[op]


def matches(version, constraint):
    if isinstance(constraint, list):
        answers = [matches(version, part) for part in constraint if isinstance(part, str)]
        return True if True in answers else None if not answers or None in answers else False
    if not version or not isinstance(constraint, str) or len(constraint) > 256:
        return None
    answers = [_term(str(version), part) for part in constraint.split()]
    return False if False in answers else None if None in answers else True
