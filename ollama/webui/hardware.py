"""Host hardware inspection and model memory compatibility evaluation."""

from pathlib import Path
import platform
import re
import subprocess
from typing import Any

from webui.constants import (
    BASE_RUNTIME_OVERHEAD_GB,
    BYTES_PER_GB,
    BYTES_PER_MB,
    COMPAT_FITS,
    COMPAT_SORT_RANK,
    COMPAT_TIGHT,
    COMPAT_TOO_LARGE,
    DEFAULT_UNKNOWN_MODEL_GB,
    EMBEDDING_DEFAULT_RAM_GB,
    MEMORY_PER_BILLION_PARAMS_GB,
    PARAM_SIZE_REGEX,
    SAFE_MEMORY_RATIO,
    TIGHT_MEMORY_RATIO,
)

PARAM_PATTERN = re.compile(PARAM_SIZE_REGEX, re.IGNORECASE)
INLINE_PARAM_PATTERN = re.compile(r"(?:^|[:_-])(?:e)?(\d+(?:\.\d+)?)([bm])(?:$|[:_-])", re.IGNORECASE)


def _read_meminfo_gb(meminfo_path: str = "/proc/meminfo") -> tuple[float, float]:
    """Return (total_ram_gb, available_ram_gb) from Linux /proc/meminfo."""
    path = Path(meminfo_path)
    if not path.is_file():
        return (8.0, 6.0)
    values_kb: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        key, sep, rest = line.partition(":")
        token = rest.strip().split()[0] if sep and rest.strip() else ""
        if token.isdigit():
            values_kb[key.strip()] = int(token)
    total_gb = values_kb.get("MemTotal", 8 * 1024 * 1024) / (1024 * 1024)
    avail_gb = values_kb.get("MemAvailable", int(total_gb * 0.75 * 1024 * 1024)) / (1024 * 1024)
    return (round(total_gb, 2), round(avail_gb, 2))


def _apply_cgroup_limit_gb(total_gb: float, cgroup_path: str = "/sys/fs/cgroup/memory.max") -> float:
    """Clamp total RAM to container cgroup v2 limit when set."""
    path = Path(cgroup_path)
    if not path.is_file():
        return total_gb
    raw = path.read_text(encoding="utf-8", errors="ignore").strip()
    if not raw.isdigit():
        return total_gb
    limit_gb = int(raw) / BYTES_PER_GB
    if limit_gb <= 0 or limit_gb > 4096:
        return total_gb
    return round(min(total_gb, limit_gb), 2)


def _detect_nvidia_gpu() -> tuple[str | None, float]:
    """Detect NVIDIA GPU name and total VRAM in GB via nvidia-smi if available."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return (None, 0.0)
    if result.returncode != 0 or not result.stdout.strip():
        return (None, 0.0)
    first_line = result.stdout.strip().splitlines()[0]
    parts = [part.strip() for part in first_line.split(",")]
    if len(parts) < 2 or not parts[1].isdigit():
        return (parts[0] if parts else None, 0.0)
    vram_gb = round(int(parts[1]) / 1024.0, 2)
    return (parts[0], vram_gb)


def _detect_rocm_vram_gb(drm_root: str = "/sys/class/drm") -> float:
    """Detect AMD GPU VRAM in GB from Linux sysfs if exposed."""
    root = Path(drm_root)
    if not root.is_dir():
        return 0.0
    for vram_file in root.glob("card*/device/mem_info_vram_total"):
        raw = vram_file.read_text(encoding="utf-8", errors="ignore").strip()
        if raw.isdigit() and int(raw) > BYTES_PER_MB * 512:
            return round(int(raw) / BYTES_PER_GB, 2)
    return 0.0


def detect_hardware_profile() -> dict[str, Any]:
    """Inspect current host CPU architecture, RAM, cgroup limits, and GPU VRAM."""
    raw_arch = platform.machine().lower()
    arch = "arm64" if raw_arch in {"aarch64", "arm64"} else ("amd64" if raw_arch in {"x86_64", "amd64"} else raw_arch)
    total_ram_gb, avail_ram_gb = _read_meminfo_gb()
    total_ram_gb = _apply_cgroup_limit_gb(total_ram_gb)
    avail_ram_gb = min(avail_ram_gb, total_ram_gb)
    gpu_name, gpu_vram_gb = _detect_nvidia_gpu()
    if gpu_vram_gb <= 0:
        rocm_vram = _detect_rocm_vram_gb()
        if rocm_vram > 0:
            gpu_name, gpu_vram_gb = ("AMD GPU", rocm_vram)
    effective_budget_gb = round(max(total_ram_gb, gpu_vram_gb), 2)
    return {
        "arch": arch,
        "total_ram_gb": total_ram_gb,
        "available_ram_gb": avail_ram_gb,
        "gpu_name": gpu_name,
        "gpu_vram_gb": gpu_vram_gb,
        "effective_memory_gb": effective_budget_gb,
    }


def parse_parameter_billions(size_token: str) -> float | None:
    """Parse a size token such as '3b', '360m', 'e4b', or 'llama3.2:3b' into billions of parameters."""
    cleaned = size_token.strip().lower()
    direct = PARAM_PATTERN.match(cleaned)
    match = direct or INLINE_PARAM_PATTERN.search(cleaned)
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower()
    return amount / 1000.0 if unit == "m" else amount


def estimate_required_memory_gb(
    size_token: str,
    capabilities: list[str] | None = None,
    installed_bytes: int | None = None,
) -> float:
    """Estimate runtime RAM/VRAM required in GB to load and run a model variant."""
    if installed_bytes and installed_bytes > 0:
        return round((installed_bytes / BYTES_PER_GB) + 0.55, 2)
    billions = parse_parameter_billions(size_token)
    if billions is not None:
        return round(billions * MEMORY_PER_BILLION_PARAMS_GB + BASE_RUNTIME_OVERHEAD_GB, 2)
    caps = capabilities or []
    if "embedding" in caps or "embed" in size_token.lower():
        return EMBEDDING_DEFAULT_RAM_GB
    return DEFAULT_UNKNOWN_MODEL_GB


def evaluate_compatibility(required_gb: float, effective_memory_gb: float) -> dict[str, Any]:
    """Classify whether a model fits comfortably, fits tightly, or exceeds host memory."""
    budget = max(effective_memory_gb, 0.5)
    ratio = required_gb / budget
    if ratio <= SAFE_MEMORY_RATIO:
        status, label = (COMPAT_FITS, "Compatible")
    elif ratio <= TIGHT_MEMORY_RATIO:
        status, label = (COMPAT_TIGHT, "Tight Fit")
    else:
        status, label = (COMPAT_TOO_LARGE, "Insufficient RAM")
    return {
        "status": status,
        "rank": COMPAT_SORT_RANK[status],
        "label": label,
        "required_gb": round(required_gb, 2),
        "memory_ratio": round(ratio, 2),
    }
