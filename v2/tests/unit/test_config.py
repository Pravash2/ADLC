import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from adlc.core.config import DEFAULT_PATH, load_config


def raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(DEFAULT_PATH.read_text())
    return data


def load(tmp_path: Path, data: dict[str, Any]) -> None:
    file = tmp_path / "adlc.yaml"
    file.write_text(yaml.safe_dump(data))
    load_config(file)


def errors(tmp_path: Path, data: dict[str, Any]) -> list[tuple[tuple[int | str, ...], str]]:
    with pytest.raises(ValidationError) as caught:
        load(tmp_path, data)
    return [(e["loc"], e["type"]) for e in caught.value.errors()]


def test_real_file_loads_with_exact_money() -> None:
    cfg = load_config()
    assert cfg.caps.run_usd == Decimal("2.05")
    assert isinstance(cfg.models["rca"].prices.cache_read, Decimal)
    assert cfg.models["triage"].prices.cache_write == Decimal("0.125")


def test_top_level_typo_fails(tmp_path: Path) -> None:
    assert (("aprovers",), "extra_forbidden") in errors(tmp_path, raw() | {"aprovers": []})


def test_nested_typo_fails(tmp_path: Path) -> None:
    data = raw()
    data["caps"]["rca_step"] = 1
    assert (("caps", "rca_step"), "extra_forbidden") in errors(tmp_path, data)


def test_missing_cap_fails(tmp_path: Path) -> None:
    data = raw()
    del data["caps"]["day_usd"]
    assert (("caps", "day_usd"), "missing") in errors(tmp_path, data)


def test_stage_caps_must_fit_the_run_cap(tmp_path: Path) -> None:
    data = raw()
    data["caps"]["run_usd"] = "1.99"
    with pytest.raises(ValidationError, match="run_usd"):
        load(tmp_path, data)


def test_python_tags_are_refused(tmp_path: Path) -> None:
    file = tmp_path / "adlc.yaml"
    file.write_text("approvers: !!python/object/apply:os.getcwd []\n")
    with pytest.raises(yaml.constructor.ConstructorError):
        load_config(file)


def test_commands_use_this_interpreter() -> None:
    commands = load_config().commands()
    assert set(commands) == {"tests", "lint"}
    assert commands["tests"][:3] == [sys.executable, "-m", "pytest"]
    assert commands["lint"][0] == sys.executable


def test_both_services_load() -> None:
    cfg = load_config()
    assert set(cfg.services) == {"mobile-app", "trinet-assistant"}
    assert cfg.services["mobile-app"].error_source.kind == "sentry"
    assert cfg.services["trinet-assistant"].error_source.kind == "elastic"


def test_unknown_error_source_fails(tmp_path: Path) -> None:
    data = raw()
    data["services"]["mobile-app"]["error_source"]["kind"] = "splunk"
    loc = ("services", "mobile-app", "error_source", "kind")
    assert (loc, "literal_error") in errors(tmp_path, data)


def test_empty_test_command_fails(tmp_path: Path) -> None:
    data = raw()
    data["services"]["mobile-app"]["test_command"] = []
    loc = ("services", "mobile-app", "test_command")
    assert (loc, "too_short") in errors(tmp_path, data)


def test_unknown_service_is_none() -> None:
    cfg = load_config()
    assert cfg.find_service("mobile-app") is cfg.services["mobile-app"]
    assert cfg.find_service("billing") is None


def test_service_mode_overrides_the_global_mode(tmp_path: Path) -> None:
    data = raw()
    data["services"]["mobile-app"]["mode"] = "rca_only"
    file = tmp_path / "adlc.yaml"
    file.write_text(yaml.safe_dump(data))
    cfg = load_config(file)
    assert cfg.mode_for("mobile-app") == "rca_only"
    assert cfg.mode_for("trinet-assistant") == "full"


def test_unknown_mode_fails(tmp_path: Path) -> None:
    assert (("mode",), "literal_error") in errors(tmp_path, raw() | {"mode": "dry_run"})
