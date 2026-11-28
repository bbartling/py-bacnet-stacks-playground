from pathlib import Path

from vibe26.energyplus_runner import _energyplus_version_key, resolve_energyplus_exe


def test_energyplus_version_key_newest_first():
    a = Path("/usr/local/EnergyPlus-25-1-0/energyplus")
    b = Path("/usr/local/EnergyPlus-26-1-0/energyplus")
    assert _energyplus_version_key(b) > _energyplus_version_key(a)


def test_resolve_energyplus_uses_discovery(monkeypatch, tmp_path):
    exe = tmp_path / "energyplus.exe"
    exe.write_bytes(b"")
    monkeypatch.delenv("ENERGYPLUS_EXE", raising=False)
    monkeypatch.delenv("ENERGYPLUS_ROOT", raising=False)
    monkeypatch.setattr(
        "vibe26.energyplus_runner.discover_energyplus_installs",
        lambda: [exe],
    )
    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert resolve_energyplus_exe() == exe.resolve()


def test_discover_install_list_sort(tmp_path):
    e26 = tmp_path / "EnergyPlus-26-1-0" / "energyplus"
    e25 = tmp_path / "EnergyPlus-25-1-0" / "energyplus"
    e26.parent.mkdir(parents=True)
    e25.parent.mkdir(parents=True)
    e26.touch()
    e25.touch()
    ordered = sorted([e25, e26], key=_energyplus_version_key, reverse=True)
    assert ordered[0].parent.name == "EnergyPlus-26-1-0"