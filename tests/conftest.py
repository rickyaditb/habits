import pytest

pytest_plugins = ["nicegui.testing.plugin"]


@pytest.fixture(autouse=True)
def isolate_user_disk_storage(monkeypatch, tmp_path):
    monkeypatch.setattr("beaverhabits.storage.user_file.USER_DATA_FOLDER", tmp_path)
