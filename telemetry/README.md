# Telemetry (QGroundControl 5.1.5)

`qgc/` mirrors the QGroundControl source tree but holds **only the files we changed** (plus our new files).
The first commit that touches a file adds the untouched upstream version, so `git log -p telemetry/qgc`
shows every change we made, in order.

Build: `telemetry/build.sh` (clones tag `v5.1.5`, copies `qgc/` over it, builds with CMake/Ninja).

Rules we kept: no change to flight logic, MAVLink, parameters or safety colours — only name, icon and look.

## Windows and macOS builds

`.github/workflows/telemetry-desktop.yml` builds the same `qgc/` changes for **Windows (x64 installer .exe)** and
**macOS (universal .dmg, Intel + Apple Silicon)** on GitHub Actions, with upstream QGC v5.1.5's own CI recipe. It runs
when `telemetry/qgc/` changes; the files appear under the workflow run's **Artifacts**, and a tag `telemetry-vX.Y`
also attaches them to a GitHub release.

Both are **unsigned** (no paid certificates):

- Windows: SmartScreen says "Windows protected your PC" → **More info → Run anyway**.
- macOS: drag the app to Applications, then right-click it → **Open** → **Open** (first launch only), or run
  `xattr -dr com.apple.quarantine /Applications/Telemetry.app`.

The radio shows up as a COM port (Windows) or `/dev/cu.usbserial-…` (macOS); Telemetry finds it like on Ubuntu.
