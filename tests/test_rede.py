import pytest
import requests

from falsos import SessaoFalsa
from previc.rede import AGENTE, Cliente, ErroRede

URL = "https://exemplo.test/x"


def _cliente(*respostas: bytes | Exception | int) -> tuple[Cliente, SessaoFalsa]:
    sessao = SessaoFalsa(list(respostas))
    return Cliente(sessao=sessao, dormir=lambda _: None), sessao


def test_repete_em_erro_transitorio() -> None:
    cliente, sessao = _cliente(requests.ConnectionError("caiu"), 503, b"ok")
    assert cliente.bytes(URL) == b"ok"
    assert len(sessao.pedidos) == 3


def test_desiste_apos_tres_tentativas() -> None:
    cliente, sessao = _cliente(503, 503, 503)
    with pytest.raises(ErroRede, match="503"):
        cliente.bytes(URL)
    assert len(sessao.pedidos) == 3


def test_nao_repete_quando_o_arquivo_nao_existe() -> None:
    cliente, sessao = _cliente(404)
    with pytest.raises(ErroRede, match="404"):
        cliente.bytes(URL)
    assert len(sessao.pedidos) == 1


def test_html_no_lugar_de_json_vira_erro_de_rede() -> None:
    cliente, sessao = _cliente(b"<html>", b"<html>", b"<html>")
    with pytest.raises(ErroRede, match="JSON"):
        cliente.json(URL, {})
    assert len(sessao.pedidos) == 3


def test_pausa_entre_requisicoes_mas_nao_antes_da_primeira() -> None:
    pausas: list[float] = []
    cliente = Cliente(pausa=0.5, sessao=SessaoFalsa([b"a", b"b"]), dormir=pausas.append)
    cliente.bytes(URL)
    assert pausas == []
    cliente.bytes(URL)
    assert pausas == [0.5]


def test_identificacao_generica() -> None:
    _, sessao = _cliente()
    assert sessao.headers["User-Agent"] == AGENTE
    assert "@" not in AGENTE
