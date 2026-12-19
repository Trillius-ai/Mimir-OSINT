"""Cliente GDELT DOC API com espaçamento, backoff e circuit breaker.

A DOC API limita pedidos por IP (~1/5 s) e pode devolver 429 mesmo com
poucos pedidos quando o IP está assinalado. Sem travão, cada recolha de
30 em 30 min voltava a bater e o 429 aparecia como erro permanente no
footer, mesmo havendo manchetes em cache. Este cliente:

- serializa pedidos com intervalo mínimo de 15 s;
- após 429 (ou 5xx), abre o circuit breaker com backoff exponencial
  (1 h -> 2 h -> 4 h -> teto 6 h, jitter dentro do teto) e respeita
  Retry-After. O teto antigo de 24 h era excessivo: com RSS a cobrir as
  manchetes, o GDELT é enriquecimento e uma pausa de um dia só adiava a
  recuperação (19-12-2026: nova tentativa marcada para +28 h);
- o estado do breaker vive em state["gdelt_doc"] e persiste no cache,
  por isso um reinício do contentor não volta a martelar;
- enquanto bloqueado, devolve None sem tocar na rede: quem chama serve
  os dados stale e mostra a idade, sem erro.
"""
import json
import random
import time
import urllib.error

from .fetch import fetch_json

MIN_GAP = 15.0           # segundos entre pedidos DOC
BASE_PAUSE = 3600        # primeira pausa após 429
MAX_PAUSE = 6 * 3600     # teto do backoff


class GdeltDoc:
    """Um cliente por processo; `meta` é o dict persistido no estado."""

    def __init__(self, meta=None, fetch=None, clock=time.time,
                 sleep=time.sleep, jitter=random.uniform):
        self.meta = meta if meta is not None else {}
        self._fetch = fetch or fetch_json
        self._clock = clock
        self._sleep = sleep
        self._jitter = jitter
        self._last_request = 0.0
        # Pausa legada de versões com teto maior (24 h): encurta para o
        # teto atual a partir de agora, senão o deploy não desbloqueava.
        if self.blocked_until > self._clock() + MAX_PAUSE:
            self.meta["blocked_until"] = self._clock() + MAX_PAUSE

    @property
    def blocked_until(self):
        return self.meta.get("blocked_until") or 0

    def blocked(self):
        return self._clock() < self.blocked_until

    def status(self):
        """Resumo para a UI: ok ou limitado, com hora de retoma."""
        if self.blocked():
            return {"state": "limitado", "retry_at": self.blocked_until,
                    "failures": self.meta.get("failures", 0),
                    "last_ok": self.meta.get("last_ok")}
        return {"state": "ok", "last_ok": self.meta.get("last_ok")}

    def get(self, url, timeout=40):
        """JSON da DOC API, ou None se o breaker estiver aberto/falhar.

        Nunca levanta por 429/5xx/rede: regista a falha, agenda a pausa
        e deixa quem chama servir stale.
        """
        if self.blocked():
            return None
        gap = MIN_GAP - (self._clock() - self._last_request)
        if self._last_request and gap > 0:
            self._sleep(gap)
        self._last_request = self._clock()
        self.meta["last_attempt"] = self._last_request
        try:
            data = self._fetch(url, timeout=timeout)
        except urllib.error.HTTPError as e:
            self._fail(retry_after=_retry_after(e))
            return None
        except json.JSONDecodeError:
            # Resposta malformada não é rate-limit: não abrir o breaker
            # (senão o footer dizia "limitado (429)" sem haver 429).
            # Quem chama serve stale e a próxima recolha tenta outra vez.
            self.meta["last_error"] = "resposta inválida"
            return None
        except Exception:
            self._fail()
            return None
        self.meta.update({"failures": 0, "blocked_until": 0,
                          "last_ok": self._clock()})
        return data

    def _fail(self, retry_after=None):
        failures = (self.meta.get("failures") or 0) + 1
        pause = BASE_PAUSE * 2 ** (failures - 1)
        pause = min(MAX_PAUSE, pause + self._jitter(0, pause * 0.1))
        if retry_after:
            pause = max(pause, retry_after)
        self.meta.update({"failures": failures,
                          "blocked_until": self._clock() + pause})


def _retry_after(err):
    """Segundos do header Retry-After (forma numérica), ou None."""
    try:
        value = err.headers.get("Retry-After") if err.headers else None
        return float(value) if value else None
    except (TypeError, ValueError):
        return None
