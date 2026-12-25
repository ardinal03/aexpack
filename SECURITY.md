# Security Policy

## Security Model

**AEXPack** is built as a **100% local-first** package maintenance deck for Ubuntu GNOME Wayland with zero telemetry, zero remote accounts, and zero arbitrary shell execution:

- **Zero-Prompt Unprivileged Reads**: Package inspection uses read-only `/run/snapd.socket`, `python3-apt`, `dpkg-query`, `/proc`, `~/snap`, `/var/snap`, and `/var/cache/apt/archives` without elevating privileges.
- **Strict Helper Integrity (`privileged_client.py`)**: When installed under `/usr/`, `AEXPACK_DEV_MODE` is ignored and only `/usr/libexec/aexpack-helper` (regular non-symlink file owned by `root:root`, mode `0755`) is executed via PolicyKit (`pkexec`).
- **Allowlisted, Fail-Closed Root Helper (`/usr/libexec/aexpack-helper`)**:
  - Accepts only schema-validated JSON over `stdin` capped at **1 MiB** and **500 actions per batch**.
  - Runs all subprocesses with `stdin=DEVNULL`, sanitized `PATH=/usr/sbin:/usr/bin:/sbin:/bin`, stripped untrusted environment variables (`LD_PRELOAD`, etc.), and `--` end-of-options separators.
  - Enforces a **dual-layer Critical Package Denylist** independently of the UI (`apt_remove_packages`, `apt_purge_rc`, `snap_remove_package`).
  - Performs **fail-closed state verification** before destructive operations:
    - `snap_remove_revision` verifies the target revision is `disabled` via `snap list --all`.
    - `apt_purge_rc` verifies every target package is strictly in `config-files` (`rc`) state via `dpkg-query`.
    - `remove_orphan_system_snap_dir` fails closed if `snap list --all` fails and rejects symlinks/path traversal.
    - `probe_snap_cache` & `snap_clean_cache` reject symlinked directories and unlink only regular files directly inside `/var/lib/snapd/cache`.
- **Safe User-Space Deletions**: Orphaned `~/snap/<pkg>` and `~/.var/app/<app-id>` folders are strictly validated as direct non-symlink children of their expected roots and default to **Move to Trash** (`Gio.File.trash`).

## Supported Versions

| Version | Supported |
|---|---|
| `1.0.x` | Yes |

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for security vulnerabilities.

Instead, report vulnerabilities privately via **GitHub Security Advisories** in the repository's **Security** tab, or contact the maintainer at `ardinal.arif.s@gmail.com`.

Please include:
- A clear description of the issue and potential impact.
- Reproduction steps or proof-of-concept.
- Output of `aexpack --version` and your Ubuntu version.

We aim to acknowledge reports within 72 hours and coordinate a fix before public disclosure.
