"""Client of the Zotero local API (`http://localhost:23119/api/`), Zotero 10 or later.

zotpair sends every request to this address only. See docs/zotero-local-api.md for the facts
that this client relies on, and which of them were checked against Zotero 10.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from zotpair.errors import (
    ApiError,
    AuthorizationError,
    KeyRejected,
    PreconditionFailed,
    WriteOutcomeUnknown,
    ZoteroUnavailable,
)

BASE_URL = "http://localhost:23119/api/"
BATCH = 50  # objects per write request, and keys per read by key
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

log = logging.getLogger("zotpair.api")


@dataclass(frozen=True)
class Library:
    """One library on the local API: `users/0` or `groups/<id>`."""

    side: str  # personal | group
    prefix: str

    @classmethod
    def personal(cls) -> Library:
        """Return the personal library."""
        return cls("personal", "users/0")

    @classmethod
    def group(cls, group_id: int) -> Library:
        """Return a group library."""
        return cls("group", f"groups/{group_id}")


@dataclass
class WriteResult:
    """The result of one multi-object write."""

    successful: dict[int, dict[str, Any]] = field(default_factory=dict)
    unchanged: dict[int, str] = field(default_factory=dict)
    failed: dict[int, dict[str, Any]] = field(default_factory=dict)  # index -> {code, message}
    library_version: int | None = None


def write_token() -> str:
    """Return a new `Zotero-Write-Token`: 32 hexadecimal characters."""
    return uuid.uuid4().hex


class LocalApi:
    """Read and write through the local API of the running Zotero app."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        # trust_env=False: no proxy from the environment, so the key never leaves localhost.
        self.client = client or httpx.Client(base_url=BASE_URL, timeout=60.0, trust_env=False)
        self.server_id: str | None = None
        self.key: str | None = None
        self.versions: dict[str, str] = {}  # Zotero app and schema versions, for the logs

    # ---- requests and reads ----

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:  # noqa: ANN401
        headers = {"Zotero-API-Version": "3", **kwargs.pop("headers", {})}
        try:
            response = self.client.request(method, path, headers=headers, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ZoteroUnavailable(
                f"Zotero is not reachable at {BASE_URL} ({exc.__class__.__name__}). "
                "Start the Zotero app, and check Settings > Advanced > "
                '"Allow other applications on this computer to communicate with Zotero".'
            ) from exc
        except httpx.TransportError as exc:
            if method != "GET":
                raise WriteOutcomeUnknown(
                    f"zotpair lost the answer to a write ({exc.__class__.__name__}); "
                    "Zotero may have applied it. Run the sync again: zotpair finds the items "
                    "and notes it created, and retries unfinished PDF uploads."
                ) from exc
            raise ZoteroUnavailable(
                f"Zotero is not reachable at {BASE_URL} ({exc.__class__.__name__}). "
                "Start the Zotero app, and check Settings > Advanced > "
                '"Allow other applications on this computer to communicate with Zotero".'
            ) from exc
        log.debug("%s %s -> %s", method, path, response.status_code)
        return response

    def ping(self) -> str:
        """Check that Zotero 10 or later answers, and return its `Zotero-Server-ID`."""
        response = self._send("GET", "")
        server_id = response.headers.get("Zotero-Server-ID")
        version = response.headers.get("X-Zotero-Version", "unknown")
        if response.status_code == 403:
            raise ZoteroUnavailable(
                f"Zotero (version {version}) answered 403: its local API is turned off. "
                "Turn on Zotero > Settings > Advanced > "
                '"Allow other applications on this computer to communicate with Zotero".'
            )
        if response.status_code != 200:
            raise ZoteroUnavailable(
                f"Zotero (version {version}) answered HTTP {response.status_code} at {BASE_URL}."
            )
        if not server_id:
            raise ZoteroUnavailable(
                f"The Zotero app (version {version}) has no local API with write support. "
                "zotpair needs Zotero 10 or later."
            )
        self.server_id = str(server_id)
        self.versions = {
            "zotero": response.headers.get("X-Zotero-Version", "unknown"),
            "schema": response.headers.get("Zotero-Schema-Version", "unknown"),
        }
        return self.server_id

    def get_json(self, path: str, params: dict[str, str] | None = None) -> Any:  # noqa: ANN401
        """GET a JSON resource, and follow `Link: rel="next"` if the response has one."""
        results: list[Any] = []
        url: str | None = path
        query: dict[str, str] | None = params
        while url is not None:
            response = self._send("GET", url, params=query)
            if response.status_code == 404:
                raise ApiError(
                    f"Not found in Zotero: {path} (HTTP 404). An object may have been deleted "
                    "during the run: run the sync again."
                )
            if response.status_code != 200:
                raise ApiError(
                    f"GET {path} returned HTTP {response.status_code}: {response.text[:200]}"
                )
            data = response.json()
            if not isinstance(data, list):
                return data
            results.extend(data)
            url = response.links.get("next", {}).get("url")
            query = None
            if url is not None and urlparse(url).hostname not in LOCAL_HOSTS:
                raise ApiError(f"GET {path}: the next page is not on localhost ({url}).")
        return results

    def groups(self) -> list[dict[str, Any]]:
        """Return the groups of the user."""
        result: list[dict[str, Any]] = self.get_json("users/0/groups")
        return result

    def item_types(self) -> set[str]:
        """Return the item types that this Zotero knows."""
        return {str(t["itemType"]) for t in self.get_json("itemTypes")}

    def collections(self, lib: Library) -> list[dict[str, Any]]:
        """Return all collections of a library."""
        result: list[dict[str, Any]] = self.get_json(f"{lib.prefix}/collections")
        return result

    def collection_items(self, lib: Library, key: str) -> list[dict[str, Any]]:
        """Return the items of one collection, with child items and trashed items."""
        result: list[dict[str, Any]] = self.get_json(
            f"{lib.prefix}/collections/{key}/items", {"includeTrashed": "1"}
        )
        return result

    def library_items(self, lib: Library) -> list[dict[str, Any]]:
        """Return all items of a library, with child items and trashed items."""
        result: list[dict[str, Any]] = self.get_json(f"{lib.prefix}/items", {"includeTrashed": "1"})
        return result

    def items_by_key(self, lib: Library, keys: list[str]) -> list[dict[str, Any]]:
        """Return the items with these keys, trashed ones included. Missing keys are left out.

        `items?itemKey=...` ignores `includeTrashed` (Zotero 10.0.9) and also returns children,
        so the keys it does not return are read one by one: `items/<key>` returns trashed items.
        """
        found: list[dict[str, Any]] = []
        for start in range(0, len(keys), BATCH):
            chunk = keys[start : start + BATCH]
            found.extend(
                self.get_json(
                    f"{lib.prefix}/items", {"itemKey": ",".join(chunk), "includeTrashed": "1"}
                )
            )
        seen = {obj["key"] for obj in found}
        for key in keys:
            if key in seen:
                continue
            response = self._send("GET", f"{lib.prefix}/items/{key}")
            if response.status_code == 404:
                continue  # deleted for good
            if response.status_code != 200:
                raise ApiError(f"GET {lib.prefix}/items/{key} returned HTTP {response.status_code}.")
            found.append(response.json())
        return found

    def children(self, lib: Library, key: str) -> list[dict[str, Any]]:
        """Return the child items (notes, attachments) of an item, trashed ones included."""
        result: list[dict[str, Any]] = self.get_json(
            f"{lib.prefix}/items/{key}/children", {"includeTrashed": "1"}
        )
        return result

    def file_path(self, lib: Library, key: str) -> Path | None:
        """Return the local path of the file of an attachment, or None if it has no file.

        Raises:
            ApiError: Zotero answered with an error other than 404.
        """
        response = self._send("GET", f"{lib.prefix}/items/{key}/file/view/url")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ApiError(f"File address of attachment {key} returned HTTP {response.status_code}.")
        parsed = urlparse(response.text.strip())
        if parsed.scheme != "file":
            return None
        return Path(unquote(parsed.path))

    # ---- authorization ----

    def authorize(self, app_name: str) -> dict[str, Any]:
        """Ask Zotero for a write key. Zotero shows the Allow / Always Allow / Deny dialog."""
        if self.server_id is None:
            self.ping()
        assert self.server_id is not None  # noqa: S101 - set by ping
        response = self._send(
            "POST",
            "local/authorize",
            json={"appName": app_name},
            headers={"Zotero-Server-ID": self.server_id},
            timeout=None,  # the user answers the dialog
        )
        if response.status_code == 403:
            raise AuthorizationError("Zotero authorization denied. Nothing was written.")
        if response.status_code == 429:
            wait = response.headers.get("Retry-After", "60")
            raise AuthorizationError(f"Too many authorization requests. Wait {wait} seconds.")
        if response.status_code != 200:
            raise ApiError(
                f"Authorization returned HTTP {response.status_code}: {response.text[:200]}"
            )
        result: dict[str, Any] = response.json()
        return result

    # ---- writes ----

    def _write_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        if self.key is None or self.server_id is None:
            raise ApiError("A write needs the local key and the Zotero-Server-ID.")
        return {"Zotero-API-Key": self.key, "Zotero-Server-ID": self.server_id, **(extra or {})}

    def _check_write(self, response: httpx.Response, what: str) -> None:
        if response.status_code == 401:
            raise KeyRejected("Zotero rejected the stored local key.")
        if response.status_code == 412:
            raise PreconditionFailed(
                f"{what}: the object changed in Zotero after zotpair read it. "
                "Nothing more was written. Run the sync again."
            )
        if response.status_code >= 300:
            raise ApiError(f"{what} returned HTTP {response.status_code}: {response.text[:300]}")

    def post_objects(
        self, lib: Library, kind: str, objects: list[dict[str, Any]], token: str | None = None
    ) -> WriteResult:
        """Create or update up to 50 items or collections. Updates carry `key` and `version`.

        Zotero writes the valid objects of a batch and reports the others in `failed`:
        the caller records the successful ones before it stops on a failure.
        """
        if not objects:
            return WriteResult()
        if len(objects) > BATCH:
            raise ValueError("too many objects in one write")
        headers = self._write_headers()
        if token is not None:
            headers["Zotero-Write-Token"] = token
        response = self._send("POST", f"{lib.prefix}/{kind}", json=objects, headers=headers)
        self._check_write(response, f"Write of {len(objects)} {kind} in {lib.prefix}")
        body = response.json()
        version_header = response.headers.get("Last-Modified-Version")
        result = WriteResult(library_version=int(version_header) if version_header else None)
        for index, value in (body.get("successful") or {}).items():
            result.successful[int(index)] = value
        for index, key in (body.get("success") or {}).items():
            result.successful.setdefault(int(index), {"key": key})
        for index, key in (body.get("unchanged") or {}).items():
            result.unchanged[int(index)] = key
        for index, info in (body.get("failed") or {}).items():
            result.failed[int(index)] = info
        answered = set(result.successful) | set(result.unchanged) | set(result.failed)
        missing = [i for i in range(len(objects)) if i not in answered]
        if missing:
            raise ApiError(
                f"Zotero's answer to a write of {len(objects)} {kind} in {lib.prefix} "
                f"gives no result for objects {missing}. Run the sync again."
            )
        return result

    def delete_collection(self, lib: Library, key: str, version: int) -> bool:
        """Delete one collection, if its version is unchanged. Its items stay in the library.

        Zotero deletes the subcollections too. Return False if the collection was already gone.
        """
        headers = self._write_headers({"If-Unmodified-Since-Version": str(version)})
        response = self._send("DELETE", f"{lib.prefix}/collections/{key}", headers=headers)
        if response.status_code == 404:
            return False
        self._check_write(response, f"Delete of collection {key} in {lib.prefix}")
        return True

    def upload_file(self, lib: Library, item_key: str, path: Path, filename: str) -> None:
        """Upload the file of a new attachment item (three-phase upload flow)."""
        content = path.read_bytes()
        stat = path.stat()
        form = {
            "md5": hashlib.md5(content).hexdigest(),  # noqa: S324 - the API asks for MD5
            "filename": filename,
            "filesize": str(len(content)),
            "mtime": str(int(stat.st_mtime * 1000)),
        }
        endpoint = f"{lib.prefix}/items/{item_key}/file"
        headers = self._write_headers({"If-None-Match": "*"})
        response = self._send("POST", endpoint, data=form, headers=headers)
        self._check_write(response, f"Upload authorization of {item_key}")
        auth = response.json()
        if auth.get("exists"):
            return
        url = str(auth["url"])
        if url.startswith("/") and not url.startswith("//"):
            url = str(self.client.base_url.join(url))  # a path on the Zotero server
        if urlparse(url).hostname not in LOCAL_HOSTS:
            raise ApiError(f"Upload of {item_key}: the upload address is not on localhost ({url}).")
        payload = auth.get("prefix", "").encode() + content + auth.get("suffix", "").encode()
        upload = self._send(
            "POST",
            url,
            content=payload,
            headers={
                "Content-Type": auth.get("contentType", "application/octet-stream"),
                "Zotero-Server-ID": self.server_id or "",
            },
        )
        if upload.status_code >= 300:
            raise ApiError(f"Upload of {item_key} returned HTTP {upload.status_code}.")
        response = self._send(
            "POST", endpoint, data={"upload": str(auth["uploadKey"])}, headers=headers
        )
        self._check_write(response, f"Upload registration of {item_key}")
