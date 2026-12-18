import json

from web_vault.container.config import (
    ContainerConfig,
    delete_config,
    delete_key,
    get_key,
    get_or_create_key,
    load_config,
    save_config,
)
from web_vault.store import SiteStore


def _cfg(**kw):
    base = dict(distro="Ubuntu", container="dev", container_user="dev", wsl_user="me")
    return ContainerConfig(**{**base, **kw})


def test_config_roundtrip(tmp_path):
    path = tmp_path / "container.json"
    cfg = _cfg(port=9000)
    save_config(cfg, path)
    assert load_config(path) == cfg
    assert "key" not in path.read_text(encoding="utf-8").lower()


def test_load_missing_returns_none(tmp_path):
    assert load_config(tmp_path / "container.json") is None


def test_load_corrupt_returns_none(tmp_path):
    path = tmp_path / "container.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_config(path) is None


def test_load_invalid_port_returns_none(tmp_path):
    path = tmp_path / "container.json"
    for bad in (80, 70000, "8765", True):
        path.write_text(json.dumps({**_cfg().__dict__, "port": bad}), encoding="utf-8")
        assert load_config(path) is None


def test_delete_config(tmp_path):
    path = tmp_path / "container.json"
    save_config(_cfg(), path)
    delete_config(path)
    delete_config(path)
    assert not path.exists()


def test_key_created_once(fake_keyring):
    first = get_or_create_key(fake_keyring)
    assert get_or_create_key(fake_keyring) == first
    assert get_key(fake_keyring) == first
    assert len(first) >= 40


def test_key_not_in_site_index(fake_keyring):
    get_or_create_key(fake_keyring)
    assert SiteStore(fake_keyring).names() == []


def test_delete_key_missing_is_ok(fake_keyring):
    delete_key(fake_keyring)
    get_or_create_key(fake_keyring)
    delete_key(fake_keyring)
    assert get_key(fake_keyring) is None
