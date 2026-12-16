"""Ponto de entrada: python -m osint_mundo"""
import threading

from .collect import loop
from .server import serve
from .tracks import mil_loop, ship_loop


def main():
    threading.Thread(target=loop, daemon=True).start()
    threading.Thread(target=mil_loop, daemon=True).start()
    threading.Thread(target=ship_loop, daemon=True).start()
    serve()


if __name__ == "__main__":
    main()
