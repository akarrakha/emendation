#!/usr/bin/env python3
"""emendation extension system.

Scans extensions/ for valid extension manifests, validates each against
core AGENTS.md safety boundaries, and orchestrates build/install/uninstall
across core and extensions.

Core boundary (enforced by emendation/AGENTS.md):
  * Only /setting/zvm/, an exclusive line in /etc/ld.so.preload, /tmp/zvm_mod.log
  * Strictly forbidden: touching /setting/zvc/, adding kernel modules, ISP kernel patches,
    writing /usr or Backup properties.

Extensions are separate projects with their own AGENTS.md. The core never
writes extension files itself — it delegates to each extension's own installer
through a shared zv-e10-toolkit session.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS_DIR = ROOT / "extensions"
MANIFEST_NAME = "extension.json"

# Camera paths that core AGENTS.md strictly forbids touching.
CORE_FORBIDDEN_DIRS = {"/setting/zvc/"}

# Safety tags that indicate an extension operates outside core boundaries.
CORE_FORBIDDEN_TAGS = {
    "writes-zvc": "writes to /setting/zvc/ (core AGENTS.md forbids touching /setting/zvc/)",
    "uses-kmod": "loads a kernel module (core AGENTS.md forbids new kernel modules)",
    "isp-module": "patches ISP kernel code (core AGENTS.md forbids ISP kernel patches)",
    "writes-usr": "writes to /usr (core AGENTS.md forbids /usr writes)",
    "writes-backup": "writes to Backup properties (core AGENTS.md forbids Backup writes)",
}

REQUIRED_MANIFEST_FIELDS = ("name", "version", "camera_dirs", "preload_lines")


class ExtensionError(Exception):
    """Raised when an extension is invalid or an operation fails."""


def scan_extensions() -> list[dict[str, Any]]:
    """Scan extensions/ for valid extension manifests.

    Returns a list of manifest dicts augmented with internal fields:
      _path        relative path from ROOT
      _abs_path    absolute path to the extension directory
      _submodule_ok whether the submodule appears initialized
      _safety_warnings list of human-readable boundary violations
    """
    extensions: list[dict[str, Any]] = []
    if not EXTENSIONS_DIR.is_dir():
        return extensions

    for entry in sorted(EXTENSIONS_DIR.iterdir()):
        if not entry.is_dir():
            continue
        manifest_path = entry / MANIFEST_NAME
        if not manifest_path.is_file():
            continue

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"Warning: skipping {entry.name}: invalid manifest JSON: {exc}", file=sys.stderr)
            continue

        if not isinstance(manifest, dict):
            print(f"Warning: skipping {entry.name}: manifest is not an object", file=sys.stderr)
            continue

        missing = [f for f in REQUIRED_MANIFEST_FIELDS if f not in manifest]
        if missing:
            print(
                f"Warning: skipping {entry.name}: missing manifest fields: {missing}",
                file=sys.stderr,
            )
            continue

        manifest["_path"] = str(entry.relative_to(ROOT))
        manifest["_abs_path"] = str(entry)
        manifest["_submodule_ok"] = (entry / ".git").exists() or (entry / ".git").is_file()

        warnings: list[str] = []

        for tag in manifest.get("safety_tags", []):
            if tag in CORE_FORBIDDEN_TAGS:
                warnings.append(CORE_FORBIDDEN_TAGS[tag])

        for d in manifest.get("camera_dirs", []):
            if d in CORE_FORBIDDEN_DIRS:
                warnings.append(f"writes to {d} which core AGENTS.md forbids touching")

        manifest["_safety_warnings"] = warnings
        extensions.append(manifest)

    return extensions


def report_safety(extensions: list[dict[str, Any]]) -> bool:
    """Print safety warnings for extensions outside core boundaries.

    Returns True if all extensions are within core boundaries, False otherwise.
    """
    all_safe = True
    for ext in extensions:
        if ext["_safety_warnings"]:
            all_safe = False
            print(f"SAFETY: extension '{ext['name']}' operates outside core AGENTS.md boundaries:")
            for w in ext["_safety_warnings"]:
                print(f"  - {w}")
    return all_safe


def run_cmd(cmd: list[str], cwd: Path) -> None:
    """Run a command, streaming output, raising on failure."""
    try:
        subprocess.run(cmd, cwd=cwd, check=True)
    except subprocess.CalledProcessError as exc:
        raise ExtensionError(f"command failed ({exc.returncode}): {' '.join(cmd)}") from exc
    except FileNotFoundError as exc:
        raise ExtensionError(f"command not found: {cmd[0]}") from exc


def find_extension(extensions: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Find an extension by name, raising if not found."""
    for ext in extensions:
        if ext["name"] == name:
            return ext
    raise ExtensionError(f"extension '{name}' not found")


