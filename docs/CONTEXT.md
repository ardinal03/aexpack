# AEXPack — Project Context & Product Specification (v1.0.0)

## 1. Overview

**AEXPack** is a native GTK4 / Libadwaita **Local-First Package & Maintenance Deck** built specifically for **Ubuntu GNOME Wayland**, part of the **AEX Ecosystem** alongside **AEXDeck** and **AEXTube**.

Existing graphical software centers (such as GNOME Software and Ubuntu App Center) focus on discovering and installing applications, while hiding the storage footprint and accumulated system debris left behind by **Snap**, **APT**, and **Flatpak** over time. AEXPack fills this gap with a clean, **native Ubuntu / Libadwaita App Center-inspired** interface to inspect installed packages, visualize per-package disk consumption, identify obsolete artifacts and orphaned data, perform safe cleanups with live `apt-get -s` simulation, track cleanup history, and manage updates or removals.

---

## 2. Problem Statement

On Ubuntu GNOME systems, users routinely experience unexplained disk usage growth and lack visibility into package maintenance state:

- **Snap storage bloat is opaque**:
  - Disabled/old Snap revisions remain mounted or stored under `/var/lib/snapd/snaps/` (controlled by `refresh.retain`, default `2`).
  - `/var/lib/snapd/cache` and `/var/lib/snapd/snapshots` accumulate large binary artifacts with no native GUI visibility.
  - Uninstalling a Snap leaves behind orphaned user data (`~/snap/<pkg>`) and system data (`/var/snap/<pkg>`).
  - Old base, runtime, and content snaps (e.g., `core18`, `gnome-3-38-2004`, `gtk-common-themes`) stay installed even after every dependent application has been upgraded or removed.
- **APT debris requires CLI knowledge**:
  - Unused dependencies (`apt autoremove`), residual package configurations (`dpkg` status `rc`), cached `.deb` archives (`/var/cache/apt/archives`), held/broken packages, and superseded Linux kernels are invisible to most desktop users.
- **Per-package disk impact is fragmented**:
  - Users cannot easily see the combined footprint of an application across its active package, disabled revisions, user data, system data, and runtime dependencies in one place.

---

## 3. Product Positioning

### Goals (`v1.0.0`)
1. **Installed Package Management**: Browse, search, filter (including **Manual / Apps**), sort, update, and remove installed **Snap**, **APT**, and optional **Flatpak** packages in a unified interface.
2. **Deep Storage & Cleanup Audit**: Detect, explain, measure, and safely clean obsolete packages, caches, snapshots, orphaned data directories, unused runtimes, and old kernels.
3. **Full Per-Package Breakdown**: GPU-rendered visual breakdown of active package size, obsolete revisions, user data (`~/snap` / `~/.var/app`), system data (`/var/snap`), and related bases/dependencies, with direct contextual actions.
4. **Safe-by-Default Operations**: Dry-run previews with read-only `apt-get -s` reverse-dependency simulation, dual-layer critical system package protection, Trash-first deletion for orphaned user data, and live streaming command output.
5. **Native Ubuntu Wayland Experience**: Clean Libadwaita / Ubuntu Yaru theme (**Follow System** default with **Dark** and **Light** options, honoring the desktop accent color and native buttons/banners), zero Cairo dependency, zero-prompt startup, GNOME keyboard shortcuts, AppStream metadata, optional `systemd --user` storage monitoring, cleanup history/stats, Markdown/JSON report export, and 100%-covered English + Indonesian localization.

### Explicit Non-Goals
- **Not an App Store**: No remote catalog browsing, store discovery, ratings/reviews, or searching for uninstalled packages to install.
- **No Active Application Internal Cache Cleaning**: Never touches internal caches of currently installed applications (`~/snap/<app>/common/.cache`, `~/.cache/<app>`).
- **No Always-On Root Daemon**: Monitoring is strictly opt-in, runs unprivileged via `systemd --user`, and is disabled by default.
- **No Flatpak Packaging of AEXPack itself**: Distributed as a native Ubuntu `.deb` package because sandboxed packaging interferes with direct `snapd`, `apt`, and host filesystem maintenance.

---

## 4. Target Environment

- **Primary OS**: Ubuntu Desktop with GNOME on Wayland (validated on **Ubuntu 26.04.1 LTS**, GTK `4.22.4`, Libadwaita `1.9.1`, and CI-tested on **Ubuntu 24.04 LTS**).
- **Runtime Dependencies**: Python 3.11+, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `python3-apt`, `snapd`, `pkexec` (zero `python3-gi-cairo` required).
- **App ID / Binary / License**: `io.github.ardinal03.AEXPack` · `/usr/bin/aexpack` · `/usr/libexec/aexpack-helper` · **GPL-3.0 License**.

