"""Google Drive client: OAuth auth, recursive listing, and downloading.

Google-native files (Docs, Sheets, Slides, Drawings) have no binary blob, so
they are *exported* to a comparable Office/PDF format. Everything else is
downloaded byte-for-byte.
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from typing import Iterator, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

# Read-only scope: this tool never modifies your Google Drive.
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

FOLDER_MIME = "application/vnd.google-apps.folder"

# How to export each Google-native type, and the extension to append.
GOOGLE_EXPORT_FORMATS = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".pptx",
    ),
    "application/vnd.google-apps.drawing": ("application/pdf", ".pdf"),
    "application/vnd.google-apps.script": (
        "application/vnd.google-apps.script+json",
        ".json",
    ),
}


@dataclass
class DriveItem:
    """A file or folder in Google Drive, with its full relative path."""

    id: str
    name: str
    mime_type: str
    # POSIX-style path relative to the migration root, e.g. "Photos/2021/beach.jpg".
    rel_path: str
    is_folder: bool
    size: Optional[int] = None
    md5: Optional[str] = None
    modified_time: Optional[str] = None

    @property
    def is_google_native(self) -> bool:
        return self.mime_type.startswith("application/vnd.google-apps.") and not self.is_folder


class GoogleDriveClient:
    def __init__(self, credentials_path: str, token_path: str):
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._service = build("drive", "v3", credentials=self._load_credentials())

    def _load_credentials(self) -> Credentials:
        creds: Optional[Credentials] = None
        if os.path.exists(self._token_path):
            creds = Credentials.from_authorized_user_file(self._token_path, SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not os.path.exists(self._credentials_path):
                    raise FileNotFoundError(
                        f"Google OAuth client secrets not found at {self._credentials_path!r}. "
                        "Download it from the Google Cloud Console (see README)."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    self._credentials_path, SCOPES
                )
                creds = flow.run_local_server(port=0)
            with open(self._token_path, "w", encoding="utf-8") as fh:
                fh.write(creds.to_json())
        return creds

    def resolve_folder_id(self, folder_name: Optional[str]) -> str:
        """Return the ID of a top-level folder by name, or 'root' if unset."""
        if not folder_name:
            return "root"
        safe = folder_name.replace("'", "\\'")
        query = (
            f"name = '{safe}' and mimeType = '{FOLDER_MIME}' and trashed = false"
        )
        resp = (
            self._service.files()
            .list(q=query, fields="files(id, name)", pageSize=10)
            .execute()
        )
        files = resp.get("files", [])
        if not files:
            raise ValueError(f"No folder named {folder_name!r} found in your Drive.")
        return files[0]["id"]

    def walk(self, root_id: str = "root", root_path: str = "") -> Iterator[DriveItem]:
        """Yield every file and folder under ``root_id``, breadth-first.

        Folders are yielded before their contents so callers can create the
        directory structure on the destination first.
        """
        # Queue of (folder_id, relative_path_of_that_folder).
        queue: list[tuple[str, str]] = [(root_id, root_path)]
        while queue:
            folder_id, folder_path = queue.pop(0)
            for item in self._list_children(folder_id, folder_path):
                yield item
                if item.is_folder:
                    queue.append((item.id, item.rel_path))

    def _list_children(self, folder_id: str, folder_path: str) -> Iterator[DriveItem]:
        page_token: Optional[str] = None
        fields = (
            "nextPageToken, "
            "files(id, name, mimeType, size, md5Checksum, modifiedTime)"
        )
        while True:
            resp = (
                self._service.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    fields=fields,
                    pageSize=1000,
                    pageToken=page_token,
                    orderBy="folder,name",
                )
                .execute()
            )
            for f in resp.get("files", []):
                is_folder = f["mimeType"] == FOLDER_MIME
                name = _sanitize_name(f["name"])
                rel_path = f"{folder_path}/{name}" if folder_path else name
                # Google-native exports gain a file extension.
                if not is_folder and f["mimeType"] in GOOGLE_EXPORT_FORMATS:
                    _, ext = GOOGLE_EXPORT_FORMATS[f["mimeType"]]
                    if not rel_path.lower().endswith(ext):
                        rel_path += ext
                yield DriveItem(
                    id=f["id"],
                    name=name,
                    mime_type=f["mimeType"],
                    rel_path=rel_path,
                    is_folder=is_folder,
                    size=int(f["size"]) if f.get("size") else None,
                    md5=f.get("md5Checksum"),
                    modified_time=f.get("modifiedTime"),
                )
            page_token = resp.get("nextPageToken")
            if not page_token:
                return

    def download(self, item: DriveItem, dest_path: str) -> None:
        """Download (or export) ``item`` to ``dest_path`` on the local disk."""
        os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
        if item.is_google_native:
            export_mime = GOOGLE_EXPORT_FORMATS.get(item.mime_type)
            if export_mime is None:
                raise ValueError(
                    f"Cannot export Google file {item.name!r} of type {item.mime_type}."
                )
            request = self._service.files().export_media(
                fileId=item.id, mimeType=export_mime[0]
            )
        else:
            request = self._service.files().get_media(fileId=item.id)

        with io.FileIO(dest_path, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request, chunksize=8 * 1024 * 1024)
            done = False
            while not done:
                _, done = downloader.next_chunk()


def _sanitize_name(name: str) -> str:
    """Make a Drive name safe as a single path segment on macOS/Windows."""
    # Drive allows '/' in names; a path segment cannot contain it.
    cleaned = name.replace("/", "_").replace("\x00", "")
    return cleaned.strip() or "untitled"