def clear_stale_lock(toolkit_client: Path, session_dir: Path, python: str = sys.executable) -> None:
    """Remove a stale .maintenance-lock left by a previous aborted install.

    The extension's maintenance_lock uses plain `mkdir` (not `mkdir -p`),
    so a crashed install leaves /setting/zvc/.maintenance-lock behind and
    the next install fails with "File exists".
    """
    import json as _json
    import subprocess as _subprocess

    request = _json.dumps({
        "action": "shell",
        "command": "busybox rmdir /setting/zvc/.maintenance-lock",
        "timeout": 30,
    })
    try:
        proc = _subprocess.run(
            [python, "-B", str(toolkit_client), "--session-dir", str(session_dir),
             "--request-json", request, "--timeout", "45"],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
    except (OSError, _subprocess.TimeoutExpired):
        return  # Best effort; install will surface its own error if the lock is real.
    try:
        reply = _json.loads(proc.stdout)
        if reply.get("error") or proc.returncode:
            return  # Best effort
    except ValueError:
        return


def build_extension(ext: dict[str, Any]) -> None:
    """Build an extension's payloads using its own build_cmd."""
    abs_path = Path(ext["_abs_path"])
    build_cmd = ext.get("build_cmd")
    if not build_cmd:
        raise ExtensionError(f"extension '{ext['name']}' has no build_cmd")
    print(f"[build] {ext['name']} -> {' '.join(build_cmd)}")
    run_cmd(build_cmd, cwd=abs_path)


def install_extension(ext: dict[str, Any], toolkit_client: Path, session_dir: Path) -> None:
    """Install an extension via its own installer, sharing the toolkit session."""
    abs_path = Path(ext["_abs_path"])
    install_cmd = ext.get("install_cmd")
    if not install_cmd:
        raise ExtensionError(f"extension '{ext['name']}' has no install_cmd")

    args = list(install_cmd)
    args += ext.get("install_args", [])
    # Always share the same toolkit session as core.
    args += ["--session-dir", str(session_dir), "--toolkit-client", str(toolkit_client)]

    print(f"[install] {ext['name']} -> {' '.join(args)}")
    run_cmd(args, cwd=abs_path)


def uninstall_extension(ext: dict[str, Any], toolkit_client: Path, session_dir: Path) -> None:
    """Uninstall an extension via its own uninstaller, if it has one."""
    abs_path = Path(ext["_abs_path"])
    uninstall_cmd = ext.get("uninstall_cmd")
    if not uninstall_cmd:
        print(f"[uninstall] {ext['name']}: no uninstall_cmd, skipping")
        return

    args = list(uninstall_cmd)
    args += ext.get("uninstall_args", [])
    args += ["--session-dir", str(session_dir), "--toolkit-client", str(toolkit_client)]

    print(f"[uninstall] {ext['name']} -> {' '.join(args)}")
    run_cmd(args, cwd=abs_path)


def cmd_scan(args: argparse.Namespace) -> None:
    extensions = scan_extensions()
    print(f"Found {len(extensions)} valid extension(s) in {EXTENSIONS_DIR}:")
    if not extensions:
        return
    for ext in extensions:
        status = "initialized" if ext["_submodule_ok"] else "submodule not initialized"
        tags = ", ".join(ext.get("safety_tags", [])) or "none"
        warnings = f" | {len(ext['_safety_warnings'])} safety warning(s)" if ext["_safety_warnings"] else ""
        print(
            f"  {ext['name']} v{ext['version']} ({ext['_path']}) [{status}]"
            f"\n    tags: {tags}{warnings}"
        )
        for w in ext["_safety_warnings"]:
            print(f"    ! {w}")


def cmd_build(args: argparse.Namespace) -> None:
    extensions = scan_extensions()
    targets = [args.extension] if args.extension else None

    if targets:
        ext = find_extension(extensions, targets[0])
        build_extension(ext)
    else:
        for ext in extensions:
            build_extension(ext)


def cmd_install(args: argparse.Namespace) -> None:
    extensions = scan_extensions()

    if not args.no_safety_check:
        safe = report_safety(extensions)
        if not safe and not args.force:
            print("\nRefusing to install extensions outside core AGENTS.md boundaries. Use --force to proceed.", file=sys.stderr)
            sys.exit(1)
        if not safe:
            print("\nProceeding with --force despite core boundary warnings.", file=sys.stderr)

    targets = [args.extension] if args.extension else None

    # Clear any stale lock left by a previous aborted install.
    clear_stale_lock(args.toolkit_client, args.session_dir, python=sys.executable)

    for ext in extensions:
        if targets and ext["name"] not in targets:
            continue
        if args.core_only and not targets:
            continue
        install_extension(ext, args.toolkit_client, args.session_dir)


def cmd_uninstall(args: argparse.Namespace) -> None:
    extensions = scan_extensions()
    targets = [args.extension] if args.extension else None

    # Uninstall in reverse order: extensions first, core last.
    for ext in reversed(extensions):
        if targets and ext["name"] not in targets:
            continue
        uninstall_extension(ext, args.toolkit_client, args.session_dir)


def main() -> None:
    p = argparse.ArgumentParser(description="emendation extension system")
    sub = p.add_subparsers(dest="command", required=True)

    # scan
    scan_p = sub.add_parser("scan", help="Scan extensions/ for valid manifests and report safety status")
    scan_p.set_defaults(func=cmd_scan)

    # build
    build_p = sub.add_parser("build", help="Build extension payloads")
    build_p.add_argument("--extension", help="Build only this extension by name")
    build_p.set_defaults(func=cmd_build)

    # install
    install_p = sub.add_parser("install", help="Install extensions via their own installers")
    install_p.add_argument("--toolkit-client", required=True, type=Path)
    install_p.add_argument("--session-dir", required=True, type=Path)
    install_p.add_argument("--extension", help="Install only this extension by name")
    install_p.add_argument("--core-only", action="store_true", help="Skip extensions, core only")
    install_p.add_argument("--no-safety-check", action="store_true", help="Skip boundary warnings")
    install_p.add_argument("--force", action="store_true", help="Install despite core boundary warnings")
    install_p.set_defaults(func=cmd_install)

    # uninstall
    uninstall_p = sub.add_parser("uninstall", help="Uninstall extensions")
    uninstall_p.add_argument("--toolkit-client", required=True, type=Path)
    uninstall_p.add_argument("--session-dir", required=True, type=Path)
    uninstall_p.add_argument("--extension", help="Uninstall only this extension by name")
    uninstall_p.set_defaults(func=cmd_uninstall)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
