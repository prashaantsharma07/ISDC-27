# Contributing

The apps run on Ubuntu, Windows 11 and macOS. Three rules keep it that way while features change:

1. **Say what an app is in `teammars.toml`, not in scripts.** A new app or role is one `[apps.<name>]`
   entry: its command (`run`, with `"python"` meaning the project's own Python), its ports (`tcp`, `udp`),
   what it needs (`camera`, `serial`, `display`), and the page that answers when it is up (`health`,
   `open`). The launcher, `teammars run`, the firewall and the checks pick it up from there. If a command
   differs per OS, give a table: `run.linux = [...]`, `run.windows = [...]`, `run.macos = [...]`.
2. **Ask the OS through `teammars_platform`, never directly.** Cameras (`tp.open_camera`,
   `tp.list_cameras`), the radio (`tp.find_radio`, `tp.list_serial`), folders (`tp.data_dir`,
   `tp.app_config_file`), IP addresses (`tp.local_ips`), processes, firewall, shortcuts. No `/dev/...`,
   `/sys/...`, `zenity`, `gsettings`, `xdg-open` or `bash` in feature code. If you need something new from
   the OS, add one function to `teammars_platform/__init__.py` and one per backend
   (`_linux.py`, `_windows.py`, `_macos.py`).
3. **Keep the Ubuntu path working as it is.** `install_apps.sh`, `setup.sh` and the dock icons stay the
   Ubuntu way in; the cross-platform pieces sit beside them.

Before a pull request: `python -m unittest discover -s tests` and `python teammars.py check`. CI runs
both on Ubuntu, Windows and macOS (`.github/workflows/ci.yml`); a test there fails if Linux-only paths
appear outside `teammars_platform/`.

The full checklist for feature updates (by kind of change) is in
[docs/MULTIPLATFORM.md](docs/MULTIPLATFORM.md#6-when-there-is-a-feature-update).
