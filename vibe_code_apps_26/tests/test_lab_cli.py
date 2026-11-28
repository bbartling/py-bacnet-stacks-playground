import json
from unittest.mock import patch

from vibe26.cli import _cmd_lab_run


def test_lab_run_ok_false_when_simulation_fails(tmp_path):
    args = type("A", (), {"out": str(tmp_path / "lab"), "rdf": "", "epw": "", "no_eplus": False})()
    bundle = {"simulation": {"ran": True, "returncode": 1}}
    with patch("vibe26.cli.run_lab", return_value=bundle):
        with patch("builtins.print") as printed:
            rc = _cmd_lab_run(args)
    assert rc == 1
    payload = json.loads(printed.call_args[0][0])
    assert payload["ok"] is False


def test_lab_run_ok_true_when_simulation_succeeds(tmp_path):
    args = type("A", (), {"out": str(tmp_path / "lab"), "rdf": "", "epw": "", "no_eplus": False})()
    bundle = {"simulation": {"ran": True, "returncode": 0}}
    with patch("vibe26.cli.run_lab", return_value=bundle):
        with patch("builtins.print") as printed:
            rc = _cmd_lab_run(args)
    assert rc == 0
    payload = json.loads(printed.call_args[0][0])
    assert payload["ok"] is True