import json

import numpy as np
import pytest

from streamguard.config import AppConfig, load_config, save_config
from streamguard.core.errors import ConfigError
from streamguard.privacy.failsafe import safe_slate


def test_safe_slate_has_no_source_pixels():
    slate = safe_slate((320, 180))
    assert slate.shape == (180, 320, 3)
    assert slate.dtype == np.uint8
    # A neutral, near-uniform image (the label is the only variation).
    assert np.median(slate.reshape(-1, 3), axis=0).tolist() == list(slate[0, 0])


def test_config_roundtrip(tmp_path):
    p = tmp_path / "cfg.json"
    cfg = AppConfig()
    cfg.protection.placeholder_text = "<Player>"
    save_config(cfg, p)
    loaded = load_config(p)
    assert loaded.protection.placeholder_text == "<Player>"
    assert loaded.schema_version == AppConfig().schema_version


def test_config_missing_file_returns_defaults(tmp_path):
    assert load_config(tmp_path / "nope.json") == AppConfig()


def test_config_rejects_future_version(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"schema_version": 999}), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_config_ignores_unknown_keys_but_keeps_known(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"schema_version": 1, "ocr": {"min_confidence": 0.7, "bogus": 1}}), encoding="utf-8")
    assert load_config(p).ocr.min_confidence == 0.7
