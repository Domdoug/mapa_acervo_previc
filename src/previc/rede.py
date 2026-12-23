"""Acesso à rede: requisições em sequência, com pausa e novas tentativas."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

import requests

AGENTE = "Mozilla/5.0 (coletor de normas; uso pessoal)"
_LIMITE_SEGUNDOS = 60
# Sem isto, o gov.br responde 404 a alguns PDFs que existem.
_ACEITA = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"


class ErroRede(RuntimeError):
    """A fonte não respondeu como esperado.

    `fora_do_ar` é falso quando ela respondeu, mas recusou aquele endereço.
    """

    def __init__(self, mensagem: str, fora_do_ar: bool = True) -> None:
        super().__init__(mensagem)
        self.fora_do_ar = fora_do_ar


class Cliente:
    """Único ponto do programa que acessa a internet."""

    def __init__(
        self,
        pausa: float = 0.5,
        tentativas: int = 3,
        sessao: requests.Session | None = None,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._pausa = pausa
        self._tentativas = tentativas
        self._sessao = sessao or requests.Session()
        self._sessao.headers["User-Agent"] = AGENTE
        self._dormir = dormir
        self._usado = False

    def _pedir[T](
        self,
        url: str,
        params: Mapping[str, str],
        ler: Callable[[requests.Response], T],
        aceita: str = "",
    ) -> T:
        motivo = ""
        for tentativa in range(self._tentativas):
            if self._usado:
                self._dormir(self._pausa * 4**tentativa)
            self._usado = True
            try:
                resposta = self._sessao.get(
                    url,
                    params=dict(params),
                    headers={"Accept": aceita} if aceita else {},
                    timeout=_LIMITE_SEGUNDOS,
                )
            except requests.RequestException as erro:
                motivo = f"sem resposta ({type(erro).__name__})"
                continue
            if resposta.status_code == 200:
                try:
                    return ler(resposta)
                except ValueError:
                    motivo = "a resposta não é JSON"
                    continue
            motivo = f"resposta HTTP {resposta.status_code}"
            if resposta.status_code < 500 and resposta.status_code != 429:
                raise ErroRede(f"{url}: {motivo}", fora_do_ar=False)
        raise ErroRede(f"{url}: {motivo}")

    def json(self, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        """Objeto JSON da URL."""

        def ler(resposta: requests.Response) -> dict[str, Any]:
            dados = resposta.json()
            if not isinstance(dados, dict):
                raise ValueError("não é objeto")
            return dados

        return self._pedir(url, params, ler)

    def bytes(self, url: str) -> bytes:
        """Conteúdo bruto da URL."""
        return self._pedir(url, {}, lambda resposta: resposta.content, _ACEITA)
