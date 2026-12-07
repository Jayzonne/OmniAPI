"""Découverte des plugins : chaque sous-dossier de plugins/ contenant un plugin.py est chargé.
Les dossiers qui commencent par « _ » (comme _modele) sont ignorés."""

import importlib.util
import logging
import sys
import traceback

from .db import ROOT
from .plugin_base import BasePlugin

PLUGINS_DIR = ROOT / "plugins"
log = logging.getLogger("loader")

PLUGINS: dict = {}
LOAD_ERRORS: dict = {}


def load_all():
    PLUGINS.clear()
    LOAD_ERRORS.clear()
    for folder in sorted(PLUGINS_DIR.iterdir()):
        if not folder.is_dir() or folder.name.startswith(("_", ".")):
            continue
        file = folder / "plugin.py"
        if not file.exists():
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"omniapi_plugins.{folder.name}", file)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            cls = getattr(module, "Plugin")
            if not issubclass(cls, BasePlugin):
                raise TypeError("La classe Plugin doit hériter de BasePlugin")
            plugin = cls()
            if not plugin.id or plugin.id == "base":
                plugin.id = folder.name
            PLUGINS[plugin.id] = plugin
            log.info("Plugin chargé : %s", plugin.id)
        except Exception:
            LOAD_ERRORS[folder.name] = traceback.format_exc(limit=3)
            log.error("Impossible de charger %s\n%s", folder.name, LOAD_ERRORS[folder.name])
    return PLUGINS
