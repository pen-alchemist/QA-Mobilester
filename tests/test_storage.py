import json

from qa_mobilester.schema import project_to_dict
from qa_mobilester.storage import EncryptedProjectStore


def test_encrypted_round_trip_and_export_without_screenshots(tmp_path, android_project):
    android_project.steps[0].screenshot = "c2Vuc2l0aXZlLXNjcmVlbnNob3Q="
    store = EncryptedProjectStore(tmp_path)
    store.save(android_project)
    raw = (tmp_path / "projects" / f"{android_project.id}.qam").read_bytes()
    assert android_project.name.encode() not in raw
    assert b"c2Vuc2l0aXZl" not in raw
    restored = store.load(android_project.id)
    assert project_to_dict(restored) == project_to_dict(android_project)
    exported = store.export_recording(restored, tmp_path / "backup.json")
    backup = json.loads(exported.read_text())
    assert all("screenshot" not in step for step in backup["steps"])


def test_corrupted_project_is_reported_without_blocking_others(tmp_path, android_project):
    store = EncryptedProjectStore(tmp_path)
    store.save(android_project)
    path = tmp_path / "projects" / f"{android_project.id}.qam"
    path.write_bytes(b"corrupted")
    projects, errors = store.load_all()
    assert projects == []
    assert errors


def test_secure_settings_are_encrypted(tmp_path):
    store = EncryptedProjectStore(tmp_path)
    store.save_secure_json("settings", {"bridge_token": "a-secure-token"})
    assert b"a-secure-token" not in (tmp_path / "settings.qam").read_bytes()
    assert store.load_secure_json("settings")["bridge_token"] == "a-secure-token"
