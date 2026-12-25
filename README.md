<div align="center">

<p align="center">
  <img src="data/icons/io.github.ardinal03.AEXPack.svg" alt="AEXPack — Local-First Package & Maintenance Deck" width="108" height="108" />
</p>

# AEXPack

**Local-first package & maintenance deck for Ubuntu GNOME Wayland — expose invisible Snap, APT, and Flatpak storage bloat and clean it safely.**

[![Release](https://img.shields.io/badge/Release-v1.0.0-4F8CFF)](CHANGELOG.md)
[![Ecosystem](https://img.shields.io/badge/AEX-Ecosystem-38BDF8)](https://github.com/ardinal03)
[![GTK4](https://img.shields.io/badge/UI-GTK4%20%2B%20Libadwaita-10B981)](https://gnome.pages.gitlab.gnome.org/libadwaita/)
[![Ubuntu](https://img.shields.io/badge/Desktop-Ubuntu%2024.04%2B%20GNOME%20Wayland-E95420?logo=ubuntu&logoColor=white)](https://ubuntu.com/)
[![Python](https://img.shields.io/badge/Runtime-Python%203.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CI](https://github.com/ardinal03/aexpack/actions/workflows/ci.yml/badge.svg)](https://github.com/ardinal03/aexpack/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B.svg)](LICENSE)

</div>

---

Part of the **AEX Ecosystem** alongside [AEXDeck](https://github.com/ardinal03/aexdeck) and **AEXTube**, **AEXPack** delivers a clean, **native Ubuntu / Libadwaita App Center-inspired** interface (automatically following your Ubuntu Light/Dark theme and system accent color) with Ubuntu typography and local-first security discipline—purpose-built as a native GNOME Wayland maintenance deck for **Snap**, **APT**, and optional **Flatpak**.

## ⚡ Why AEXPack?

Ubuntu App Center and GNOME Software focus on browsing and installing apps, while hiding gigabytes of obsolete Snap revisions, snapshots, orphaned `~/snap` / `/var/snap` directories, unused runtimes, APT residual configs, and old kernels.

| Capability | AEXPack | Ubuntu App Center / GNOME Software | Manual CLI (`snap` / `apt`) |
|---|---|---|---|
| **Primary Purpose** | Installed package & storage maintenance deck | Remote app store discovery & install | Ad-hoc terminal maintenance |
| **Snap Bloat Visibility** | Disabled revisions, `/var/lib/snapd/cache`, snapshots, `~/snap` & `/var/snap` orphans, unused base/content snaps, `/dev/loop` mounts | Hidden | Requires multiple scripts |
| **APT Debris & Safety** | `autoremove`, residual `rc` configs, `.deb` cache, old kernels + **live `apt-get -s` reverse-dependency guard** | Partial | Manual dry-run parsing |
| **Startup & Privilege** | **Zero-prompt startup** (unprivileged reads via `/run/snapd.socket` + `python3-apt`), single-batch `pkexec` helper | Daemon-backed | Repeated `sudo` prompts |
| **Safety & Privacy** | 100% local, Trash-first for orphaned user data, dual-layer critical package denylist, never touches active app `.cache` | Limited cleanup | Easy to break system |

---

## ✨ Key Features (`v1.0.0`)

- **🔍 Zero-Prompt Startup & Deep Storage Audit**
  - Reads Snap metadata directly via `/run/snapd.socket`, APT via `python3-apt` + `dpkg-query`, and optional Flatpak via `flatpak` CLI without prompting for root on launch.
  - Root-only `/var/lib/snapd/cache` (`0700`) is scanned cleanly on demand with one click.

- **📦 Full Per-Package Storage Breakdown**
  - GPU-rendered pure GTK4 `Gtk.Snapshot` segmented bars (zero Cairo dependency) breaking down **Active Package**, **Obsolete Revisions**, **User Data (`~/snap`, `~/.var/app`)**, and **System Data (`/var/snap`)**.
  - Browse installed packages in an App Center-style **Card Grid** or **Compact List** with a global HeaderBar search bar, dedicated underline category tabs (**All / Apps / Snap / APT / Flatpak / Obsolete / Unused**), and unified single-headerbar **Package Detail** drill-down.

- **🛡️ Safe-by-Default Maintenance Engine**
  - Runs read-only `apt-get -s` reverse-dependency simulation before every APT removal and automatically blocks any operation that would pull in critical system packages.
  - Fail-closed root helper (`/usr/libexec/aexpack-helper`) verifies disabled Snap revision state, `rc`-only `dpkg` state, uninstalled Snap directories, sanitized `PATH`, 1 MiB payload cap, and `--` end-of-options separators.
  - Orphaned `~/snap` and `~/.var/app` directories include a quick **Inspect Folder** button and default to **Move to Trash** (`Gio.File.trash`).

- **📊 System Health, History, Monitoring & Export**
  - **Overview Deck**: Strictly `4×1` / `2×2` interactive KPI cards, side-by-side `/` & `/home` disk partition cards, segmented storage bar, Top 6 largest package cards, Snap loop-mount & refresh schedule health, held/broken APT alerts, and Ubuntu-style `system refresh.retain` stepper control.
  - **Live Streaming Updates**: Real-time `apt-get` / `snap` / `flatpak` output streaming with animated progress, elapsed timer, and open-Snap `Running` warnings.
  - **History & Optional Monitoring**: All-time reclaimed-space stats (`~/.local/share/aexpack/history.json`), Markdown/JSON audit report export, and opt-in `systemd --user` threshold notifications.
  - **Native Ubuntu UI & i18n**: Clean **Follow System** default (with **Dark** & **Light** options), native Ubuntu controls and banners, App Center-style sidebar with bottom **Rescan** (inline scan status) & **Menu**, GNOME keyboard shortcuts (`Ctrl+R/F/E/,/1..5/?`), and 100%-covered English & Indonesian (`id`) localization.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    UI["GTK4 / Libadwaita UI (Native Ubuntu App Center Style + Gtk.Snapshot)"]
    WIN["AEXPackWindow (NavigationSplitView + Global SearchBar + ThreadPool)"]
    SVC["Services: Audit · SafetyEngine (apt-get -s) · History · Settings · Monitor · Export"]
    READ["Unprivileged Read Adapters: /run/snapd.socket · python3-apt · optional Flatpak"]
    USER["User-Space Actions: Gio.File.trash (~/snap & ~/.var/app) · user Flatpak"]
    PRIV["PrivilegedClient (pkexec + integrity check + streaming JSON)"]
    HELP["/usr/libexec/aexpack-helper (Sanitized Env + Allowlist + Fail-Closed Guards)"]

    UI --> WIN --> SVC --> READ
    WIN --> USER
    WIN --> PRIV --> HELP
```

---

## 🚀 Installation & Usage

### Install Native `.deb` Package (Ubuntu 24.04+ / 26.04+)

```bash
# Build native Ubuntu .deb package (dist/aexpack_1.0.0_all.deb)
./scripts/build-deb.sh

# Install cleanly via /tmp (avoids _apt home-directory permission notice)
cp dist/aexpack_1.0.0_all.deb /tmp/ && sudo apt install /tmp/aexpack_1.0.0_all.deb

# Launch from terminal or GNOME Application Launcher
aexpack
```

### Development & CLI Modes

```bash
# Run directly from source without installing
./scripts/run-dev.sh

# Launch in Bahasa Indonesia
AEXPACK_LANG=id ./scripts/run-dev.sh

# Headless read-only JSON storage audit
./scripts/run-dev.sh --audit-json

# Check reclaimable storage against threshold (used by optional systemd --user timer)
./scripts/run-dev.sh --check-threshold --threshold-mb 500

# Run full unit, security, i18n, and GTK4 Wayland fatal-warnings test suite
PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

---

## 📚 Documentation

| Document | Description |
|---|---|
| [CONTEXT.md](docs/CONTEXT.md) | Product positioning, detection matrix, UX architecture, and safety principles |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module layout, privilege boundary, helper allowlist, concurrency, and packaging |
| [NEXT_RELEASE.md](docs/NEXT_RELEASE.md) | Scoped roadmap (`v1.1.0` & `v1.2.0`), non-negotiable guardrails, and release gates |
| [CHANGELOG.md](CHANGELOG.md) | Release notes (`v1.0.0`) |
| [SECURITY.md](SECURITY.md) | Threat model, fail-closed guards, and vulnerability reporting |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Local dev setup, testing rules, and contribution guidelines |

---

## 📄 License

Licensed under the [MIT License](LICENSE) — part of the **AEX Ecosystem** by [ardinal03](https://github.com/ardinal03).
