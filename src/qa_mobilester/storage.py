from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .model import Project
from .schema import project_from_dict, project_to_dict


class EncryptedProjectStore:
    def __init__(self, root: Path):
        self.root = root
        self.projects_path = root / "projects"
        self.projects_path.mkdir(parents=True, exist_ok=True)
        self.key_path = root / "storage.key"
        self.key = self._load_key()

    def _load_key(self) -> bytes:
        if self.key_path.exists():
            key = self.key_path.read_bytes()
            if len(key) != 32:
                raise ValueError("Invalid project encryption key")
            return key
        key = AESGCM.generate_key(bit_length=256)
        temporary = self.key_path.with_suffix(".tmp")
        temporary.write_bytes(key)
        os.chmod(temporary, stat.S_IRUSR | stat.S_IWUSR)
        os.replace(temporary, self.key_path)
        return key

    def save(self, project: Project) -> None:
        project.touch()
        plaintext = json.dumps(project_to_dict(project), ensure_ascii=False).encode("utf-8")
        nonce = os.urandom(12)
        payload = nonce + AESGCM(self.key).encrypt(nonce, plaintext, project.id.encode("ascii"))
        destination = self.projects_path / f"{project.id}.qam"
        temporary = destination.with_suffix(".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, destination)

    def load(self, identifier: str) -> Project:
        if not identifier.startswith("project_") or "/" in identifier or "\\" in identifier:
            raise ValueError("Invalid project identifier")
        payload = (self.projects_path / f"{identifier}.qam").read_bytes()
        nonce, ciphertext = payload[:12], payload[12:]
        plaintext = AESGCM(self.key).decrypt(nonce, ciphertext, identifier.encode("ascii"))
        return project_from_dict(json.loads(plaintext))

    def load_all(self) -> tuple[list[Project], list[str]]:
        projects: list[Project] = []
        errors: list[str] = []
        for path in sorted(self.projects_path.glob("*.qam")):
            try:
                projects.append(self.load(path.stem))
            except (OSError, ValueError, json.JSONDecodeError, InvalidTag) as error:
                errors.append(f"{path.name}: {error}")
        projects.sort(key=lambda project: project.updated_at, reverse=True)
        return projects, errors

    def delete(self, identifier: str) -> None:
        project = self.load(identifier)
        (self.projects_path / f"{project.id}.qam").unlink(missing_ok=True)

    def save_secure_json(self, name: str, data: dict[str, str]) -> None:
        if name not in {"settings"}:
            raise ValueError("Unknown settings store")
        plaintext = json.dumps(data).encode("utf-8")
        nonce = os.urandom(12)
        destination = self.root / f"{name}.qam"
        temporary = destination.with_suffix(".tmp")
        temporary.write_bytes(nonce + AESGCM(self.key).encrypt(nonce, plaintext, name.encode("ascii")))
        os.replace(temporary, destination)

    def load_secure_json(self, name: str) -> dict[str, str]:
        if name not in {"settings"}:
            raise ValueError("Unknown settings store")
        path = self.root / f"{name}.qam"
        if not path.exists():
            return {}
        payload = path.read_bytes()
        nonce, ciphertext = payload[:12], payload[12:]
        return json.loads(AESGCM(self.key).decrypt(nonce, ciphertext, name.encode("ascii")))

    def export_recording(self, project: Project, destination: Path, *, include_screenshots: bool = False) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(project_to_dict(project, include_screenshots=include_screenshots), indent=2, ensure_ascii=False), encoding="utf-8")
        return destination
