"""
etl/pipeline_utils.py
---------------------
Shared utilities for the ETL pipeline: config loading (with environment
variable interpolation) and a single consistent logger setup, so every stage
(extract, validate, transform, risk_engine, load_postgres) logs to the same
file in the same format instead of each script rolling its own.
"""

import logging
import os
import re
import sys
from pathlib import Path

import yaml

# Project root = parent of the etl/ directory this file lives in
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"

_ENV_PATTERN = re.compile(r"\$\{([^:}]+)(?::([^}]*))?\}")


def _interpolate_env(value):
    """
    Replace ${VAR:default} or ${VAR} tokens in a string with the matching
    environment variable, falling back to the given default (or empty string)
    if the variable isn't set. Lets config.yaml express "use the environment
    variable if present, else use this local-dev default" in one line.
    """
    if not isinstance(value, str):
        return value

    def _replace(match):
        var_name, default = match.group(1), match.group(2)
        return os.environ.get(var_name, default if default is not None else "")

    return _ENV_PATTERN.sub(_replace, value)


def _interpolate_tree(node):
    if isinstance(node, dict):
        return {k: _interpolate_tree(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_interpolate_tree(v) for v in node]
    return _interpolate_env(node)


_config_cache = None


def load_config(config_path=None):
    """
    Load config/config.yaml once per process (cached), with environment
    variable interpolation applied to every string value.
    """
    global _config_cache
    if _config_cache is not None and config_path is None:
        return _config_cache

    path = Path(config_path) if config_path else CONFIG_PATH
    with open(path, "r") as f:
        raw = yaml.safe_load(f)

    resolved = _interpolate_tree(raw)
    if config_path is None:
        _config_cache = resolved
    return resolved


def resolve_path(relative_path):
    """Resolve a path from config.yaml (given relative to project root) to an absolute Path."""
    p = Path(relative_path)
    return p if p.is_absolute() else PROJECT_ROOT / p


_logger_configured = False


def get_logger(name):
    """
    Return a logger that writes to both stdout and logs/pipeline.log, in a
    consistent format, configured once per process regardless of how many
    modules call this.
    """
    global _logger_configured
    cfg = load_config()
    log_path = resolve_path(cfg["paths"]["pipeline_log"])
    log_path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    if not _logger_configured:
        level = getattr(logging, cfg.get("pipeline", {}).get("log_level", "INFO"))
        root.setLevel(level)

        fmt = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)-18s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        file_handler = logging.FileHandler(log_path, mode="a")
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)

        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(fmt)
        root.addHandler(stream_handler)

        _logger_configured = True

    return logging.getLogger(name)
