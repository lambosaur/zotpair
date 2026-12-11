# Design notes

Decisions that the code makes, with their reasons.
The user-facing rules are in `README.md`.

## Model

- A **tree** is the paired collection and its subfolders on one side;
  the review folder is not part of it.
- An item can be in several folders. zotpair syncs the set of tree folders of an item,
  and never touches its collections outside the tree.
- Matches are stored in `state.json`: items
  (one personal key, one or more group keys), folders, and shared child notes.
  Notes have no identifier, so a note match is the only link between a note and its copy.
- The snapshot holds, for each matched item and side: version, in-tree flag, trash flag, tree folders,
  compared fields, prefixed tags, and a hash of each shared note; for each tree folder: name,
  parent and version. zotpair writes it only at the end of a clean `--execute` run.
  An object that the run did not write keeps the state read for the plan,
  so a change made during the run crosses at the next run.
- PDFs and other attachments never cross.
  PDF push was removed from v1; its last version is on the branch `archive/pdf-push`.

## Changes and conflicts

- A change is a difference from the snapshot, not from the other side.
  Both sides changed to the same value is not a conflict.
  This also makes a run after a crash safe: writes that Zotero accepted look like equal changes.
- With `metadata_update: none`, no field is copied, not even into an empty field.
- A shared note that lost its tag, went to the trash or moved to another item on one side,
  while its copy changed on the other side, is a `delete_vs_change` conflict.
  The choice of the side that removed the note sends the copy to the trash.
  The choice of the side that changed it keeps the changed text:
  a note that lost its tag or went to the trash, standalone or child,
  takes that text and the `shared:` tags again (out of the trash), and no second note is created.
  A child note moved to another item gets a new copy of that text under its old item.
  The write guard allows the write of a standalone note without the tag only while it is matched,
  and of a child note without the tag only while it is paired.
- Prefixed tags merge as sets: additions and removals of both sides apply.
  They never conflict.
- A pair without snapshot (a new match) has no winner: fields fill empty fields both ways, tags merge,
  notes cross both ways, and both copies go to the folders of both sides.
  A run that stops before its end saves its new pairs without snapshot.
  If one copy of such a pair left the tree since, the other copy counts as unchanged,
  and the removal rules apply.
  A folder pair without snapshot whose names or parents differ is a `folder` conflict:
  no side can win alone.
- A folder deleted on one side is deleted on the other side only if it is empty
  after the planned item moves and folder moves.
  A subfolder that the plan moves out of it, or into a new folder outside it, does not keep it.
  An item keeps it while the item's planned folders hold the folder or one of its subfolders
  that is deleted too.
- A `folder` conflict on such a folder that is not empty:
  the choice of the side that deleted it deletes it on the other side too (a forced delete).
  Its items leave it and its deleted subfolders, and keep their other planned folders,
  or go to the root of the tree if none is left.
  Its subfolders that stay move up to the nearest parent folder that stays.
  The choice of the other side creates the folder again on the side that deleted it.
- After a merge (`dc:replaces`), zotpair replaces the key in the match.
  The merge itself is not copied to the other library.
  The changes of the other side in the same interval still cross.
  On the merging side, a kept item that zotpair never saw has no snapshot:
  its current state becomes its base, so that the merge changes nothing in the other library.
  The cost: the other changes made on that side in the same interval do not cross.
- Two matched personal items merged into one: one match holds both group copies, now group duplicates,
  and a warning asks to merge them in the group.
- A group item merged into the group copy of another match: the match keeps the merged-away key,
  so its personal item follows the removal rule
  (the personal review folder, or a conflict if it changed),
  and a warning names the two personal items to merge by hand.
  Dropping the match instead would push the personal item again and undo the merge.
- The text of a standalone note is a content field, whatever `metadata_update` says.
- A shared note that loses its tag, or goes to the trash, sends its copy to the trash.
  Standalone notes follow the same rule;
  a standalone note moved out of the tree sends its copy to the review folder,
  like an item. zotpair moves notes to the trash, and never deletes them.
- A shared child note moved to another item gets a new copy under the copy of its new item,
  in the same run, even if that copy is new; its old copy goes to the trash,
  or is a conflict if it changed.
  Both sides follow this rule.
  A note counts as moved here if it was not under this item at the last run
  and its copy is under another item.
  The applier writes the trash before the create,
  so the old pair is gone before the new pair is recorded; if the old copy is not trashed in the run
  (its item left the tree), the new pair replaces the old one.

## Matching

- Identifiers are compared in this order: DOI, URL, ISBN, arXiv ID, PMID.
  The first kind that both items have decides.
- A different DOI, ISBN, arXiv ID or PMID means two documents.
  A different URL does not stop the comparison: the same paper has many URLs.
- A URL that cannot be parsed (a bad port, a bad IPv6 host) is not used,
  and the plan warns with the key of the unmatched item.
- A book section (`bookSection`) is compared without its ISBN: it holds the ISBN of its book,
  which every chapter shares.
  DOI, URL or the title check decide, so two chapters with different titles,
  or a book and one of its chapters, stay two items.
- A personal item with the same identifier as an item
  that already has a match is a personal duplicate: zotpair warns and does not push it.
  Two new personal items with the same identifier in one run: only the first is pushed.
- A group item with the same identifier as a matched item joins that match as a group duplicate.
- Same title, year and first author is an identity conflict only
  after all identifier matches of the run:
  a group item that matches a personal item by identifier is in no identity conflict.

## Conflicts file and sessions

- Each conflict has a fingerprint: its type and the keys of the objects
  (for a field conflict, also the field name).
  A choice applies in a later run only if a conflict with the same fingerprint exists.
- When a choice leads to a new conflict, the new file holds the earlier choices, already set,
  and the new entries.
  No choice is lost, because nothing was applied.
- A missing conflicts file restarts the session: the next run warns, plans again,
  and writes a new file if conflicts remain.
  Only the choices are lost: a run with an open conflict wrote nothing.
- A dry run with conflicts prints them and exits with 2, without writing the conflicts file.

## Writes

- Updates of one item (fields, folders, tags, restore) go in one write.
- A folder gets at most one update in a run:
  a forced delete that moves a subfolder up changes the update already planned for it.
- Each item or note update sends the whole object as zotpair read it, with the changes applied,
  so the result is the same whether Zotero patches or replaces objects.
  A folder update sends only its name and parent, with its key and version: Zotero patches it
  (checked, `docs/zotero-local-api.md`).
  A later write of the same object in the run uses the version that the earlier write returned.
- Updates carry the version of each object; a changed object fails with 412, and the run stops.
- Before each batch of item or note creates, `state.json` records what is sent (the recovery journal).
  After a lost answer, the next run pairs the copies that Zotero created:
  an item with the same content, created after the send; a note with the same content,
  or else the most similar note created after the send (similarity at least 0.8).
  Child notes and standalone notes follow the same rule.
  The copy is paired even if its source left the tree,
  went to the trash or was deleted since the send; the removal rules then apply in the same run.
  A journal entry whose copy is not found gives a warning with the key and the title of its source.
  For an exact copy, the sent content becomes the base of the pair,
  so later edits follow the normal rules; a note found by similarity has no base,
  so different texts are a conflict.
  The copy of a create again (its earlier copy was deleted for good, or is private) takes the place of
  the gone copy in the match, as an answered create does.
- Folder creates are not journaled.
  After a lost answer, the next run matches the new folder by name and parent, like any new folder,
  and finds the review folder by its name.
- The applier saves `state.json` after each batch.
- Each run, dry runs included, deletes the oldest logs beyond `logs.keep`;
  it never deletes the log of the open session.
