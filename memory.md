# Project Memory

- **Project Purpose**: Create a Home Assistant Add-on repository to run Ollama locally.
- **Key Decisions**: 
  - Using minimal `ubuntu:24.04` base image (glibc-compatible with official Ollama releases) and downloading the Ollama runtime into `/data/ollama/dist` on first boot to keep local backup `image.tar` small.
  - Persisting models in `/data/ollama/models` and excluding `/data/ollama` from Home Assistant backups.
  - Providing a zero-dependency Python Home Assistant Ingress Web UI (`ollama/webui`, port `8099`) that fetches popular models from `ollama.com` (with an offline fallback catalog), evaluates host RAM/cgroup/GPU compatibility, sorts models by compatibility + popularity, and manages live pulls/deletes alongside the static `models_to_pull` startup option.
- **Current Status**: Add-on v0.3.1 with Ingress Model Manager Web UI (`moveBefore` detached-node fix), auto-update, app icon/logo, hardened `backup_exclude`, and slim `docker.io/library/ubuntu:24.04` base image.
