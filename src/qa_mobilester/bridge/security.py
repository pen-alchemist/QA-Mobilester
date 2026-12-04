from __future__ import annotations

import os
import secrets
from pathlib import Path


def configuration_directory() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "qa-mobilester"


def pairing_token(*, show: bool = False) -> tuple[str, bool]:
    configured = os.environ.get("QA_MOBILESTER_TOKEN")
    if configured:
        if len(configured) < 32:
            raise ValueError("QA_MOBILESTER_TOKEN must contain at least 32 characters")
        return configured, False
    path = configuration_directory() / "bridge-token"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 32:
            return token, False
    token = secrets.token_urlsafe(48)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token, True
