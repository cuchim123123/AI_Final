"""Run environment and source fingerprints for published experiment results."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import subprocess


def _cpu_model() -> str:
    if platform.system() == "Windows":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def write_manifest(destination: Path, settings: dict) -> None:
    """Fingerprint the Python inputs, even when the checkout contains local changes."""
    task_root = Path(__file__).resolve().parents[2]
    try:
        base_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=task_root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        base_commit = None
    package_versions = {}
    for package in ("numpy", "pandas", "matplotlib", "pygame"):
        try:
            package_versions[package] = version(package)
        except PackageNotFoundError:
            package_versions[package] = None
    paths = [
        task_root / "main.py",
        *(task_root / "tank_battle").rglob("*.py"),
        *(task_root / "external_agents").glob("*.py"),
    ]
    sources = {
        path.relative_to(task_root).as_posix(): sha256(path.read_text(encoding="utf-8").encode()).hexdigest()
        for path in sorted(paths)
    }
    data = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_commit": base_commit,
        "source_sha256": sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cpu": _cpu_model(),
        "logical_cores": os.cpu_count(),
        "python": platform.python_version(),
        "packages": package_versions,
        "settings": settings,
    }
    destination.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
