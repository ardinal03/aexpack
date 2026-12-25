# AEXPack — Next Release Roadmap (`v1.1.0` & Beyond)

This document tracks scoped, high-signal targets after the **`v1.0.0`** stable release, strictly preserving AEXPack's core identity as a **local-first Installed Package & Maintenance Deck** for Ubuntu GNOME Wayland.

---

## Scope Guardrails (Non-Negotiable)

Every candidate item must satisfy all five rules before entering implementation:
1. **No App Store Creep**: Never add remote catalog browsing, store reviews, or uninstalled-app discovery.
2. **Never Touch Active App Internal Caches**: Never delete `~/snap/<app>/common/.cache` or `~/.cache/<app>` of currently installed applications.
3. **Zero-Prompt Startup**: Opening AEXPack must always remain unprivileged and instantaneous.
4. **Zero Cairo & Markup-Safe UI**: All visuals must use pure GTK4 `Gtk.Snapshot` and `ui/helpers.py`, passing `G_DEBUG=fatal-warnings`.
5. **Fail-Closed Privilege Boundary**: Any new privileged helper action must be strictly allowlisted, input-validated, and verified in unit tests.

---

## Target `v1.1.0` — Maintenance Precision & Distribution

### 1. Snap Snapshot Backup & Restore (`PackageDetailPage`)
- Allow creating an explicit manual snapshot (`snap save <name>`) before uninstalling or experimenting with a Snap package.
- Add **Restore Snapshot** (`snap restore <set-id>`) with a clear dry-run confirmation warning that active app data will be replaced.
- Requires adding allowlisted `snap_save_snapshot` and `snap_restore_snapshot` actions to `aexpack_helper.py` with strict name/ID validation and closed-app check.

### 2. 30-Day Reclaimed & Footprint Trend (`HistoryView`)
- Record periodic lightweight footprint totals (`total_snap_bytes`, `total_apt_bytes`, `total_flatpak_bytes`, `reclaimable_bytes`) alongside cleanup history in `~/.local/share/aexpack/history.json`.
- Render a compact pure-GTK4 `Gtk.Snapshot` trend bar/sparkline in `HistoryView` showing net disk savings over time (zero external charting libraries).

### 3. Signed Static APT Repository (Self-Updating via `apt upgrade`)
- Extend `.github/workflows/ci.yml` on `v*` tag releases to publish a lightweight signed APT repository on GitHub Pages (`dists/stable/...`).
- Enables Ubuntu users to install and update **AEXPack** automatically via standard `sudo apt update && sudo apt upgrade` (and directly inside AEXPack's own **Updates** tab).

### 4. Real-World GNOME Wayland Screenshots & Showcase
- Capture crisp high-DPI screenshots of Overview, Cleanup Audit, Packages (Card Grid & Detail), Updates, and History in both **Ubuntu Dark** and **Ubuntu Light** native modes.
- Embed preview gallery in `README.md` (matching AEXDeck's showcase structure).

---

## Target `v1.2.0` — AEX Ecosystem Synergy

### 1. Optional AEXDeck Companion Extension (Read-Only)
- Expose a lightweight AEXDeck extension wrapping `aexpack --audit-json` so an **AEXDeck** Android dashboard tile can display live *"Reclaimable Storage & Pending Updates"* telemetry over local `aexdeck-1` LAN transport without duplicating scanning logic.

### 2. APT Package Hold / Unhold Controls
- Allow explicitly holding/unholding non-critical APT packages (`apt-mark hold` / `apt-mark unhold`) from `PackageDetailPage`, with clear `Held` badges already supported in `v1.0.0`.

### 3. Additional Localization Catalogs
- Add community-contributed `.po` catalogs compiled automatically via `scripts/compile-po.py` with CI coverage verification.

---

## Release Gate Checklist (Every Release)

- [ ] `python3 -m compileall -q src tests scripts/compile-po.py` passes with 0 errors.
- [ ] `PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v` passes 100% (including `G_DEBUG=fatal-warnings` Wayland render, CSS class audit, 100% i18n coverage, and helper security guards).
- [ ] `./scripts/build-deb.sh` produces a clean `.deb` with `0755`/`0644 root:root` permissions verified by `dpkg-deb --contents`.
- [ ] Clean install test on Ubuntu GNOME Wayland via `/tmp/aexpack_*.deb` succeeds with working Polkit prompt, desktop icon, and CLI launcher.
