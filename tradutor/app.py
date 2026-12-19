"""Tradutor local Argos EN<->PT com deteção de língua.

POST /translate {q, target} -> {translatedText, source}
Se a língua detetada não for inglês nem português, devolve 422
para o site usar o serviço público como fallback.
GET /health -> {status, service, languages}
"""
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import argostranslate.translate as _argos
except Exception:  # pragma: no cover - depende do ambiente
    _argos = None

try:
    from langdetect import DetectorFactory
    from langdetect import detect as _langdetect

    DetectorFactory.seed = 0
except Exception:  # pragma: no cover - depende do ambiente
    _langdetect = None

# Heurística PT primeiro: o langdetect falha em títulos curtos
# em português e o Argos EN->PT sobre texto PT inventa negações.
PT_MARKS = {"de", "a", "o", "que", "em", "do", "da", "para", "com",
            "não", "ao", "os", "as", "um", "uma", "por", "pelo",
            "pela", "dos", "das", "se", "mais", "após", "sobre",
            "governo", "portugal", "lisboa", "brasil", "também"}


def detect_source(q, target="pt", detector=None):
    """Deteta a língua de `q`: heurística PT, depois langdetect."""
    words = set(re.findall(r"[a-zà-ÿ]+", q.lower()))
    if len(words & PT_MARKS) >= 2 or any(c in q for c in "ãõçê"):
        return "pt"
    detect = detector or _langdetect
    if detect is not None:
        try:
            return detect(q)
        except Exception:
            pass
    return "en" if target == "pt" else "pt"


def _argos_translate(q, source, target):
    if _argos is None:
        raise RuntimeError("argostranslate não instalado")
    return _argos.translate(q, source, target)


def translate_text(q, target="pt", translator=None, detector=None):
    """Devolve (texto, source, código HTTP) segundo o contrato da API."""
    source = detect_source(q, target, detector=detector)
    if source == target:
        return q, source, 200
    if source in ("en", "pt"):
        translate = translator or _argos_translate
        return translate(q, source, target), source, 200
    return None, source, 422


class H(BaseHTTPRequestHandler):
    slots = threading.BoundedSemaphore(2)
    # Injetável nos testes; None usa Argos/langdetect reais.
    translator = None
    detector = None

    def log_message(self, *a):
        pass

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path.rstrip("/") in ("/health", ""):
            self._send_json(200, {"status": "ok", "service": "tradutor",
                                  "languages": ["en", "pt"]})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/translate":
            return self._send_json(404, {"error": "not found"})
        if not self.slots.acquire(blocking=False):
            return self._send_json(429, {"error": "busy"})
        try:
            self.connection.settimeout(15)
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 16384:
                return self._send_json(413, {"error": "invalid body size"})
            d = json.loads(self.rfile.read(n) or b"{}")
            q, target = d.get("q", ""), d.get("target", "pt")
            if not isinstance(q, str) or not 0 < len(q) <= 2000 or target not in ("pt", "en"):
                return self._send_json(400, {"error": "invalid q or target"})
            out, source, code = translate_text(
                q, target, translator=self.translator, detector=self.detector)
            self._send_json(code, {"translatedText": out, "source": source})
        except (ValueError, TypeError, AttributeError):
            self._send_json(400, {"error": "invalid request"})
        except Exception:
            self._send_json(500, {"error": "translation failed"})
        finally:
            self.slots.release()


def main():
    port = int(os.environ.get("TRADUTOR_PORT", "8091"))
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()


if __name__ == "__main__":
    main()
