"""Run EnergyPlus locally (native exe or PATH). Pattern from vibe21 native_energyplus."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def _energyplus_version_key(path: Path) -> tuple[int, ...]:
    """Sort install paths newest-first from folder names (EnergyPlusV26-1-0, EnergyPlus-26-1-0)."""
    name = path.parent.name if path.parent else path.name
    nums = [int(x) for x in re.findall(r"\d+", name)]
    return tuple(nums) if nums else (0,)


def discover_energyplus_installs() -> list[Path]:
    """Standard install locations when ENERGYPLUS_EXE and PATH are unset."""
    found: list[Path] = []
    if sys.platform == "win32":
        patterns = (
            r"C:\EnergyPlusV*\energyplus.exe",
            r"C:\EnergyPlus-*\energyplus.exe",
        )
        for pat in patterns:
            found.extend(Path(p) for p in glob.glob(pat) if Path(p).is_file())
    else:
        roots: list[Path] = []
        if sys.platform == "darwin":
            roots.append(Path("/Applications"))
        roots.append(Path("/usr/local"))
        for root in roots:
            if not root.is_dir():
                continue
            for d in root.glob("EnergyPlus*"):
                if not d.is_dir():
                    continue
                for name in ("energyplus", "energyplus.exe"):
                    cand = d / name
                    if cand.is_file():
                        found.append(cand)
    uniq = sorted({p.resolve() for p in found}, key=_energyplus_version_key, reverse=True)
    return uniq


def resolve_energyplus_exe(explicit: str | Path | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p.resolve()
        raise FileNotFoundError(f"EnergyPlus exe not found: {p}")
    env = (os.environ.get("ENERGYPLUS_EXE") or os.environ.get("ENERGYPLUS_ROOT", "")).strip()
    if env:
        p = Path(env)
        if p.is_dir():
            for name in ("energyplus", "energyplus.exe"):
                cand = p / name
                if cand.is_file():
                    return cand.resolve()
        if p.is_file():
            return p.resolve()
    which = shutil.which("energyplus")
    if which:
        return Path(which).resolve()
    discovered = discover_energyplus_installs()
    if discovered:
        return discovered[0]
    raise FileNotFoundError(
        "EnergyPlus not found. Set ENERGYPLUS_EXE, add energyplus to PATH, "
        "or install under C:\\EnergyPlusV* (Windows) or /usr/local/EnergyPlus-* (Linux/macOS)."
    )


def energyplus_available() -> bool:
    try:
        resolve_energyplus_exe()
        return True
    except FileNotFoundError:
        return False


def run_energyplus(
    idf: Path,
    epw: Path,
    output_dir: Path,
    *,
    readvars: bool = True,
    timeout: int | None = 7200,
    exe: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    ep_exe = resolve_energyplus_exe(exe)
    idf = Path(idf).resolve()
    epw = Path(epw).resolve()
    work = Path(output_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    cmd = [str(ep_exe), "-w", str(epw), "-d", str(work)]
    if readvars:
        cmd.append("-r")
    cmd.append(str(idf))
    return subprocess.run(
        cmd,
        cwd=str(work),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )