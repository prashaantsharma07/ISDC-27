import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path=None):
    path = path or os.environ.get("GS_CONFIG") or os.path.join(ROOT, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["_root"] = ROOT
    cfg["_path"] = path
    return cfg


def path(cfg, p):
    """Resolve a path from the config relative to the package folder."""
    return p if os.path.isabs(p) else os.path.join(cfg["_root"], p)


def data_dir(cfg, *sub):
    d = path(cfg, cfg.get("data_dir", "flight_data"))
    d = os.path.join(d, *sub)
    os.makedirs(d, exist_ok=True)
    return d
