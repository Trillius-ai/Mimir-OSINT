"""Parser JSON tolerante: escapes inválidos das fontes (ex. GDELT)."""
import json

import pytest

from osint_mundo.fetch import friendly_error, parse_json


def test_escape_invalido_em_titulo():
    # Payload sintético como o do GDELT que rebentava o parser:
    # "Invalid \escape: line 1 column 9759"
    payload = r'{"articles":[{"title":"L\'attaque \x41 continua","url":"https://x.pt"}]}'
    d = parse_json(payload)
    assert d["articles"][0]["title"] == r"L\'attaque \x41 continua"


def test_unicode_incompleto():
    payload = r'{"title":"caf\u00 incompleto"}'
    assert parse_json(payload)["title"] == r"caf\u00 incompleto"


def test_escapes_validos_intactos():
    payload = r'{"title":"linha\noutra \"aspas\" café \\ fim"}'
    assert parse_json(payload)["title"] == 'linha\noutra "aspas" café \\ fim'


def test_controlo_cru_em_string():
    payload = '{"title":"antes\x01depois"}'
    assert parse_json(payload)["title"] == "antes\x01depois"


def test_json_normal_e_invalido_a_serio():
    assert parse_json('{"a":[1,2]}') == {"a": [1, 2]}
    with pytest.raises(json.JSONDecodeError):
        parse_json('{"a": }')


def test_friendly_error_sem_detalhe_tecnico():
    msg = r"GDELT: Invalid \escape: line 1 column 9759 (char 9758)"
    assert friendly_error(msg) == "GDELT: resposta inválida ou indisponível"
    assert friendly_error("USGS: HTTP Error 503") == \
        "USGS: resposta inválida ou indisponível"
    # Mensagens legíveis ficam como estão.
    assert friendly_error("Validação [news]: sem manchetes") == \
        "Validação [news]: sem manchetes"
