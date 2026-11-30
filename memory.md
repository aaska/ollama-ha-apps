# Project Memory

- **Project Purpose**: Create a Home Assistant Add-on repository to run Ollama locally.
- **Key Decisions**: 
  - Using minimal `ubuntu:24.04` base image (glibc-compatible with official Ollama releases) and downloading the Ollama runtime into `/data/ollama/dist` on first boot to keep local backup `image.tar` small.
  - Persisting models in `/data/ollama/models` and excluding `/data/ollama` from Home Assistant backups.
  - Taking a list of models to pull via HA add-on configuration.
- **Current Status**: Add-on v0.2.3 with auto-update, app icon/logo, hardened `backup_exclude`, and slim `docker.io/library/ubuntu:24.04` base image.
