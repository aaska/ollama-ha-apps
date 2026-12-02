# Task List

## In Progress

## To Do
- [ ] Connect with Home Assistant to test the Add-on.
- [ ] Enhance documentation.

## Done
- [x] Fix `moveBefore` DOM hierarchy error on initial detached table rows in Ingress Web UI (`ollama/webui/static/app.js`), add regression test, and bump version to `0.3.1` [REH, TDT].
- [x] Add Home Assistant Ingress Model Manager Web UI (`ollama/webui`) sorting available Ollama models by system hardware compatibility and popularity, with unit tests, and bump version to `0.3.0` [CA, DM, ISA, REH, SFT, TDT].
- [x] Fix `build.yaml` base image reference (`docker.io/library/ubuntu:24.04`) to pass HA Supervisor regex validation and bump version to `0.2.3` [ISA, REH].
- [x] Switch base image to slim `ubuntu:24.04` with first-boot Ollama download to shrink backup `image.tar` from ~3.4 GB to ~130 MB [SF, REH, ISA].
- [x] Harden `backup_exclude` in `ollama/config.yaml` to exclude entire `ollama` directory and bump version to `0.2.2` [SF, ISA].
- [x] Create hybrid Home Assistant & Ollama app icon (`icon.png`) and logo (`logo.png`) and bump version to `0.2.1` [ISA, SF].
- [x] Implement dynamic in-container self-update for Ollama without rebuilding and bump version to `0.2.0` [SF, ISA].
- [x] Exclude downloaded models from Home Assistant backups to save space.
- [x] Fix container starting error by overriding base image ENTRYPOINT and bumping version to `0.1.1`.
- [x] Create `build.yaml` to override Supervisor default Alpine image injection.
- [x] Fix Docker build relying on HA Supervisor alpine base instead of official Ollama base.
- [x] Fix add-on config schema format for string arrays.
- [x] Fix invalid map in `config.yaml` causing add-on store to discard the add-on.
- [x] Initial planning for Ollama HA addon.
- [x] Add basic repository configs and ollama add-on files.
