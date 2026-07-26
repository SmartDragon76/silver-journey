"""iCloud Drive client built on top of the (unofficial) pyicloud library.

Apple exposes no official public API for iCloud Drive, so this uses pyicloud,
which talks to the same private endpoints the iCloud web app uses. Handles the
interactive two-factor-authentication challenge on first login.
"""

from __future__ import annotations

import os
from typing import Optional

from pyicloud import PyiCloudService


class ICloudDriveClient:
    def __init__(
        self,
        apple_id: str,
        password: Optional[str] = None,
        cookie_dir: Optional[str] = None,
    ):
        password = password or os.environ.get("ICLOUD_PASSWORD")
        if not password:
            import getpass

            password = getpass.getpass(f"iCloud password for {apple_id}: ")
        self._api = PyiCloudService(
            apple_id, password, cookie_directory=cookie_dir
        )
        self._handle_2fa()
        # Cache of already-created remote folders (by POSIX path) -> drive node.
        self._folder_cache: dict[str, object] = {"": self._api.drive}

    def _handle_2fa(self) -> None:
        api = self._api
        if api.requires_2fa:
            print("Two-factor authentication required.")
            code = input("Enter the 6-digit code sent to your Apple devices: ").strip()
            if not api.validate_2fa_code(code):
                raise RuntimeError("Failed to verify the two-factor code.")
            if not api.is_trusted_session:
                api.trust_session()
        elif api.requires_2sa:
            # Legacy two-step-authentication flow.
            devices = api.trusted_devices
            device = devices[0]
            if not api.send_verification_code(device):
                raise RuntimeError("Failed to send verification code.")
            code = input("Enter the verification code: ").strip()
            if not api.validate_verification_code(device, code):
                raise RuntimeError("Failed to verify the code.")

    def ensure_folder(self, rel_path: str) -> object:
        """Create ``rel_path`` (POSIX, relative to iCloud Drive root) if needed.

        Returns the pyicloud drive node for that folder. Intermediate folders
        are created as required.
        """
        rel_path = rel_path.strip("/")
        if rel_path in self._folder_cache:
            return self._folder_cache[rel_path]

        parts = rel_path.split("/")
        node = self._api.drive
        built = ""
        for part in parts:
            built = f"{built}/{part}" if built else part
            if built in self._folder_cache:
                node = self._folder_cache[built]
                continue
            existing = self._child(node, part)
            if existing is None:
                node.mkdir(part)
                existing = self._child(node, part, refresh=True)
                if existing is None:
                    raise RuntimeError(f"Failed to create iCloud folder {built!r}.")
            node = existing
            self._folder_cache[built] = node
        return node

    def upload(self, local_path: str, remote_rel_path: str) -> None:
        """Upload ``local_path`` to ``remote_rel_path`` (POSIX) in iCloud Drive."""
        remote_rel_path = remote_rel_path.strip("/")
        parent_path, _, filename = remote_rel_path.rpartition("/")
        folder = self.ensure_folder(parent_path) if parent_path else self._api.drive
        with open(local_path, "rb") as fh:
            folder.upload(fh)

    def exists(self, remote_rel_path: str) -> bool:
        """Return True if a file already exists at ``remote_rel_path``."""
        remote_rel_path = remote_rel_path.strip("/")
        parent_path, _, filename = remote_rel_path.rpartition("/")
        try:
            folder = (
                self._folder_cache.get(parent_path)
                if parent_path in self._folder_cache
                else None
            )
            if folder is None:
                node = self._api.drive
                for part in filter(None, parent_path.split("/")):
                    node = self._child(node, part)
                    if node is None:
                        return False
                folder = node
            return self._child(folder, filename) is not None
        except (KeyError, IndexError):
            return False

    @staticmethod
    def _child(node, name: str, refresh: bool = False):
        """Return the child of ``node`` named ``name``, or None."""
        try:
            if refresh:
                # pyicloud caches directory listings; force a re-fetch.
                node.get(name)
            return node[name]
        except (KeyError, IndexError):
            return None
