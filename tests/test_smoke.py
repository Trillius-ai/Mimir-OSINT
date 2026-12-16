"""Fumo: todos os módulos importam sem rede nem efeitos secundários."""
import importlib
import pkgutil

import osint_mundo


def test_importa_todos_os_modulos():
    names = [m.name for m in pkgutil.iter_modules(osint_mundo.__path__)]
    assert "validate" in names and "collect" in names and "server" in names
    for name in names:
        importlib.import_module(f"osint_mundo.{name}")
