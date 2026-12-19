"""Ponto de entrada: python -m osint_mundo"""
import logging
import threading

from .collect import loop
from .context import context_loop
from .intelligence import intelligence_loop
from .server import serve
from .tracks import mil_loop, ship_loop


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    threading.Thread(target=loop, daemon=True).start()
    threading.Thread(target=mil_loop, daemon=True).start()
    threading.Thread(target=ship_loop, daemon=True).start()
    threading.Thread(target=context_loop, daemon=True).start()
    threading.Thread(target=intelligence_loop, daemon=True).start()
    serve()


if __name__ == "__main__":
    main()
