"""Apple customer-review RSS controlled collection prototype."""

from .core import (
    ConfigError,
    PrototypeError,
    analyze_collection,
    collect_due,
    init_manifest,
    load_config,
    rss_url,
    status_payload,
    verify_collection,
)

__all__ = [
    "ConfigError",
    "PrototypeError",
    "analyze_collection",
    "collect_due",
    "init_manifest",
    "load_config",
    "rss_url",
    "status_payload",
    "verify_collection",
]
