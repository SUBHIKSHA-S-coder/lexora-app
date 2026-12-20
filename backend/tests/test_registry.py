"""
Model version files and the serving pointer (no database needed):
  - the pointer is replaced atomically and always readable
  - tags are validated, so no path can reach outside DATA_DIR/models (model files are pickles)
  - a missing or broken pointer means the shipped baseline
"""
import json

import pytest

from app.ml import registry


@pytest.fixture
def store(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path / "models"


def _fake_version(store, tag):
    d = store / tag
    d.mkdir(parents=True)
    for f in registry.MODEL_FILES:
        (d / f).write_bytes(b"x")
    return d


def test_no_pointer_means_baseline(store):
    assert registry.read_pointer() == registry.BASELINE
    assert registry.active_dir() == registry.version_dir(registry.BASELINE)


def test_pointer_write_is_atomic_and_readable(store):
    _fake_version(store, "v1-20261122-101500")
    registry.write_pointer("v1-20261122-101500")
    assert registry.read_pointer() == "v1-20261122-101500"
    assert json.loads((store / "active.json").read_text())["tag"] == "v1-20261122-101500"
    assert not list(store.glob(".active-*"))                 # no temp files left behind
    registry.write_pointer(registry.BASELINE)
    assert registry.read_pointer() == registry.BASELINE


@pytest.mark.parametrize("tag", ["../../etc", "v1-20261122-101500/../../x", "C:\\\\models\\\\evil", "v1", "", "uploads"])
def test_suspicious_tags_are_refused(store, tag):
    with pytest.raises(ValueError):
        registry.version_dir(tag)
    with pytest.raises(ValueError):
        registry.write_pointer(tag)


def test_pointer_to_a_version_without_files_is_refused(store):
    (store / "v2-20261122-101500").mkdir(parents=True)
    with pytest.raises(ValueError, match="no model files"):
        registry.write_pointer("v2-20261122-101500")


def test_corrupt_or_hostile_pointer_falls_back_to_baseline(store):
    store.mkdir(parents=True, exist_ok=True)
    (store / "active.json").write_text("{not json")
    assert registry.read_pointer() == registry.BASELINE
    (store / "active.json").write_text(json.dumps({"tag": "../../../tmp/evil"}))
    assert registry.read_pointer() == registry.BASELINE


def test_class_cap_limits_skewed_examples():
    from collections import Counter
    from app.ml.retrain import CLASS_CAP, EXAMPLE_WEIGHT, example_weights
    base = Counter({"invoice": 320, "email": 320})
    w, mix = example_weights(base, Counter({"invoice": 4, "email": 500}))
    assert w["invoice"] == EXAMPLE_WEIGHT and not mix["invoice"]["capped"]
    assert mix["email"]["capped"] and abs(500 * w["email"] - CLASS_CAP * 320) < 1e-6   # 25% of the base, not more


def test_hold_back_is_stable_and_about_one_in_five():
    from app.ml.retrain import held_back
    picks = [held_back(i) for i in range(1, 2001)]
    assert 0.15 < sum(picks) / len(picks) < 0.25
    assert picks == [held_back(i) for i in range(1, 2001)]   # the same example is always on the same side
