"""Acesso HTTP às fontes públicas."""
import codecs
import gzip
import io
import json
import re
import urllib.request

from .config import USER_AGENT
from .resilience import observe_http

_HEX = set("0123456789abcdefABCDEF")
_SIMPLE_ESCAPES = set('"\\/bfnrt')


def _sanitize_invalid_escapes(text):
    """Escapa backslashes inválidos dentro de strings JSON.

    Algumas fontes (GDELT incluído) devolvem JSON com escapes que a
    gramática não aceita, ex. ``\\'`` ou ``\\x`` em títulos, e o parser
    rebenta com "Invalid \\escape". Aqui, dentro de strings, um
    backslash que não inicie um escape válido passa a literal (``\\\\``),
    preservando o conteúdo. Escapes válidos ficam intactos.
    """
    out = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if not in_string:
            out.append(ch)
            if ch == '"':
                in_string = True
            i += 1
            continue
        if ch == '"':
            out.append(ch)
            in_string = False
            i += 1
        elif ch == "\\":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt in _SIMPLE_ESCAPES:
                out.append(text[i:i + 2])
                i += 2
            elif nxt == "u" and i + 6 <= n and all(c in _HEX for c in text[i + 2:i + 6]):
                out.append(text[i:i + 6])
                i += 6
            else:
                out.append("\\\\")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_json(text):
    """json.loads tolerante a escapes inválidos e controlos crus.

    Primeiro tenta o parse normal (strict=False aceita caracteres de
    controlo crus dentro de strings, outra falha comum das fontes);
    se rebentar, sanitiza escapes inválidos e tenta outra vez. Se
    mesmo assim falhar, levanta JSONDecodeError como antes.
    """
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        return json.loads(_sanitize_invalid_escapes(text), strict=False)


_TECHNICAL = re.compile(
    r"Invalid \\escape|Expecting |line \d+ column \d+|Traceback|"
    r"HTTP Error|URLError|timed out|Timeout|Connection|Name or service|"
    r"\[Errno|JSONDecodeError|UnicodeDecodeError", re.I)


def friendly_error(message):
    """Erro de fonte sem detalhe técnico cru, para o footer.

    Mantém o nome da fonte e troca o detalhe do parser/rede por uma
    frase curta. Mensagens já legíveis ficam como estão.
    """
    text = str(message)
    if not _TECHNICAL.search(text):
        return text
    source = text.split(":", 1)[0].strip() or "Fonte"
    return f"{source}: resposta inválida ou indisponível"


MAX_RESPONSE_BYTES = 16 * 1024 * 1024


def _decode_response(data, headers):
    """Decode an HTTP body, including unsolicited gzip (UN News RSS).

    Some origins return ``Content-Encoding: gzip`` even when the client did
    not advertise it.  Passing those bytes to XML/JSON parsers made a valid
    feed look like ``invalid_response``.  Both compressed and decompressed
    bodies keep the same hard limit, so a small gzip bomb cannot expand
    without bound.  Unsupported encodings remain an honest invalid response.
    """
    encoding = (headers.get("Content-Encoding") or "").strip().lower()
    if encoding in ("gzip", "x-gzip") or data[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                data = stream.read(MAX_RESPONSE_BYTES + 1)
        except (OSError, EOFError) as exc:
            raise ValueError("resposta gzip inválida") from exc
    elif encoding not in ("", "identity"):
        raise ValueError(f"content-encoding não suportado: {encoding}")
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("resposta excede limite de 16 MiB")
    charset = "utf-8"
    get_charset = getattr(headers, "get_content_charset", None)
    if get_charset:
        charset = get_charset() or charset
    try:
        codecs.lookup(charset)
    except (LookupError, TypeError):
        charset = "utf-8"
    return data.decode(charset, "replace")


def _fetch(url, timeout=25, ua=None):
    req = urllib.request.Request(url, headers={
        "User-Agent": ua or USER_AGENT,
        "Accept-Encoding": "gzip",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise ValueError("resposta excede limite de 16 MiB")
        return _decode_response(data, r.headers)


def fetch(url, timeout=25, ua=None):
    with observe_http(url) as operation:
        return operation.payload(_fetch(url, timeout, ua))


def fetch_json(url, timeout=25, ua=None):
    with observe_http(url) as operation:
        return operation.payload(parse_json(_fetch(url, timeout, ua)))
