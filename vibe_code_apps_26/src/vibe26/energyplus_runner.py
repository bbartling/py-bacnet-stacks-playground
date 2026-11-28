"""Run EnergyPlus locally (native exe or PATH). Pattern from vibe21 native_energyplus."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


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
    raise FileNotFoundError("Set ENERGYPLUS_EXE or install energyplus on PATH")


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