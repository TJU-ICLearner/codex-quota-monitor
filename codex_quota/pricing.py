"""API-equivalent token cost estimates and user pricing overrides."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path

DEFAULT_PRICING_VERSION = "2026-12"


def _rate(input_rate: float, cached: float, output: float, cache_write: float | None = None) -> dict:
    return {
        "input": input_rate,
        "cached_input": cached,
        "cache_write_input": input_rate * 1.25 if cache_write is None else cache_write,
        "output": output,
    }


# Standard short-context rates where published. Historical aliases use a
# comparable model, and unpublished cache-write rates use 1.25x input.
_MODEL_RATES = {
    "gpt-5.4": _rate(2.50, 0.25, 15.00),
    "gpt-5.3-codex": _rate(1.75, 0.175, 14.00),
    "gpt-5.2-codex": _rate(1.75, 0.175, 14.00),
    "gpt-5.1-codex": _rate(1.25, 0.125, 10.00),
    "gpt-5-codex": _rate(1.25, 0.125, 10.00),
    "gpt-5": _rate(1.25, 0.125, 10.00),
    "gpt-5-mini": _rate(0.25, 0.025, 2.00),
    "gpt-5-nano": _rate(0.05, 0.005, 0.40),
    "o3": _rate(2.00, 0.50, 8.00),
    "o3-pro": _rate(20.00, 20.00, 80.00),
    "o4-mini": _rate(1.10, 0.275, 4.40),
    "gpt-4.1": _rate(2.00, 0.50, 8.00),
    "gpt-4.1-mini": _rate(0.40, 0.10, 1.60),
    "gpt-4o": _rate(2.50, 1.25, 10.00),
    "gpt-4o-mini": _rate(0.15, 0.075, 0.60),
    "gpt-6.3-astra": _rate(8.00, 0.40, 40.00, 10.00),
    "gpt-6.2-sol": _rate(2.00, 0.10, 10.00, 2.50),
    "gpt-6.1-sol": _rate(2.00, 0.10, 10.00, 2.50),
    "gpt-6.1-terra": _rate(1.00, 0.05, 5.00, 1.25),
    "gpt-6-sol": _rate(2.00, 0.10, 10.00, 2.50),
    "gpt-5.6-terra": _rate(1.00, 0.05, 5.00, 1.25),
}

_PREFIX_MODELS = {
    "gpt-6.3": "gpt-6.3-astra",
    "gpt-6.2": "gpt-6.2-sol",
    "gpt-6.1-terra": "gpt-6.1-terra",
    "gpt-6.1": "gpt-6.1-sol",
    "gpt-6": "gpt-6-sol",
    "gpt-5.6": "gpt-5.6-terra",
    "gpt-5.4": "gpt-5.4",
    "gpt-5.3": "gpt-5.3-codex",
    "gpt-5.2": "gpt-5.2-codex",
    "gpt-5.1": "gpt-5.1-codex",
    "gpt-5-mini": "gpt-5-mini",
    "gpt-5-nano": "gpt-5-nano",
    "gpt-5": "gpt-5",
    "o3-pro": "o3-pro",
    "o3": "o3",
    "o4-mini": "o4-mini",
    "gpt-4.1-mini": "gpt-4.1-mini",
    "gpt-4.1": "gpt-4.1",
    "gpt-4o-mini": "gpt-4o-mini",
    "gpt-4o": "gpt-4o",
}

DEFAULT_PRICING_TABLE = {
    "version": DEFAULT_PRICING_VERSION,
    "currency": "USD",
    "unit": "per_1m_tokens",
    "models": _MODEL_RATES,
    "prefixes": [
        {"prefix": prefix, "rates": _MODEL_RATES[model].copy()}
        for prefix, model in _PREFIX_MODELS.items()
    ],
    "default": _rate(2.50, 0.25, 15.00, 3.125),
}


def _merge_dict(base: dict, overrides: dict) -> dict:
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge_dict(base[key], value)
        else:
            base[key] = deepcopy(value)
    return base


def load_pricing_table(config_path: str | Path | None = None) -> dict:
    """Load a separate table and merge model, fallback and prefix overrides."""
    table = deepcopy(DEFAULT_PRICING_TABLE)
    if config_path is None:
        return table

    with Path(config_path).expanduser().open(encoding="utf-8") as handle:
        overrides = json.load(handle)
    if not isinstance(overrides, dict):
        raise ValueError("Pricing configuration must be a JSON object")

    custom_prefixes = overrides.pop("prefixes", [])
    _merge_dict(table, overrides)
    defaults_by_prefix = {rule["prefix"]: rule for rule in table["prefixes"]}
    for rule in custom_prefixes:
        prefix = rule["prefix"]
        base = defaults_by_prefix.setdefault(prefix, {"prefix": prefix, "rates": {}})
        _merge_dict(base, rule)
    if custom_prefixes:
        custom_order = dict.fromkeys(rule["prefix"] for rule in custom_prefixes)
        table["prefixes"] = [defaults_by_prefix.pop(prefix) for prefix in custom_order]
        table["prefixes"].extend(defaults_by_prefix.values())
    return table


def resolve_model_pricing(
    model: str | None, pricing_table: dict | None = None
) -> tuple[dict, str, bool]:
    """Resolve exact, case-insensitive and ordered prefix rules."""
    table = DEFAULT_PRICING_TABLE if pricing_table is None else pricing_table
    default = table["default"]
    if model:
        models = table["models"]
        if model in models:
            return {**default, **models[model]}, f"exact:{model}", False
        normalized = model.strip().lower()
        for name, rates in models.items():
            if name.lower() == normalized:
                return {**default, **rates}, f"exact:{name}", False
        for rule in table["prefixes"]:
            prefix = rule["prefix"]
            if normalized.startswith(prefix.lower()):
                return {**default, **rule["rates"]}, f"prefix:{prefix}", False
    return default.copy(), "fallback:default", True


def compute_weighted_cost(
    input_tokens: int,
    cached_input_tokens: int,
    cache_write_input_tokens: int,
    output_tokens: int,
    reasoning_output_tokens: int = 0,
    includes_reasoning: bool | None = True,
    model: str | None = None,
    pricing_table: dict | None = None,
) -> dict:
    """Calculate the API-equivalent cost of one usage delta."""
    rates, matched_rule, is_fallback = resolve_model_pricing(model, pricing_table)
    uncached = max(0, input_tokens - cached_input_tokens)
    billable_output = output_tokens
    if includes_reasoning is False:
        billable_output += reasoning_output_tokens
    cost = (
        uncached * rates["input"]
        + cached_input_tokens * rates["cached_input"]
        + cache_write_input_tokens * rates["cache_write_input"]
        + billable_output * rates["output"]
    ) / 1_000_000
    return {
        "cost_usd": float(cost),
        "uncached_input_tokens": uncached,
        "cached_input_tokens": cached_input_tokens,
        "cache_write_input_tokens": cache_write_input_tokens,
        "billable_output_tokens": billable_output,
        "matched_rule": matched_rule,
        "is_fallback": is_fallback,
    }


def _write_json(path: Path, value: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, allow_nan=False, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def export_default_pricing(path: str | Path) -> Path:
    """Atomically write the built-in pricing table as UTF-8 JSON."""
    return _write_json(Path(path).expanduser(), DEFAULT_PRICING_TABLE)
