"""Fetch, parse, enrich, and sort the Ollama model catalog by compatibility and popularity."""

from html.parser import HTMLParser
import re
import time
from typing import Any
import urllib.error
import urllib.request

from webui.constants import (
    CATALOG_CACHE_TTL_SECONDS,
    COMPAT_FITS,
    FALLBACK_MODELS,
    HTTP_TIMEOUT_SECONDS,
    MULTIPLIER_SUFFIXES,
    OLLAMA_SEARCH_URL,
    USER_AGENT,
)
from webui.hardware import estimate_required_memory_gb, evaluate_compatibility

PULL_NUMBER_PATTERN = re.compile(r"([\d,.]+)\s*([KMB])?", re.IGNORECASE)
_CATALOG_CACHE: dict[str, Any] = {"timestamp": 0.0, "models": [], "source": "fallback"}


def parse_pull_count(raw_text: str) -> int:
    """Convert human-readable pull counts like '85.2M' or '322.9K' to integers."""
    cleaned = raw_text.strip()
    match = PULL_NUMBER_PATTERN.search(cleaned)
    if not match:
        return 0
    number_str = match.group(1).replace(",", "")
    try:
        value = float(number_str)
    except ValueError:
        return 0
    suffix = (match.group(2) or "").upper()
    return int(value * MULTIPLIER_SUFFIXES.get(suffix, 1))


class OllamaSearchParser(HTMLParser):
    """Extract model cards from ollama.com/search HTML via stable x-test-* attributes."""

    def __init__(self) -> None:
        super().__init__()
        self.models: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None
        self._capture_field: str | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        href = attr_map.get("href") or ""
        if tag == "a" and href.startswith("/library/"):
            slug = href.split("/library/", 1)[1].split("/")[0].strip()
            if slug:
                self._current = {
                    "name": slug,
                    "description": "",
                    "pulls_text": "0",
                    "sizes": [],
                    "capabilities": [],
                }
            return
        if self._current is None:
            return
        self._select_capture_field(tag, attr_map)

    def _select_capture_field(self, tag: str, attr_map: dict[str, str | None]) -> None:
        if "x-test-search-response-title" in attr_map:
            self._start_capture("name")
        elif "x-test-pull-count" in attr_map:
            self._start_capture("pulls_text")
        elif "x-test-size" in attr_map:
            self._start_capture("size")
        elif "x-test-capability" in attr_map:
            self._start_capture("capability")
        elif tag == "p" and not self._current.get("description"):
            self._start_capture("description")

    def _start_capture(self, field_name: str) -> None:
        self._capture_field = field_name
        self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._capture_field is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current is not None:
            self._finalize_card()
            return
        if self._capture_field is None or self._current is None:
            return
        text = "".join(self._buffer).strip()
        self._store_captured_value(self._capture_field, text)
        self._capture_field = None
        self._buffer = []

    def _store_captured_value(self, field: str, text: str) -> None:
        if not text or self._current is None:
            return
        if field in {"name", "pulls_text", "description"}:
            self._current[field] = " ".join(text.split())
        elif field == "size":
            self._current["sizes"].append(text.lower())
        elif field == "capability":
            self._current["capabilities"].append(text.lower())

    def _finalize_card(self) -> None:
        card = self._current
        self._current = None
        if not card or not card.get("name"):
            return
        if "cloud" in card["capabilities"] and not card["sizes"]:
            return
        card["pulls_count"] = parse_pull_count(card["pulls_text"])
        card["sizes"] = card["sizes"] or ["latest"]
        self.models.append(card)


def parse_catalog_html(html_text: str) -> list[dict[str, Any]]:
    """Parse ollama.com/search HTML into deduplicated model entries."""
    parser = OllamaSearchParser()
    parser.feed(html_text)
    seen: set[str] = set()
    unique_models: list[dict[str, Any]] = []
    for item in parser.models:
        name = item["name"]
        if name not in seen:
            seen.add(name)
            unique_models.append(item)
    return unique_models


