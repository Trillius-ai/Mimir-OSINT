"""Circuit breaker/backoff/espaçamento do cliente GDELT DOC (sem rede)."""
import urllib.error

from osint_mundo.gdelt import BASE_PAUSE, MAX_PAUSE, MIN_GAP, GdeltDoc


class Clock:
    def __init__(self):
        self.t = 1_000_000.0
        self.slept = []

    def time(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def http_error(code, retry_after=None):
    headers = {"Retry-After": str(retry_after)} if retry_after else {}
    return urllib.error.HTTPError("u", code, "x", headers, None)


def make(fetch, meta=None):
    clock = Clock()
    client = GdeltDoc(meta if meta is not None else {}, fetch=fetch,
                      clock=clock.time, sleep=clock.sleep,
                      jitter=lambda a, b: 0)
    return client, clock


def test_sucesso_limpa_estado():
    meta = {"failures": 3, "blocked_until": 0}
    client, _ = make(lambda url, timeout=40: {"articles": []}, meta)
    assert client.get("u") == {"articles": []}
    assert meta["failures"] == 0 and meta["last_ok"]


def test_429_abre_breaker_e_nao_toca_rede():
    calls = []

    def fetch(url, timeout=40):
        calls.append(url)
        raise http_error(429)

    client, clock = make(fetch)
    assert client.get("u") is None
    assert client.blocked()
    assert client.meta["blocked_until"] == clock.t + BASE_PAUSE
    # durante a pausa: zero pedidos novos
    assert client.get("u") is None and len(calls) == 1
    assert client.status()["state"] == "limitado"


def test_backoff_exponencial_com_teto():
    client, clock = make(lambda url, timeout=40: (_ for _ in ()).throw(http_error(429)))
    pauses = []
    for _ in range(6):
        client.get("u")
        pauses.append(client.meta["blocked_until"] - clock.t)
        clock.t = client.meta["blocked_until"] + 1  # espera a pausa passar
    assert pauses[0] == BASE_PAUSE
    assert pauses[1] == BASE_PAUSE * 2
    assert pauses[-1] == MAX_PAUSE


def test_retry_after_respeitado():
    def fetch(url, timeout=40):
        raise http_error(429, retry_after=90000)

    client, clock = make(fetch)
    client.get("u")
    assert client.meta["blocked_until"] - clock.t == 90000


def test_espacamento_minimo_entre_pedidos():
    client, clock = make(lambda url, timeout=40: {"ok": 1})
    client.get("u1")
    clock.t += 2  # só passaram 2 s
    client.get("u2")
    assert clock.slept == [MIN_GAP - 2]


def test_breaker_persiste_no_meta():
    meta = {}
    client, clock = make(lambda url, timeout=40: (_ for _ in ()).throw(http_error(503)), meta)
    client.get("u")
    # novo processo/cliente com o mesmo meta persistido continua bloqueado
    outro, _ = make(lambda url, timeout=40: {"ok": 1}, meta)
    outro._clock = clock.time
    assert outro.blocked() and outro.get("u") is None


def test_json_malformado_abre_breaker_sem_rotular_429():
    import json as _json

    def fetch(url, timeout=40):
        raise _json.JSONDecodeError("Invalid \\escape", "doc", 9758)

    client, _ = make(fetch)
    assert client.get("u") is None
    assert client.blocked()  # malformado espera, mas não é 429
    assert client.meta.get("last_error") == "invalid_response"
    assert client.status()["state"] == "indisponível"


def test_pausa_persistida_nao_encurtada():
    # Estado persistido da versão com teto 24 h: bloqueado +28 h.
    clock = Clock()
    meta = {"failures": 5, "blocked_until": clock.t + 28 * 3600}
    client = GdeltDoc(meta, fetch=lambda url, timeout=40: {"ok": 1},
                      clock=clock.time, sleep=clock.sleep,
                      jitter=lambda a, b: 0)
    assert meta["blocked_until"] == clock.t + 28 * 3600
    assert client.blocked()
