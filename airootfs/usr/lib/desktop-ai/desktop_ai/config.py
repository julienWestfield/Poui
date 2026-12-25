"""Reads /etc/desktop-ai.conf, then the user's own override."""
import configparser
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    model: str = "qwen3:4b"
    url: str = "http://127.0.0.1:11434"
    context: int = 8192


def distro_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("NAME="):
                return line[5:].strip("\"'")
    except OSError:
        pass
    return "Linux"


def load() -> Config:
    parser = configparser.ConfigParser()
    user = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    parser.read(["/etc/desktop-ai.conf", user / "desktop-ai.conf"])
    cfg = Config()
    if parser.has_section("ai"):
        s = parser["ai"]
        cfg.model = s.get("model", cfg.model)
        cfg.url = s.get("url", cfg.url).rstrip("/")
        cfg.context = s.getint("context", cfg.context)
    return cfg