def fetch_remote_catalog(force_refresh: bool = False) -> tuple[list[dict[str, Any]], str]:
    """Fetch popular models from ollama.com with TTL caching and offline fallback."""
    now = time.monotonic()
    cached_valid = (now - _CATALOG_CACHE["timestamp"]) < CATALOG_CACHE_TTL_SECONDS
    if not force_refresh and _CATALOG_CACHE["models"] and cached_valid:
        return (_CATALOG_CACHE["models"], _CATALOG_CACHE["source"])
    request = urllib.request.Request(OLLAMA_SEARCH_URL, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            html_body = response.read().decode("utf-8", errors="ignore")
        parsed = parse_catalog_html(html_body)
        if parsed:
            _CATALOG_CACHE.update({"timestamp": now, "models": parsed, "source": "ollama.com"})
            return (parsed, "ollama.com")
    except (urllib.error.URLError, TimeoutError, OSError):
        pass
    fallback_copy = [dict(entry) for entry in FALLBACK_MODELS]
    return (fallback_copy, "fallback")


def _build_variant_info(
    base_name: str,
    size_tag: str,
    capabilities: list[str],
    installed_map: dict[str, int],
    effective_mem_gb: float,
) -> dict[str, Any]:
    full_name = f"{base_name}:{size_tag}" if size_tag != "latest" else f"{base_name}:latest"
    short_alias = base_name if size_tag == "latest" else full_name
    installed_bytes = installed_map.get(full_name) or installed_map.get(short_alias)
    req_gb = estimate_required_memory_gb(full_name, capabilities, installed_bytes)
    compat = evaluate_compatibility(req_gb, effective_mem_gb)
    return {
        "tag": size_tag,
        "full_name": short_alias,
        "installed": installed_bytes is not None,
        "installed_bytes": installed_bytes or 0,
        "required_gb": req_gb,
        "compatibility": compat,
    }


def _pick_recommended_variant(variants: list[dict[str, Any]]) -> dict[str, Any]:
    fitting = [variant for variant in variants if variant["compatibility"]["status"] == COMPAT_FITS]
    if fitting:
        return max(fitting, key=lambda item: item["required_gb"])
    return min(variants, key=lambda item: item["required_gb"])


def _append_custom_installed(
    catalog_names: set[str],
    installed_map: dict[str, int],
    effective_mem_gb: float,
) -> list[dict[str, Any]]:
    extras: list[dict[str, Any]] = []
    for full_tag, size_bytes in installed_map.items():
        base_name, _, tag = full_tag.partition(":")
        if base_name in catalog_names:
            continue
        variant = _build_variant_info(base_name, tag or "latest", [], installed_map, effective_mem_gb)
        extras.append({
            "name": base_name,
            "description": "Locally installed custom Ollama model.",
            "pulls_text": "Local",
            "pulls_count": 0,
            "capabilities": ["local"],
            "variants": [variant],
            "recommended_tag": variant["tag"],
            "compatibility": variant["compatibility"],
            "installed_count": 1,
        })
        catalog_names.add(base_name)
    return extras


def _resolve_model_sizes(
    model_name: str,
    base_sizes: list[str],
    installed_map: dict[str, int],
) -> list[str]:
    sizes = list(base_sizes or ["latest"])
    for inst_tag in installed_map:
        inst_base, _, inst_ver = inst_tag.partition(":")
        if inst_base == model_name and inst_ver and inst_ver not in sizes:
            sizes.append(inst_ver)
    return sizes


def _enrich_single_entry(
    entry: dict[str, Any],
    installed_map: dict[str, int],
    effective_mem_gb: float,
) -> dict[str, Any]:
    name = entry["name"]
    caps = list(entry.get("capabilities", []))
    sizes = _resolve_model_sizes(name, list(entry.get("sizes") or []), installed_map)
    variants = [_build_variant_info(name, sz, caps, installed_map, effective_mem_gb) for sz in sizes]
    recommended = _pick_recommended_variant(variants)
    return {
        "name": name,
        "description": entry.get("description", ""),
        "pulls_text": entry.get("pulls_text", "0"),
        "pulls_count": int(entry.get("pulls_count", 0)),
        "capabilities": caps,
        "variants": variants,
        "recommended_tag": recommended["tag"],
        "compatibility": recommended["compatibility"],
        "installed_count": sum(1 for v in variants if v["installed"]),
    }


def build_enriched_catalog(
    raw_models: list[dict[str, Any]],
    installed_models: list[dict[str, Any]],
    hardware: dict[str, Any],
) -> list[dict[str, Any]]:
    """Combine catalog models with local installation state and sort by compatibility + popularity."""
    installed_map = {item["name"]: int(item.get("size", 0)) for item in installed_models if item.get("name")}
    effective_mem_gb = float(hardware.get("effective_memory_gb", 8.0))
    enriched = [_enrich_single_entry(entry, installed_map, effective_mem_gb) for entry in raw_models]
    catalog_names = {entry["name"] for entry in raw_models}
    enriched.extend(_append_custom_installed(catalog_names, installed_map, effective_mem_gb))
    enriched.sort(key=lambda item: (item["compatibility"]["rank"], -item["pulls_count"], item["name"]))
    return enriched
