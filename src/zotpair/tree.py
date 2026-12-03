"""Read the tree of each side through the local API (spec section 6.1, step 5)."""

from __future__ import annotations

import re
from typing import Any

from zotpair.api import Library, LocalApi
from zotpair.config import Config
from zotpair.errors import MissingError
from zotpair.model import GROUP_ROOT, Attachment, Folder, Item, Note, Side, Tree

KEY = re.compile(r"^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$")


def collection_paths(collections: list[dict[str, Any]]) -> dict[str, str]:
    """Return the full path of each collection: `00_all_projects/PANORAMA`."""
    by_key = {c["key"]: c["data"] for c in collections}
    paths: dict[str, str] = {}
    for key in by_key:
        parts = []
        current: str | bool = key
        seen = set()
        while isinstance(current, str) and current in by_key and current not in seen:
            seen.add(current)
            parts.append(str(by_key[current]["name"]))
            current = by_key[current].get("parentCollection") or False
        paths[key] = "/".join(reversed(parts))
    return paths


def resolve_collection(
    collections: list[dict[str, Any]], wanted: str, where: str, config_key: str, config_path: str
) -> str:
    """Return the key of a collection given by key or by path, or stop with exit code 5."""
    live = [c for c in collections if not c["data"].get("deleted")]
    keys = {c["key"] for c in live}
    if KEY.match(wanted) and wanted in keys:
        return wanted
    paths = collection_paths(live)
    found = [k for k, p in paths.items() if p == wanted.strip("/")]
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        raise MissingError(
            f'{where} collection path "{wanted}" names {len(found)} collections. '
            f"Use the collection key in {config_key} of {config_path}."
        )
    raise MissingError(
        f'{where} collection "{wanted}" not found. Check {config_key} in {config_path}.'
    )


def _review_folder(collections: list[dict[str, Any]], root: str, name: str) -> str | None:
    parent: str | bool = False if root == GROUP_ROOT else root
    for c in collections:
        data = c["data"]
        if data.get("deleted"):
            continue
        if data.get("name") == name and (data.get("parentCollection") or False) == parent:
            return str(c["key"])
    return None


def read_tree(
    api: LocalApi,
    lib: Library,
    cfg: Config,
    root: str,
    root_name: str,
    matched_keys: set[str],
) -> Tree:
    """Read one side: folders, items (trash included), child notes, attachments, relations."""
    side: Side = "personal" if lib.side == "personal" else "group"
    collections = api.collections(lib)
    review = _review_folder(collections, root, cfg.review_folder(side))
    live = {c["key"]: c for c in collections if not c["data"].get("deleted")}
    children: dict[str | bool, list[str]] = {}
    for key, c in live.items():
        children.setdefault(c["data"].get("parentCollection") or False, []).append(key)

    tree = Tree(side=side, root=root, root_name=root_name, review=review)
    start: str | bool = False if root == GROUP_ROOT else root
    todo = [k for k in children.get(start, []) if k != review]
    while todo:
        key = todo.pop()
        data = live[key]["data"]
        parent = data.get("parentCollection") or False
        tree.folders[key] = Folder(
            key=key,
            name=str(data["name"]),
            parent=root if parent is False else str(parent),
            version=int(live[key]["version"]),
        )
        todo.extend(children.get(key, []))
    review_keys = tree.review_keys
    if review is not None:
        review_keys.add(review)
        stack = [review]
        while stack:
            current = stack.pop()
            for sub in children.get(current, []):
                review_keys.add(sub)
                stack.append(sub)
    tree.other_collections = {
        k: str(c["data"]["name"])
        for k, c in live.items()
        if k not in tree.folders and k != root and k not in review_keys
    }

    raw: dict[str, dict[str, Any]] = {}
    if root == GROUP_ROOT:
        for obj in api.library_items(lib):
            raw[obj["key"]] = obj
    else:
        for key in [root, *tree.folders, *([review] if review else [])]:
            for obj in api.collection_items(lib, key):
                raw[obj["key"]] = obj
    missing = sorted(k for k in matched_keys if k not in raw)
    if missing:
        for obj in api.items_by_key(lib, missing):
            raw[obj["key"]] = obj
            if not obj["data"].get("parentItem"):
                # A matched item outside the tree: its shared notes still count.
                for child in api.children(lib, obj["key"]):
                    raw[child["key"]] = child

    tree_folders = set(tree.folders) | {root}
    for key, obj in raw.items():
        data = obj["data"]
        if data.get("parentItem") or data.get("itemType") == "annotation":
            continue
        cols = set(data.get("collections") or [])
        in_review = bool(cols & review_keys)
        folders = cols & tree_folders
        if root == GROUP_ROOT and not folders and not in_review:
            folders = {GROUP_ROOT}
        tree.items[key] = Item(
            key=key,
            version=int(obj.get("version", data.get("version", 0))),
            data=data,
            folders=frozenset(folders),
            in_review=in_review,
        )
    for key, obj in raw.items():
        data = obj["data"]
        parent = data.get("parentItem")
        if not parent or parent not in tree.items:
            continue
        if data.get("itemType") == "note":
            tree.items[parent].notes[key] = Note(key=key, version=int(obj["version"]), data=data)
        elif data.get("itemType") == "attachment":
            tree.items[parent].attachments.append(Attachment(key=key, data=data))
    for key, item in tree.items.items():
        if item.trashed:
            continue
        replaces = (item.data.get("relations") or {}).get("dc:replaces") or []
        for uri in [replaces] if isinstance(replaces, str) else replaces:
            if isinstance(uri, str) and "/items/" in uri:
                tree.replaced_by[uri.rsplit("/", 1)[-1]] = key
    return tree