---

## 5. Detection & Cleanup Scope

### Snap Backend
| Category | Detection Basis | Safety Handling |
|---|---|---|
| **Disabled / Obsolete Revisions** | `/v2/snaps?select=all` (`status != "active"`) + `refresh.retain` | Helper verifies `disabled` state (fail-closed) before removal; never removes active revision |
| **Snap Cache** | `/var/lib/snapd/cache` (`0700 root:root`) | On-demand privileged scan (`pkexec`); refuses symlinks; removes only regular files |
| **Saved Snapshots** | `/v2/snapshots` (unprivileged metadata & size) | Marked `Review` (unselected by default); user explicitly chooses snapshot sets to forget |
| **Orphaned User Data** | `~/snap/<name>` not in installed snaps | Folder inspect button + **Move to Trash** (default) or Permanent Delete |
| **Orphaned System Data** | `/var/snap/<name>` not in installed snaps | Helper verifies Snap is uninstalled (fail-closed) + anti-symlink guard |
| **Orphaned Base / Runtime / Content Snaps** | Base & content slots (`/v2/connections`) with zero active consumers | Marked `Review` (unselected by default); core `snapd`/`bare`/active bases protected |

### APT Backend
| Category | Detection Basis | Safety Handling |
|---|---|---|
| **Unused Dependencies (`autoremove`)** | `python3-apt` (`pkg.is_auto_removable`) | Simulated via read-only `apt-get -s`; blocks if any collateral reverse-dependency is critical |
| **Residual Configs (`rc`)** | `dpkg` / `python3-apt` (`has_config_files`) | Helper verifies `config-files` (`rc`) state (fail-closed) + critical denylist |
| **APT Package Cache** | `/var/cache/apt/archives/*.deb` (`0755`) | Cleaned via `apt-get clean` |
| **Old Linux Kernels** | Installed `linux-{image,modules,headers}-*` | Always retains currently running kernel (`uname -r`) AND highest installed kernel |

### Optional Flatpak Backend (Auto-Enabled When `flatpak` Is Installed)
| Category | Detection Basis | Safety Handling |
|---|---|---|
| **Unused Runtimes** | `flatpak uninstall --unused --assumeno` | User-scoped without root; system-scoped via `aexpack-helper` |
| **Orphaned User Data** | `~/.var/app/<app-id>` not installed | Folder inspect button + **Move to Trash** (default) |

---

## 6. Information Architecture & UX

Uses Libadwaita `AdwNavigationSplitView` styled after Ubuntu App Center: a clean sidebar with uniform 1px Yaru outline icons (*Overview*, *Cleanup*, *Packages*, *Updates*, *History*) plus bottom utility rows (**Rescan** with inline relative scan status, and **Menu** opening *Export Audit Report*, *Preferences*, *Keyboard Shortcuts*, *About AEXPack*), paired with a flat top HeaderBar featuring a **global package SearchBar** (which switches cleanly into a unified Back + package title bar during Package Detail drill-down):

1. **Overview**: Responsive `4×1` / `2×2` interactive KPI cards (with colored symbolic icons), side-by-side System Disk Space (`/` & `/home`) cards, segmented Package Storage Breakdown card, Top 6 Largest Packages 2-column card grid, Maintenance Highlights, System & Snap Health (`/dev/loop` mounts, refresh schedule, held/broken alerts), and Ubuntu-style `refresh.retain` stepper control.
2. **Cleanup & Storage**: Native Ubuntu protected cache banner (zero-prompt startup), categorized checklist with folder-inspect & `Review` badges, Trash toggle, and dry-run confirmation.
3. **Packages**: Dedicated underline category tab bar (**All / Apps / Snap / APT / Flatpak / Obsolete / Unused**) separated cleanly from the count, sort, and **Card Grid / Compact List** switcher bar, with unified single-headerbar **Package Detail Page** (4-column metadata strip + storage breakdown) and post-uninstall orphan alert.
4. **Updates**: Summary card + Snap, APT, and Flatpak updates with APT refresh age, `Running` Snap warnings, and live streaming `ProgressDialog`.
5. **History**: All-time reclaimed-space statistics cards and expandable per-run execution logs (`~/.local/share/aexpack/history.json`).
