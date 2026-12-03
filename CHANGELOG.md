# Changelog

## 0.2.2

- Fixed `enable_autocenter` permission: the packaged udev rule now makes
  `range`, `gain`, `autocenter` and `enable_autocenter` writable for the
  logged-in user. Applying settings and Reset defaults no longer fail with
  EACCES.

## 0.2.1

- Fixed full-mode USB permissions: the udev rule now grants `0666` to
  `044f:b67f` as well, so the user-level GUI/CLI can enumerate and open the
  wheel after it has been switched to full PC mode. Previously the first
  initialization worked, then the GUI lost the `b67f` node and showed red.
- The installer now restarts an already-active monitor service during
  `--update`, so an auto-update immediately activates the new monitor code.

## 0.2.0

- Added **TMX Control**, a lightweight Qt/PySide6 tray application:
  - system-theme-aware window
  - steering-wheel tray icon: red (no wheel), yellow (initializing),
    green (ready), blinking red (error)
  - live steering/pedal/button display
  - range, gain and autocenter configuration
  - low-gain FFB test buttons with an explicit motor-test opt-in
  - update checker backed by the CodeRebelsAlliance CDN
- Added cross-distro `install.sh` / `uninstall.sh` for user and system
  installs, with dependency hints for Arch, Debian/Ubuntu, Fedora and
  openSUSE.
- Added release packaging: portable `.tar.gz`, `.deb` and `.rpm` plus
  SHA-256 checksums.
- Added a tag-driven GitHub Actions release workflow.
- Added the app metadata, icon, banner and details page to the CDN catalog.
- The monitor watchdog now sets `FF_GAIN=0` when no game has the wheel open
  and restores it when a game opens it, preventing residual force after a
  game exits.
- The monitor retries the steering `flat/fuzz` deadzone clear after udev has
  applied the input-node ACL.

## 0.1.0

- Initial userspace mode initializer, monitor, diagnostics and FFB test tools.
