"""Dublês da rede: nenhum teste acessa a internet."""

import json
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

import requests

from previc.rede import Cliente, ErroRede

DADOS = Path(__file__).parent / "dados"


class SessaoFalsa(requests.Session):
    """Devolve respostas prontas, em ordem, e guarda o que foi pedido."""

    def __init__(self, respostas: list[bytes | Exception | int]) -> None:
        super().__init__()
        self.respostas = respostas
        self.pedidos: list[str] = []
        self.opcoes: list[dict[str, Any]] = []

    def get(self, url: Any, **opcoes: Any) -> requests.Response:
        self.pedidos.append(str(url))
        self.opcoes.append(opcoes)
        proxima = self.respostas.pop(0)
        if isinstance(proxima, Exception):
            raise proxima
        resposta = requests.Response()
        resposta.status_code = proxima if isinstance(proxima, int) else 200
        resposta._content = b"" if isinstance(proxima, int) else proxima
        return resposta


class ClienteFalso(Cliente):
    """Responde por URL; URL desconhecida equivale a portal fora do ar."""

    def __init__(
        self,
        arquivos: Mapping[str, bytes] | None = None,
        busca_normas: Mapping[str, Any] | None = None,
        inexistentes: Collection[str] = (),
    ) -> None:
        super().__init__(pausa=0, dormir=lambda _: None)
        self.arquivos = dict(arquivos or {})
        self.busca_normas = busca_normas
        self.inexistentes = inexistentes
        self.pedidos: list[str] = []

    def json(self, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        self.pedidos.append(f"{url}?page={params.get('page')}")
        if url in self.arquivos:
            return dict(json.loads(self.arquivos[url].decode("utf-8-sig")))
        if self.busca_normas is None:
            raise ErroRede(f"{url}: sem resposta")
        return dict(self.busca_normas)

    def bytes(self, url: str) -> bytes:
        self.pedidos.append(url)
        if url in self.inexistentes:
            raise ErroRede(f"{url}: resposta HTTP 404", fora_do_ar=False)
        if url not in self.arquivos:
            raise ErroRede(f"{url}: sem resposta")
        return self.arquivos[url]


def resposta_busca_normas() -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(
        (DADOS / "busca_normas.json").read_text(encoding="utf-8")
    )
    return dados
