"""The `config.yaml` of a pair: defaults, validation and the file that `init` writes (spec 4.1)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from zotpair import yamlio
from zotpair.errors import ConfigError

FolderMode = Literal["mirror", "ignore"]
MetadataUpdate = Literal["none", "fill_empty", "overwrite"]
AttachmentPush = Literal["none", "stripped_pdf_on_create"]

FOLDER_MODES = ("mirror", "ignore")
METADATA_UPDATES = ("none", "fill_empty", "overwrite")
ATTACHMENT_PUSHES = ("none", "stripped_pdf_on_create")

# The keys of the file. A nested dict is a section. A tuple of strings lists the allowed values;
# a type, or a tuple of types, gives the allowed types.
_SCHEMA: dict[str, Any] = {
    "personal": {"collection": (str, int)},
    "group": {"id": int, "collection": (str, int, type(None))},
    "review_folders": {"personal": str, "group": str},
    "folders": FOLDER_MODES,
    "tags": {"prefix": str},
    "notes": {"tag_prefix": str},
    "metadata_update": METADATA_UPDATES,
    "attachments": {"push": ATTACHMENT_PUSHES},
    "item_types": (str, list),
    "logs": {"keep": int},
}
_REQUIRED = ("personal.collection", "group.id")


@dataclass(frozen=True)
class Config:
    """The validated config of one pair."""

    personal_collection: str
    group_id: int
    group_collection: str | None = None
    review_personal: str = "00_removed_in_group"
    review_group: str = "00_to_remove"
    folders: FolderMode = "mirror"
    tag_prefix: str = "shared:"
    note_tag_prefix: str = "shared:"
    metadata_update: MetadataUpdate = "fill_empty"
    attachments_push: AttachmentPush = "none"
    item_types: tuple[str, ...] | None = None  # None: all item types
    logs_keep: int = 30

    def review_folder(self, side: str) -> str:
        """Return the name of the review folder of one side."""
        return self.review_personal if side == "personal" else self.review_group


def _check(section: dict[str, Any], schema: dict[str, Any], prefix: str, path: Path) -> None:
    for key, value in section.items():
        name = f"{prefix}{key}"
        if key not in schema:
            raise ConfigError(f'Unknown key "{name}" in {path}. Remove it or fix its name.')
        rule = schema[key]
        if isinstance(rule, dict):
            if not isinstance(value, dict):
                raise ConfigError(f'Key "{name}" in {path} must be a section with keys.')
            _check(value, rule, f"{name}.", path)
        elif isinstance(rule, tuple) and all(isinstance(r, str) for r in rule):
            if value not in rule:
                allowed = " | ".join(rule)
                raise ConfigError(
                    f'Key "{name}" in {path} has value "{value}". Use one of: {allowed}.'
                )
        elif rule is int:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ConfigError(f'Key "{name}" in {path} must be a whole number.')
        elif not isinstance(value, rule):
            raise ConfigError(f'Key "{name}" in {path} has a value of the wrong type.')


def parse(data: object, path: Path) -> Config:
    """Validate the content of a config file and return the config."""
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must hold a YAML mapping. Compare it with `zotpair init`.")
    _check(data, _SCHEMA, "", path)
    for dotted in _REQUIRED:
        section, key = dotted.split(".")
        if data.get(section, {}).get(key) is None:
            raise ConfigError(f'Key "{dotted}" is missing in {path}. Add it.')
    group = data["group"]
    item_types = data.get("item_types", "all")
    if isinstance(item_types, str):
        if item_types != "all":
            raise ConfigError(
                f'Key "item_types" in {path} has value "{item_types}". Use all, or a list of types.'
            )
        types: tuple[str, ...] | None = None
    else:
        if not item_types or not all(isinstance(t, str) for t in item_types):
            raise ConfigError(f'Key "item_types" in {path} must be "all" or a list of item types.')
        types = tuple(item_types)
    review = data.get("review_folders", {})
    names = {
        side: review.get(side, Config.review_personal if side == "personal" else Config.review_group)
        for side in ("personal", "group")
    }
    for side, name in names.items():
        if not name.strip() or "/" in name:
            raise ConfigError(
                f'Key "review_folders.{side}" in {path} must be a folder name, without "/".'
            )
    if names["personal"] == names["group"]:
        raise ConfigError(f'Keys "review_folders.personal" and ".group" in {path} must differ.')
    for key, value in (
        ("tags.prefix", data.get("tags", {}).get("prefix", Config.tag_prefix)),
        ("notes.tag_prefix", data.get("notes", {}).get("tag_prefix", Config.note_tag_prefix)),
    ):
        if not value.strip():
            raise ConfigError(
                f'Key "{key}" in {path} is empty: every tag or note would cross. Set a prefix.'
            )
    keep = data.get("logs", {}).get("keep", 30)
    if keep < 1:
        raise ConfigError(f'Key "logs.keep" in {path} must be 1 or more.')
    group_collection = group.get("collection")
    return Config(
        # A key with digits only, such as 23456789, reaches here as a number.
        personal_collection=str(data["personal"]["collection"]),
        group_id=group["id"],
        group_collection=None if group_collection is None else str(group_collection),
        review_personal=review.get("personal", Config.review_personal),
        review_group=review.get("group", Config.review_group),
        folders=data.get("folders", Config.folders),
        tag_prefix=data.get("tags", {}).get("prefix", Config.tag_prefix),
        note_tag_prefix=data.get("notes", {}).get("tag_prefix", Config.note_tag_prefix),
        metadata_update=data.get("metadata_update", Config.metadata_update),
        attachments_push=data.get("attachments", {}).get("push", Config.attachments_push),
        item_types=types,
        logs_keep=keep,
    )


def load(path: Path) -> Config:
    """Read and validate `config.yaml`."""
    if not path.is_file():
        raise ConfigError(f"Config file {path} not found. Create it with `zotpair init`.")
    try:
        data = yamlio.load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML syntax error in {path}: {exc}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    return parse(data, path)


def render(personal: str, personal_comment: str, group_id: int, group_comment: str) -> str:
    """Return the text of a new `config.yaml` with the defaults of spec section 4.1."""
    return f"""\
personal:
  collection: "{personal}"   # {personal_comment}
group:
  id: {group_id}   # {group_comment}
  collection: null   # null = whole group library; else path or key
review_folders:
  personal: "00_removed_in_group"   # created by zotpair in the personal tree root
  group: "00_to_remove"   # created by zotpair in the group tree root
folders: mirror   # mirror | ignore
tags:
  prefix: "shared:"   # only tags with this prefix cross
notes:
  tag_prefix: "shared:"   # only notes with a tag with this prefix cross
metadata_update: fill_empty   # none | fill_empty | overwrite
attachments:
  push: none   # none | stripped_pdf_on_create (only for items created after you turn it on)
item_types: all   # all | list of Zotero item types
logs:
  keep: 30
"""
