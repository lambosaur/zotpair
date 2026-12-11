"""Matching of unmatched items by identifiers (spec section 6.3)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from zotpair.identifiers import ORDER, Identifiers, compare


class _Index:
    """Find candidate items that share an identifier value or a title key."""

    def __init__(self, items: dict[str, Identifiers]) -> None:
        self.items = items
        self.by_value: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.by_title: dict[tuple[str, str, str], set[str]] = defaultdict(set)
        for key, ids in items.items():
            self.add(key, ids)

    def add(self, key: str, ids: Identifiers) -> None:
        self.items[key] = ids
        for kind in ORDER:
            for value in ids.values(kind):
                self.by_value[(kind, value)].add(key)
        if ids.title is not None:
            self.by_title[ids.title].add(key)

    def remove(self, key: str) -> None:
        ids = self.items.pop(key)
        for kind in ORDER:
            for value in ids.values(kind):
                self.by_value[(kind, value)].discard(key)
        if ids.title is not None:
            self.by_title[ids.title].discard(key)

    def find(self, ids: Identifiers) -> tuple[list[str], list[str]]:
        """Return (keys that match, keys that are possibly the same document)."""
        candidates: set[str] = set()
        for kind in ORDER:
            for value in ids.values(kind):
                candidates |= self.by_value.get((kind, value), set())
        if ids.title is not None:
            candidates |= self.by_title.get(ids.title, set())
        matches, maybes = [], []
        for key in sorted(candidates):
            verdict = compare(ids, self.items[key])
            if verdict == "match":
                matches.append(key)
            elif verdict == "maybe":
                maybes.append(key)
        return matches, maybes


@dataclass
class MatchResult:
    """The result of matching the unmatched items of both sides."""

    pairs: list[tuple[str, list[str]]] = field(default_factory=list)  # personal, group keys
    group_duplicates: list[tuple[str, str]] = field(default_factory=list)  # matched personal, group
    # personal item, and the item with the same identifier (a group item or another personal item)
    personal_duplicates: list[tuple[str, str]] = field(default_factory=list)
    identity: list[tuple[str, str]] = field(default_factory=list)  # personal, group
    new_personal: list[str] = field(default_factory=list)  # to create in the group
    new_group: list[str] = field(default_factory=list)  # to create in the personal library


def match_items(
    personal: dict[str, Identifiers],
    group: dict[str, Identifiers],
    matched_personal: dict[str, Identifiers],
    matched_group: dict[str, Identifiers],
) -> MatchResult:
    """Match unmatched personal items with unmatched group items.

    All identifier matches come first; title identity applies only to the items left.

    Args:
        personal: unmatched personal items in the tree.
        group: unmatched group items in the tree.
        matched_personal: personal items that already have a match.
        matched_group: every group key of every match (duplicates included).

    Returns:
        The new matches, the duplicates, the identity conflicts, and the items to create.
    """
    result = MatchResult()
    free_group = _Index(dict(group))
    taken_group = _Index(dict(matched_group))
    known_personal = _Index(dict(matched_personal))
    in_identity: set[str] = set()

    rest = []
    for pkey in sorted(personal):
        ids = personal[pkey]
        matches, _ = free_group.find(ids)
        if not matches:
            rest.append(pkey)
            continue
        result.pairs.append((pkey, matches))
        for gkey in matches:
            taken_group.add(gkey, free_group.items[gkey])
            free_group.remove(gkey)
        known_personal.add(pkey, ids)

    # Title identity only after all identifier matches: a group item is never in both.
    for pkey in rest:
        ids = personal[pkey]
        _, maybes = free_group.find(ids)
        twins, _ = taken_group.find(ids)
        own_twins, _ = known_personal.find(ids)
        if twins or own_twins:
            result.personal_duplicates.append((pkey, (twins or own_twins)[0]))
            continue
        if maybes:
            for gkey in maybes:
                result.identity.append((pkey, gkey))
                in_identity.add(gkey)
            continue
        result.new_personal.append(pkey)
        known_personal.add(pkey, ids)

    for gkey in sorted(free_group.items):
        if gkey in in_identity:
            continue
        ids = free_group.items[gkey]
        matches, _ = known_personal.find(ids)
        if matches:
            result.group_duplicates.append((matches[0], gkey))
        else:
            result.new_group.append(gkey)
    return result
