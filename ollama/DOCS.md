# Ollama Home Assistant Add-on

This add-on allows you to run Ollama locally.

## Model Manager Web UI (Ingress)

Click **Open Web UI** on the add-on page (or **Ollama Models** in the Home Assistant sidebar if enabled) to open the built-in **Ollama Model Manager**:

- **Live Catalog & Popularity:** Fetches available models and pull counts from `ollama.com` (with an automatic built-in catalog fallback if offline).
- **Hardware Compatibility Scoring:** Inspects host CPU architecture, system RAM, container memory limits, and GPU VRAM to classify each model tag as **Compatible**, **Tight Fit**, or **Insufficient RAM**, pre-selecting the best-fitting tag for your machine.
- **Smart Sorting & Live Pulls:** Ranks models by compatibility and popularity by default, and lets you pull or delete model variants directly with live download progress—without restarting the add-on.

## Configuration

You can also configure startup options and models to automatically pull upon starting.

### `auto_update` (Optional)
Whether to automatically check for and install Ollama updates upon add-on startup without having to rebuild the add-on container.
- Default: `true`

### `ollama_version` (Optional)
Specify which Ollama version to run.
- Default: `"latest"`
- Example: `"0.5.4"` (or any specific released version)

### `models_to_pull` (Optional)
A list of model names to pull. For example:
- `llama3`
- `mistral:7b`
- `phi3`

Enter each model as a new item in the list in the Add-on configuration UI.

We recommend doing this one model at a time, especially for large models, as downloading can take significant time depending on your internet connection.

Once the models are downloaded, they are persisted locally. You can access the Ollama API natively via Home Assistant over HTTP on port `11434` (or whatever you configure the port to be).

## Backups & Storage

To keep Home Assistant backups small:
- The add-on uses a minimal `ubuntu:24.04` base image and downloads the Ollama runtime into `/data/ollama/dist` on first startup.
- Both downloaded models (`/data/ollama/models`) and the Ollama runtime (`/data/ollama/dist`) are excluded from Home Assistant backups.
- Internet access is required on first startup (or after restoring from a backup) so the add-on can re-download the Ollama runtime and any configured `models_to_pull`.

