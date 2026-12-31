<div align="center">

<p align="center">
  <img src="site/assets/readme-banner.png" alt="AEXPack - Package and Maintenance Deck for Ubuntu GNOME" width="100%" />
</p>

**Find the gigabytes Snap, APT, and Flatpak quietly leave behind on Ubuntu GNOME, and clean them up without playing Russian roulette with `sudo`.**

[![Website](https://img.shields.io/badge/Showcase-v1.0.0-38BDF8?style=flat)](https://ardinal03.github.io/aexpack/)
[![Release](https://img.shields.io/badge/Release-v1.0.0-4F8CFF?style=flat)](https://github.com/ardinal03/aexpack/releases/latest)
[![Platform](https://img.shields.io/badge/Desktop-Ubuntu%2024.04%2B%20GNOME%20Wayland-E95420?style=flat)](https://ubuntu.com/)
[![Stack](https://img.shields.io/badge/Stack-Python%203.11%2B%20%C2%B7%20GTK4%20%C2%B7%20Libadwaita-10B981?style=flat)](https://gnome.pages.gitlab.gnome.org/libadwaita/)
[![CI](https://github.com/ardinal03/aexpack/actions/workflows/ci.yml/badge.svg)](https://github.com/ardinal03/aexpack/actions/workflows/ci.yml)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-F59E0B?style=flat)](LICENSE)

</div>

---

Ubuntu App Center is great for installing apps, not for telling you why `/` suddenly lost 8 GB to disabled Snap revisions, `/var/lib/snapd/cache`, orphaned `~/snap` folders, APT residual configs, and old kernels. **AEXPack** is a native **GTK4 + Libadwaita** maintenance deck for Ubuntu GNOME Wayland that launches without asking for root, shows where every megabyte went across **Snap**, **APT**, and optional **Flatpak**, and guards removals with live `apt-get -s` simulations and Trash-first deletes.

> Interactive showcase & Ubuntu Storage Bloat Estimator: [https://ardinal03.github.io/aexpack/](https://ardinal03.github.io/aexpack/)

---

## Why AEXPack?

| Capability | AEXPack | Ubuntu App Center / GNOME Software | Manual CLI (`snap` / `apt`) |
|---|---|---|---|
| **Primary Focus** | Installed package & storage maintenance | App store discovery & install | Ad-hoc terminal cleanup |
| **Snap Bloat Visibility** | Disabled revisions, `/var/lib/snapd/cache`, snapshots, `~/snap` & `/var/snap` orphans, unused base/content snaps, `/dev/loop` mounts | Hidden | Needs multiple shell commands |
| **APT Debris & Safety** | `autoremove`, residual `rc` configs, `.deb` cache, old kernels + live `apt-get -s` reverse-dependency guard | Partial | Manual dry-run parsing |
| **Startup & Privilege** | Zero-prompt startup (`/run/snapd.socket` + `python3-apt`), single-batch `pkexec` helper | Daemon-backed | Repeated `sudo` prompts |
| **Safety & Privacy** | 100% local, Trash-first for orphaned user data, dual-layer critical package denylist, never touches active app `.cache` | Limited cleanup | Easy to break a desktop |

---

## Key Features (`v1.0.0`)

- **Zero-Prompt Startup & Deep Storage Audit**
  - Reads Snap metadata via `/run/snapd.socket`, APT via `python3-apt` + `dpkg-query`, and optional Flatpak via `flatpak` CLI without prompting for root at launch.
  - Root-only `/var/lib/snapd/cache` (`0700`) is scanned on demand with one click.

- **Per-Package Storage Breakdown & Native App Center UI**
  - GPU-rendered GTK4 `Gtk.Snapshot` segmented bars (zero Cairo dependency) splitting Active Package, Obsolete Revisions, User Data (`~/snap`, `~/.var/app`), and System Data (`/var/snap`).
  - Native Ubuntu Yaru / Libadwaita styling (**Follow System** default plus **Dark** and **Light** modes), global HeaderBar Search (`Ctrl+F`), underline category tabs (`All / Apps / Snap / APT / Flatpak / Obsolete / Unused`), **Card Grid / Compact List** toggle, and single-HeaderBar Package Detail view.
  - Full English and Indonesian (`id`) translations plus GNOME shortcuts (`Ctrl+R/F/E/,/1..5/?`).

- **Safe-by-Default Maintenance Engine**
  - Runs read-only `apt-get -s` reverse-dependency simulation before every APT removal and blocks operations that would pull in critical system packages.
  - Fail-closed root helper (`/usr/libexec/aexpack-helper`) verifies disabled Snap revision state, `rc`-only `dpkg` state, uninstalled Snap folders, sanitized `PATH`, `1 MiB` payload cap, and `--` end-of-options guards.
  - Orphaned `~/snap` and `~/.var/app` directories include an **Inspect Folder** button and default to **Move to Trash** (`Gio.File.trash`).

- **System Health, History, Monitoring & Export**
  - **Overview Deck:** `4x1` / `2x2` KPI cards, `/` & `/home` disk partition cards, segmented storage bar, Top 6 Largest Packages grid, Snap loop-mount & refresh health, held/broken APT alerts, and native `Adw.SpinRow` `system refresh.retain` stepper.
  - **Live Streaming Output:** Streams `apt-get`, `snap`, and `flatpak` logs live with progress, elapsed timer, and open-Snap `Running` warnings.
  - **History & Headless CLI:** All-time reclaimed-space log (`~/.local/share/aexpack/history.json`), Markdown/JSON audit export, `--audit-json`, and opt-in `systemd --user` threshold notifications (`--check-threshold --notify`).

---

## Architecture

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

## Installation & Usage

### Option A: Debian Package (`.deb`, Recommended)
Pre-built Ubuntu 24.04 LTS+ / 26.04+ (`all`) packages are published on [GitHub Releases](https://github.com/ardinal03/aexpack/releases/latest) with `SHA256SUMS.txt`:

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing
sudo apt install ./aexpack_1.0.0_all.deb
aexpack
```

### Option B: Build & Run from Source

```bash
# Build native Ubuntu .deb package -> dist/aexpack_1.0.0_all.deb
./scripts/build-deb.sh

# Install cleanly via /tmp (avoids _apt home-directory permission notice)
cp dist/aexpack_1.0.0_all.deb /tmp/ && sudo apt install /tmp/aexpack_1.0.0_all.deb

# Run directly from source without installing
./scripts/run-dev.sh

# Launch in Bahasa Indonesia
AEXPACK_LANG=id ./scripts/run-dev.sh
```

### Headless CLI Modes

```bash
# Unprivileged read-only JSON storage audit
aexpack --audit-json

# Check reclaimable storage against a threshold (for systemd --user timers)
aexpack --check-threshold --threshold-mb 500 --notify
```

### Local Verification

```bash
# Compile Python sources and gettext translations
/usr/bin/python3 -m compileall -q src tests scripts/compile-po.py
/usr/bin/python3 scripts/compile-po.py

# Run full unit, security, i18n, and GTK4 fatal-warnings test suite
PYTHONPATH=src /usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

---

## Documentation

| Document | Description |
|---|---|
| [AGENTS.md](AGENTS.md) | Agent context router, privilege boundaries & verification commands |
| [docs/CONTEXT.md](docs/CONTEXT.md) | Product scope, detection matrix, UX architecture & safety rules |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module layout, helper allowlist, concurrency & packaging |
| [docs/NEXT_RELEASE.md](docs/NEXT_RELEASE.md) | Scoped roadmap (`v1.1.0` & `v1.2.0`), guardrails & release gates |
| [CHANGELOG.md](CHANGELOG.md) | Release notes (`v1.0.0`) |
| [SECURITY.md](SECURITY.md) | Threat model, fail-closed guards & vulnerability reporting |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Local dev setup, testing rules & contribution guide |

---

## Part of the AEX Ecosystem

Small, local-first tools built for daily Android and Ubuntu GNOME workflows under [ardinal03.github.io](https://ardinal03.github.io/) — headlined by **Gekka**. No accounts, no cloud relays, no subscription nags.

| Project | What it does | Stack | Showcase |
|---|---|---|---|
| **[Gekka](https://github.com/ardinal03/gekka)** *(featured)* | **100% offline film & digicam camera studio with 17 bundled 3D LUTs and 4K 60fps Live-LUT video for Galaxy flagships** | Kotlin · Camera2 · OpenGL ES | [ardinal03.github.io/gekka](https://ardinal03.github.io/gekka/) |
| **[AEXDeck](https://github.com/ardinal03/aexdeck)** | Turn an Android phone/tablet into a LAN control deck for Ubuntu GNOME | Go · Kotlin · GTK3 | [ardinal03.github.io/aexdeck](https://ardinal03.github.io/aexdeck/) |
| **[AEXFan](https://github.com/ardinal03/aexfan)** | Linear ACPI EC fan curves, thermal guard, and native GTK4 dashboard for HP OMEN on Linux | Python · GTK4 · systemd | [ardinal03.github.io/aexfan](https://ardinal03.github.io/aexfan/) |
| **AEXPack** *(this repo)* | Find and safely clean Snap, APT, and Flatpak storage bloat on Ubuntu GNOME | Python · GTK4 · Polkit | [ardinal03.github.io/aexpack](https://ardinal03.github.io/aexpack/) |
| **[AEXTube](https://github.com/ardinal03/aextube)** | 6 MB client-only IPTV player for Android TV and 1 GB RAM STBs with LAN QR playlist upload | Kotlin · Compose TV · Media3 | [ardinal03.github.io/aextube](https://ardinal03.github.io/aextube/) |
| **[AEX TV OS](https://github.com/ardinal03/aextv)** | Fast, ad-free custom Android TV OS for legacy 1 GB RAM STBs (ZTE B860H v1.1) | Kotlin · C · AOSP 6 | [ardinal03.github.io/aextv](https://ardinal03.github.io/aextv/) |

---

## License

Released under the [GNU General Public License v3.0](LICENSE). Copyright (c) 2026 **ardinal03** (AEX Ecosystem).
