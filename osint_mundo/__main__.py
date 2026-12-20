"""Ponto de entrada: python -m osint_mundo"""
import logging
import threading

from .collect import loop
from .context import context_loop
from .intelligence import intelligence_loop
from .resilience import supervise
from .server import serve
from .tracks import mil_loop, ship_loop


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for name, target in (("main", loop), ("aircraft", mil_loop), ("ships", ship_loop),
                         ("context", context_loop), ("local_ai", intelligence_loop)):
        threading.Thread(target=supervise, args=(name, target),
                         kwargs={"allow_return": name == "local_ai"}, daemon=True,
                         name=f"mimir-{name}").start()
    serve()


if __name__ == "__main__":
    main()
