"""Apply a plan through the local API, in the order of spec section 6.4.

Each write passes the write guard first. `state.json` is saved after each batch, so a crash or a
412 response keeps the matches of the batches that Zotero accepted.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import pikepdf

from zotpair import pdf
from zotpair.api import BATCH, Library, LocalApi, WriteResult, write_token
from zotpair.errors import ApiError, PreconditionFailed, UnresolvedRef, WriteGuardError
from zotpair.guard import WriteGuard
from zotpair.logs import RunLog
from zotpair.model import (
    GROUP_ROOT,
    SIDES,
    Side,
    Tree,
    item_content_hash,
    note_hash,
    other,
    tag_names,
)
from zotpair.plan import (
    Action,
    CreateFolder,
    CreateItem,
    CreateNote,
    DeleteFolder,
    Plan,
    Ref,
    ReviewItem,
    TrashNote,
    UpdateFolder,
    UpdateItem,
    UpdateNote,
    UploadPdf,
)
from zotpair.state import ItemMatch, KeyPair, PendingCreate, PendingUpload, State

A = TypeVar("A", bound=Action)
# Keys that a field update must never carry: the applier sets them itself, after the guard checks.
RESERVED = {"key", "version", "collections", "deleted", "parentItem", "tags", "relations", "itemType"}
NOTE_FIELDS = {"note", "tags"}
T = TypeVar("T")


def _chunks(seq: Sequence[T], size: int = BATCH) -> list[Sequence[T]]:
    return [seq[i : i + size] for i in range(0, len(seq), size)]


class Applier:
    """Write the actions of a plan. Create one applier for each run."""

    def __init__(
        self,
        api: LocalApi,
        libraries: dict[Side, Library],
        trees: dict[Side, Tree],
        plan: Plan,
        state: State,
        guard: WriteGuard,
        log: RunLog,
        save: Callable[[], None],
        warn: Callable[[str], None],
    ) -> None:
        self.api = api
        self.libs = libraries
        self.trees = trees
        self.plan = plan
        self.state = state
        self.guard = guard
        self.log = log
        self.save = save
        self.warn = warn
        self.review: dict[Side, str | None] = {s: trees[s].review for s in SIDES}
        self.written = 0
        self.warnings = 0
        self.retry = list(state.pending_uploads)  # failed uploads of earlier runs
        self.versions: dict[tuple[Side, str], int] = {}  # versions returned by this run's writes
        # Objects written in this run (for a note: its parent item); the snapshot re-reads them.
        self.written_keys: dict[Side, set[str]] = {"personal": set(), "group": set()}

    # ---- resolution of references ----

    def _counterpart(self, side: Side, key: str) -> str:
        if key == self.trees[side].root:
            return self.trees[other(side)].root
        for pair in self.state.folders:
            if getattr(pair, side) == key:
                return str(getattr(pair, other(side)))
        raise UnresolvedRef(f"No {other(side)} folder matches {side} folder {key}.")

    def folder_key(self, ref: Ref, side: Side) -> str | None:
        """Return the key of a folder on `side`. None is the group library root."""
        key = ref.key if ref.side == side else self._counterpart(ref.side, ref.key)
        return None if key == GROUP_ROOT else key

    def item_key(self, ref: Ref, side: Side) -> str:
        """Return the key of an item on `side`."""
        if ref.side == side:
            return ref.key
        for match in self.state.items:
            if ref.side == "personal" and match.personal == ref.key and match.group:
                return match.group[0]
            if ref.side == "group" and ref.key in match.group:
                return match.personal
        raise ApiError(f"No {side} item matches {ref.side} item {ref.key}.")

    def _collections(self, side: Side, refs: list[Ref], keep: list[str]) -> list[str]:
        keys = [k for k in (self.folder_key(r, side) for r in refs) if k is not None]
        return list(dict.fromkeys([*keep, *keys]))

    def _old_collections(self, side: Side, key: str) -> list[str]:
        item = self.trees[side].items.get(key)
        return list(item.data.get("collections") or []) if item else []

    def _version(self, side: Side, key: str, planned: int) -> int:
        """Return the version to send: the one returned by an earlier write of this run, if any."""
        return self.versions.get((side, key), planned)

    def _remember(self, side: Side, keys: dict[int, str], result: WriteResult) -> None:
        """Keep the new version of each written object, for later writes of the same run."""
        for index, key in keys.items():
            info = result.successful.get(index)
            if info is None:
                continue
            version = info.get("version") or (info.get("data") or {}).get("version")
            version = version or result.library_version
            if version:
                self.versions[(side, key)] = int(version)
            self.written_keys[side].add(self._parent_of(side, key) or key)

    def _parent_of(self, side: Side, key: str) -> str | None:
        """Return the parent item of a child note read in the tree, or None."""
        return next((i.key for i in self.trees[side].items.values() if key in i.notes), None)

    def _full(self, side: Side, key: str) -> dict[str, Any]:
        """Return the object as read, so an update is safe with patch or replace semantics."""
        item = self.trees[side].items.get(key)
        data = item.data if item is not None else None
        if data is None:
            note = next(
                (i.notes[key] for i in self.trees[side].items.values() if key in i.notes), None
            )
            data = note.data if note is not None else {}
        return {k: v for k, v in data.items() if k != "dateModified"}

    def _folder_object(self, side: Side, key: str) -> dict[str, Any]:
        tree = self.trees[side]
        folder = tree.folders[key]
        parent: str | bool = folder.parent
        if parent == GROUP_ROOT:
            parent = False
        return {"name": folder.name, "parentCollection": parent}

    # ---- writes ----

    def _post(
        self, side: Side, kind: str, objects: list[dict[str, Any]], create: bool
    ) -> WriteResult:
        lib = self.libs[side]
        self.guard.library(side, lib)
        result = self.api.post_objects(lib, kind, objects, write_token() if create else None)
        self.written += len(result.successful)
        return result

    def _journal(
        self, side: Side, kind: str, sent: list[tuple[str, str | None, str]]
    ) -> list[PendingCreate]:
        """Record the creates of a batch in state.json before sending it (source, parent, hash)."""
        sent_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        entries = [PendingCreate(side, kind, src, parent, h, sent_at) for src, parent, h in sent]
        self.state.pending_creates.extend(entries)
        self.save()
        return entries

    def _answered(self, entries: list[PendingCreate]) -> None:
        """Drop the journal entries of a batch that Zotero answered."""
        self.state.pending_creates = [e for e in self.state.pending_creates if e not in entries]

    def _raise_failed(
        self, side: Side, kind: str, objects: list[dict[str, Any]], result: WriteResult
    ) -> None:
        """Stop on the first failed object, after the caller recorded the successful ones."""
        if not result.failed:
            return
        index, info = min(result.failed.items())
        obj = objects[index]
        label = obj.get("key") or obj.get("title") or obj.get("name") or index
        done = len(result.successful) + len(result.unchanged)
        written = (
            f"Zotero wrote {done} of {len(objects)} objects of this batch; zotpair recorded them."
        )
        prefix = self.libs[side].prefix
        if info.get("code") == 412:
            raise PreconditionFailed(
                f"{kind} {label} in {prefix} changed in Zotero after zotpair read it. "
                f"{written} Run the sync again."
            )
        raise ApiError(
            f"Write of {kind} {label} in {prefix} failed "
            f"(code {info.get('code')}): {info.get('message')}. {written}"
        )

    def _logged(self, side: Side, action: str, **fields: Any) -> None:  # noqa: ANN401
        self.log.event("write", side=side, action=action, **fields)

    def run(self) -> int:
        """Apply all actions. Return the number of written objects."""
        self.state.items = self.plan.items
        self.state.folders = self.plan.folders
        self.state.notes = self.plan.notes
        self.state.pending_creates = []  # the planner recovered or re-planned every entry
        self.save()
        actions = self.plan.ordered()

        def of(kind: type[A]) -> list[A]:
            return [a for a in actions if isinstance(a, kind)]

        self._create_folders(of(CreateFolder))
        self._update_folders(of(UpdateFolder))
        self._create_items(of(CreateItem))
        self._update_items(of(UpdateItem))
        self._notes(of(CreateNote), of(UpdateNote), of(TrashNote))
        self._uploads(of(UploadPdf))
        self._retry_uploads()
        self._reviews(of(ReviewItem))
        self._delete_folders(of(DeleteFolder))
        return self.written

    def _create_folders(self, creates: list[CreateFolder]) -> None:
        """Create folders in passes: a folder waits until its parent exists on its side."""
        pending = list(creates)
        while pending:
            ready: list[tuple[CreateFolder, str | None]] = []
            for action in pending:
                try:
                    parent = self.folder_key(action.parent, action.side) if action.parent else None
                except UnresolvedRef:
                    continue
                ready.append((action, parent))
            if not ready:
                paths = ", ".join(f'"{a.path}"' for a in pending)
                raise ApiError(
                    f"zotpair cannot find the parent folder of {paths}. Nothing more was written. "
                    "This is a bug of zotpair: please report it with the log of this run."
                )
            for side in SIDES:
                batch = [(a, p) for a, p in ready if a.side == side]
                for chunk in _chunks(batch):
                    for action, parent in chunk:
                        self.guard.folder(side, parent, f'create folder "{action.path}"')
                    objects: list[dict[str, Any]] = [
                        {"name": a.name, "parentCollection": p or False} for a, p in chunk
                    ]
                    result = self._post(side, "collections", objects, create=True)
                    for index, (action, _) in enumerate(chunk):
                        if index not in result.successful:
                            continue
                        key = str(result.successful[index]["key"])
                        self.guard.created_folder(side, key)
                        self.written_keys[side].add(key)
                        if action.source is None:
                            self.review[side] = key
                        elif side == "group":
                            self.state.folders.append(KeyPair(action.source.key, key))
                        else:
                            self.state.folders.append(KeyPair(key, action.source.key))
                        self._logged(side, "create_folder", folder=key, path=action.path)
                    self.save()
                    self._raise_failed(side, "collections", objects, result)
            done_actions = {id(a) for a, _ in ready}
            pending = [a for a in pending if id(a) not in done_actions]

    def _update_folders(self, updates: list[UpdateFolder]) -> None:
        for side in SIDES:
            for chunk in _chunks([a for a in updates if a.side == side]):
                objects = []
                for action in chunk:
                    self.guard.folder(side, action.key, f'update folder "{action.path}"')
                    obj: dict[str, Any] = {
                        **self._folder_object(side, action.key),
                        "key": action.key,
                        "version": self._version(side, action.key, action.version),
                    }
                    if action.name is not None:
                        obj["name"] = action.name
                    if action.parent is not None:
                        parent = self.folder_key(action.parent, side)
                        self.guard.folder(side, parent, f'move folder "{action.path}"')
                        obj["parentCollection"] = parent or False
                    objects.append(obj)
                result = self._post(side, "collections", objects, create=False)
                self._remember(side, {i: a.key for i, a in enumerate(chunk)}, result)
                for index, action in enumerate(chunk):
                    if index not in result.failed:
                        self._logged(side, "update_folder", folder=action.key, to=action.to)
                self.save()
                self._raise_failed(side, "collections", objects, result)

    def _record_created_item(self, action: CreateItem, key: str) -> None:
        source = action.source.key
        if action.side == "group":
            for match in self.state.items:
                if match.personal == source:
                    match.group = [key, *(k for k in match.group if k != action.replaces)]
                    return
            self.state.items.append(ItemMatch(source, [key]))
        else:
            for match in self.state.items:
                if source in match.group:
                    match.personal = key
                    return
            self.state.items.append(ItemMatch(key, [source]))

    def _create_items(self, creates: list[CreateItem]) -> None:
        for side in SIDES:
            for chunk in _chunks([a for a in creates if a.side == side]):
                objects = []
                for action in chunk:
                    collections = self._collections(side, action.folders, [])
                    self.guard.membership(side, [], collections, f'create item "{action.title}"')
                    objects.append({**action.data, "collections": collections})
                entries = self._journal(
                    side,
                    "item",
                    [(a.source.key, None, item_content_hash(a.data)) for a in chunk],
                )
                result = self._post(side, "items", objects, create=True)
                self._answered(entries)
                for index, action in enumerate(chunk):
                    if index not in result.successful:
                        continue
                    key = str(result.successful[index]["key"])
                    self.guard.created_item(side, key)
                    self._record_created_item(action, key)
                    self.written_keys[side].add(key)
                    source = action.source.key
                    self._logged(side, "create", item=key, source=source, to=action.where)
                self.save()
                self._raise_failed(side, "items", objects, result)

    def _update_items(self, updates: list[UpdateItem]) -> None:
        for side in SIDES:
            for chunk in _chunks([a for a in updates if a.side == side]):
                objects = []
                for action in chunk:
                    what = f'update item {action.key} "{action.title}"'
                    self.guard.item(side, action.key, what)
                    reserved = sorted(RESERVED & set(action.fields))
                    if reserved:
                        raise WriteGuardError(
                            f"Write guard: {what} carries the reserved fields {reserved}. "
                            "Nothing more was written."
                        )
                    obj: dict[str, Any] = {
                        **self._full(side, action.key),
                        **action.fields,
                        "key": action.key,
                        "version": self._version(side, action.key, action.version),
                    }
                    if action.folders is not None:
                        new = self._collections(side, action.folders, action.keep_collections)
                        self.guard.membership(
                            side, self._old_collections(side, action.key), new, what
                        )
                        obj["collections"] = new
                    if action.tags is not None:
                        obj["tags"] = action.tags
                    if action.restore:
                        obj["deleted"] = 0
                    objects.append(obj)
                result = self._post(side, "items", objects, create=False)
                self._remember(side, {i: a.key for i, a in enumerate(chunk)}, result)
                for index, action in enumerate(chunk):
                    if index not in result.failed:
                        self._logged(side, "update", item=action.key, changes=action.changes)
                self.save()
                self._raise_failed(side, "items", objects, result)

    def _notes(
        self, creates: list[CreateNote], updates: list[UpdateNote], trashes: list[TrashNote]
    ) -> None:
        for side in SIDES:
            for chunk in _chunks([a for a in creates if a.side == side]):
                objects = []
                for action in chunk:
                    parent = self.item_key(action.parent, side)
                    self.guard.item(side, parent, f'create note "{action.title}"')
                    objects.append({**action.data, "parentItem": parent})
                entries = self._journal(
                    side,
                    "note",
                    [
                        (
                            a.source.key,
                            a.parent.key,
                            note_hash(str(a.data.get("note") or ""), tag_names(a.data)),
                        )
                        for a in chunk
                    ],
                )
                result = self._post(side, "items", objects, create=True)
                self._answered(entries)
                for index, action in enumerate(chunk):
                    if index not in result.successful:
                        continue
                    key = str(result.successful[index]["key"])
                    self.guard.created_item(side, key)
                    pair = (
                        KeyPair(action.source.key, key)
                        if side == "group"
                        else KeyPair(key, action.source.key)
                    )
                    self.state.notes.append(pair)
                    self.written_keys[side].add(str(objects[index]["parentItem"]))
                    self._logged(side, "create_note", item=key, source=action.source.key)
                self.save()
                self._raise_failed(side, "items", objects, result)
            changes: list[UpdateNote | TrashNote] = [
                *(a for a in updates if a.side == side),
                *(a for a in trashes if a.side == side),
            ]
            for chunk_changes in _chunks(changes):
                objects = []
                for change in chunk_changes:
                    self.guard.item(side, change.key, f"update note {change.key}")
                    obj: dict[str, Any] = {
                        **self._full(side, change.key),
                        "key": change.key,
                        "version": self._version(side, change.key, change.version),
                    }
                    if isinstance(change, UpdateNote):
                        extra = sorted(set(change.data) - NOTE_FIELDS)
                        if extra:
                            raise WriteGuardError(
                                f"Write guard: update of note {change.key} carries the fields "
                                f"{extra}. Nothing more was written."
                            )
                        obj.update(change.data)
                    else:
                        obj["deleted"] = 1
                    objects.append(obj)
                result = self._post(side, "items", objects, create=False)
                self._remember(side, {i: c.key for i, c in enumerate(chunk_changes)}, result)
                for index, change in enumerate(chunk_changes):
                    if index in result.failed:
                        continue
                    verb = "update_note" if isinstance(change, UpdateNote) else "trash_note"
                    if isinstance(change, TrashNote) and change.pair in self.state.notes:
                        self.state.notes.remove(change.pair)
                    self._logged(side, verb, item=change.key)
                self.save()
                self._raise_failed(side, "items", objects, result)

    def _warn(self, message: str, item: str, level: str = "warning") -> None:
        self.warnings += 1
        self.warn(message)
        self.log.event(level, item=item, message=message)

    def _stripped(self, pending: PendingUpload, tmp: Path) -> tuple[Path | None, bool]:
        """Return a copy of the personal PDF without annotations, and whether a retry may help.

        No copy and no retry: no local file, or annotations remain (the PDF is never pushed).
        """
        label = f'PDF "{pending.filename}" of personal item {pending.personal_parent}'
        try:
            source = self.api.file_path(self.libs["personal"], pending.personal_attachment)
        except ApiError as exc:
            self._warn(f"{label} not uploaded ({exc}); zotpair will retry at the next run.", label)
            return None, True
        if source is None or not source.is_file():
            self._warn(f"{label} has no local file; not uploaded. Metadata is synced.", label)
            return None, False
        stripped = tmp / pending.filename
        try:
            pdf.strip_annotations(source, stripped)
        except (pikepdf.PdfError, OSError, ValueError) as exc:
            self._warn(f"{label} not uploaded: annotation removal failed ({exc}).", label, "error")
            return None, False
        return stripped, True

    def _drop(self, pending: PendingUpload) -> None:
        if pending in self.state.pending_uploads:
            self.state.pending_uploads.remove(pending)

    def _attachment(self, pending: PendingUpload) -> str | None:
        """Return the group attachment item of a push, created (or found again) if needed."""
        if pending.group_attachment:
            return pending.group_attachment
        parent = self.trees["group"].items.get(pending.group_parent)
        for att in parent.attachments if parent is not None else []:
            # An attachment without file and with this name: a create whose answer was lost.
            if att.data.get("filename") == pending.filename and not att.data.get("md5"):
                pending.group_attachment = att.key
                self.guard.created_item("group", att.key)
                self.save()
                return att.key
        attachment = {
            "itemType": "attachment",
            "parentItem": pending.group_parent,
            "linkMode": "imported_file",
            "title": pending.filename,
            "contentType": "application/pdf",
            "filename": pending.filename,
            "tags": [],
        }
        result: WriteResult | None = None
        try:
            result = self._post("group", "items", [attachment], create=True)
            info = result.failed.get(0, {})
            reason = f"code {info.get('code')}: {info.get('message')}"
        except ApiError as exc:
            reason = str(exc)
        if result is None or 0 not in result.successful:
            self._warn(
                f'PDF "{pending.filename}" not uploaded: the group refused its attachment item '
                f"({reason}); zotpair will retry at the next run.",
                pending.personal_parent,
            )
            return None
        key = str(result.successful[0]["key"])
        self.guard.created_item("group", key)
        pending.group_attachment = key
        self.save()
        return key

    def _push(self, pending: PendingUpload) -> None:
        """Push one PDF: copy without annotations, attachment item, file. Keep it on failure."""
        with tempfile.TemporaryDirectory(prefix="zotpair-") as tmp:
            stripped, retry = self._stripped(pending, Path(tmp))
            if stripped is None:
                if not retry:
                    self._drop(pending)
                self.save()
                return
            key = self._attachment(pending)
            if key is None:
                return
            try:
                self.api.upload_file(self.libs["group"], key, stripped, pending.filename)
            except ApiError as exc:
                self._warn(
                    f'PDF "{pending.filename}" not uploaded to group attachment {key} ({exc}); '
                    "zotpair will retry at the next run.",
                    pending.personal_parent,
                )
                return
        self._drop(pending)
        self.written_keys["group"].add(pending.group_parent)
        self._logged("group", "upload_pdf", item=key, parent=pending.group_parent)
        self.save()

    def _uploads(self, uploads: list[UploadPdf]) -> None:
        """Push a copy without annotations of each PDF of the new group items."""
        for action in uploads:
            parent = self.item_key(action.parent, "group")
            filename = Path(action.filename).name or f"{action.attachment}.pdf"
            self.guard.item("group", parent, f'upload PDF "{filename}"')
            pending = PendingUpload(action.attachment, "", filename, action.parent.key, parent)
            self.state.pending_uploads.append(pending)  # recorded before any write
            self.save()
            self._push(pending)

    def _retry_blocker(self, pending: PendingUpload) -> str | None:
        """Return why a pending push must not run any more, or None."""
        personal = self.trees["personal"].items.get(pending.personal_parent)
        group = self.trees["group"].items.get(pending.group_parent)
        matched = any(
            m.personal == pending.personal_parent and pending.group_parent in m.group
            for m in self.state.items
        )
        if personal is None or not personal.in_tree or group is None or not group.in_tree:
            return "the item is no longer in the tree on both sides"
        if not matched:
            return "the item and its group copy are no longer matched"
        if pending.group_attachment:
            live = {a.key for a in group.attachments if not a.data.get("deleted")}
            if pending.group_attachment not in live:
                return "its group attachment item was removed"
        return None

    def _retry_uploads(self) -> None:
        """Push again the PDFs that an earlier run could not push, if they still belong."""
        for pending in self.retry:
            if pending not in self.state.pending_uploads:
                continue
            reason = self._retry_blocker(pending)
            if reason is not None:
                self._drop(pending)
                self.save()
                message = f'PDF "{pending.filename}" is no longer pushed: {reason}.'
                self.warn(message)
                self.log.event("warning", item=pending.personal_parent, message=message)
                continue
            self.guard.item("group", pending.group_parent, f'upload PDF "{pending.filename}"')
            if pending.group_attachment:
                self.guard.created_item("group", pending.group_attachment)  # checked above
            self._push(pending)

    def _reviews(self, reviews: list[ReviewItem]) -> None:
        for side in SIDES:
            for chunk in _chunks([a for a in reviews if a.side == side]):
                review = self.review[side]
                if review is None:
                    raise ApiError(f"The {side} review folder does not exist. Run the sync again.")
                objects = []
                for action in chunk:
                    what = f'move item {action.key} "{action.title}" to the review folder'
                    self.guard.item(side, action.key, what)
                    new = list(dict.fromkeys([*action.keep_collections, review]))
                    self.guard.membership(side, self._old_collections(side, action.key), new, what)
                    objects.append(
                        {
                            **self._full(side, action.key),
                            "key": action.key,
                            "version": self._version(side, action.key, action.version),
                            "collections": new,
                        }
                    )
                result = self._post(side, "items", objects, create=False)
                self._remember(side, {i: a.key for i, a in enumerate(chunk)}, result)
                for index, action in enumerate(chunk):
                    if index in result.failed:
                        continue
                    self._logged(side, "review", item=action.key, reason=action.reason)
                self.save()
                self._raise_failed(side, "items", objects, result)

    def _delete_folders(self, deletes: list[DeleteFolder]) -> None:
        for action in sorted(deletes, key=lambda a: -a.depth):  # children before parents
            self.guard.folder(action.side, action.key, f'delete folder "{action.path}"')
            if action.key == self.trees[action.side].root or action.key == self.review[action.side]:
                raise ApiError(f'Refusing to delete the root or review folder "{action.path}".')
            self.guard.library(action.side, self.libs[action.side])
            version = self._version(action.side, action.key, action.version)
            if self.api.delete_collection(self.libs[action.side], action.key, version):
                self.written += 1
            self.written_keys[action.side].add(action.key)
            self.state.folders = [
                p for p in self.state.folders if getattr(p, action.side) != action.key
            ]
            self._logged(action.side, "delete_folder", folder=action.key, path=action.path)
            self.save()
