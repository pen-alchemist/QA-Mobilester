import json
import os

import pytest

from qa_mobilester.bridge.security import configuration_directory, pairing_token
from qa_mobilester.schema import project_to_dict
from qa_mobilester.storage import EncryptedProjectStore

pytestmark = pytest.mark.unit


def test_encrypted_round_trip_and_export_without_screenshots(tmp_path, android_project):
    android_project.steps[0].screenshot = "c2Vuc2l0aXZlLXNjcmVlbnNob3Q="
    store = EncryptedProjectStore(tmp_path)
    store.save(android_project)
    raw = (tmp_path / "projects" / f"{android_project.id}.qam").read_bytes()
    assert android_project.name.encode() not in raw
    assert b"c2Vuc2l0aXZl" not in raw

    # Re-opening reuses the persisted 32-byte key
    reopened = EncryptedProjectStore(tmp_path)
    restored = reopened.load(android_project.id)
    assert project_to_dict(restored) == project_to_dict(android_project)
    exported = reopened.export_recording(restored, tmp_path / "backup.json")
    backup = json.loads(exported.read_text())
    assert all("screenshot" not in step for step in backup["steps"])

    with_shots = reopened.export_recording(restored, tmp_path / "backup_shots.json", include_screenshots=True)
    assert json.loads(with_shots.read_text())["steps"][0]["screenshot"] == "c2Vuc2l0aXZlLXNjcmVlbnNob3Q="


def test_corrupted_project_is_reported_without_blocking_others(tmp_path, android_project):
    store = EncryptedProjectStore(tmp_path)
    store.save(android_project)
    path = tmp_path / "projects" / f"{android_project.id}.qam"
    path.write_bytes(b"corrupted")
    projects, errors = store.load_all()
    assert projects == []
    assert errors


def test_storage_key_validation_delete_and_settings_edge_cases(tmp_path, android_project):
    store = EncryptedProjectStore(tmp_path)
    assert store.load_secure_json("settings") == {}

    store.save(android_project)
    store.delete(android_project.id)
    assert not (tmp_path / "projects" / f"{android_project.id}.qam").exists()

    for bad_id in ("invalid", "project_a/b", "project_a\\b"):
        with pytest.raises(ValueError, match="Invalid project identifier"):
            store.load(bad_id)

    with pytest.raises(ValueError, match="Unknown settings store"):
        store.save_secure_json("other", {"k": "v"})
    with pytest.raises(ValueError, match="Unknown settings store"):
        store.load_secure_json("other")

    (tmp_path / "storage.key").write_bytes(b"short-key")
    with pytest.raises(ValueError, match="Invalid project encryption key"):
        EncryptedProjectStore(tmp_path)


def test_secure_settings_are_encrypted(tmp_path):
    store = EncryptedProjectStore(tmp_path)
    store.save_secure_json("settings", {"bridge_token": "a-secure-token"})
    assert b"a-secure-token" not in (tmp_path / "settings.qam").read_bytes()
    assert store.load_secure_json("settings")["bridge_token"] == "a-secure-token"


def test_bridge_security_configuration_directory_and_pairing_token(monkeypatch, tmp_path):
    import qa_mobilester.bridge.security as security_mod

    native_path = type(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(security_mod, "Path", native_path)
        m.setattr(native_path, "home", classmethod(lambda cls: tmp_path / "home"))
        m.setattr(os, "name", "nt")
        m.setenv("LOCALAPPDATA", str(tmp_path / "localapp"))
        assert configuration_directory() == tmp_path / "localapp" / "qa-mobilester"

        m.setattr(os, "name", "posix")
        m.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        assert configuration_directory() == tmp_path / "xdg" / "qa-mobilester"

    monkeypatch.setattr(security_mod, "configuration_directory", lambda: tmp_path / "cfg")

    monkeypatch.setenv("QA_MOBILESTER_TOKEN", "short")
    with pytest.raises(ValueError, match="32 characters"):
        pairing_token()

    configured = "x" * 32
    monkeypatch.setenv("QA_MOBILESTER_TOKEN", configured)
    assert pairing_token() == (configured, False)

    monkeypatch.delenv("QA_MOBILESTER_TOKEN")
    token, created = pairing_token()
    assert created is True
    assert len(token) >= 32
    token_again, created_again = pairing_token()
    assert (token_again, created_again) == (token, False)

    token_file = tmp_path / "cfg" / "bridge-token"
    token_file.write_text("too-short\n", encoding="utf-8")

    def fail_chmod(*_args, **_kwargs):
        raise OSError("chmod unsupported")

    monkeypatch.setattr(os, "chmod", fail_chmod)
    regenerated, created_regen = pairing_token()
    assert created_regen is True
    assert regenerated != "too-short"
    assert len(regenerated) >= 32
