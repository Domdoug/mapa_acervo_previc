"""Normas do CMN e do Banco Central, lidas da página oficial.

O Banco Central publica o texto como página, sem PDF. O acervo guarda essa
página e a converte com as mesmas regras dos PDFs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from lxml import etree, html

from previc.modelo import COMPLEMENTAR, Ato, Documento, Relacao, Situacao
from previc.pdf import Linha, Pagina, Trecho, contar_letras
from previc.texto import MESES, slug

_SITE = "https://www.bcb.gov.br"
API = f"{_SITE}/api/conteudo/app/normativos/exibenormativo"
_ENTRE_PARAGRAFOS = 50.0
# Sem programas nem acesso à internet ao abrir o arquivo guardado.
_MODELO = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" \
content="default-src 'none'; style-src 'unsafe-inline'">
</head>
<body>
{}
</body>
</html>
"""


class ErroBancoCentral(ValueError):
    """Resposta do Banco Central sem a norma pedida."""


def pagina_da_norma(tipo: str, numero: str) -> str:
    """Endereço da norma para leitura no navegador."""
    return (
        f"{_SITE}/estabilidadefinanceira/exibenormativo"
        f"?tipo={quote(tipo)}&numero={quote(numero)}"
    )


def _ficha(dados: Mapping[str, Any], norma: str) -> dict[str, Any]:
    conteudo = dados.get("conteudo")
    ficha = conteudo[0] if isinstance(conteudo, list) and conteudo else {}
    if not ficha.get("Texto") or not ficha.get("DataTexto"):
        raise ErroBancoCentral(f"{norma}: o Banco Central não trouxe a norma")
    return dict(ficha)


def _relacoes(atualizacoes: str) -> tuple[Relacao, ...]:
    """Atos que alteraram ou revogaram a norma."""
    itens = [i.strip(" .;\n") for i in atualizacoes.split(";#")]
    return tuple(
        Relacao(
            tipo="revogada" if "revogação total" in item.lower() else "alterada",
            direcao=1,
            alvo_id="",
            alvo_titulo=item,
        )
        for item in itens
        if item
    )


def ato_da_norma(dados: Mapping[str, Any], tipo: str, numero: str) -> Ato:
    """Ato do catálogo a partir da resposta do Banco Central."""
    ficha = _ficha(dados, f"{tipo} {numero}")
    # `Data` está em UTC e pode cair no dia seguinte.
    try:
        momento = datetime.strptime(ficha["DataTexto"][:10], "%d/%m/%Y")  # noqa: DTZ007
    except ValueError as erro:
        raise ErroBancoCentral(
            f"{tipo} {numero}: data inesperada, {ficha['DataTexto']}"
        ) from erro
    dia = momento.date()
    mes = MESES[dia.month - 1].replace("marco", "março")
    exibido = f"{int(numero):,}".replace(",", ".")
    titulo = f"{tipo} nº {exibido}, de {dia.day} de {mes} de {dia.year}"
    relacoes = _relacoes(ficha.get("Atualizacoes") or "")
    situacao: Situacao = "alterado" if relacoes else "vigente"
    if ficha.get("Revogado"):
        situacao = "revogado"
    versao = int(ficha.get("VersaoNormativo") or 1)
    return Ato(
        id=slug(titulo),
        origem=COMPLEMENTAR,
        tipo=tipo,
        orgao="CMN" if tipo.endswith("CMN") else "Banco Central",
        numero=numero,
        titulo=titulo,
        ementa=" ".join(str(ficha.get("Assunto") or "").split()),
        data=dia.isoformat(),
        data_publicacao="",
        ano=dia.year,
        situacao=situacao,
        url=pagina_da_norma(tipo, numero),
        relacoes=relacoes,
        documentos=(
            Documento(
                id="pagina",
                descricao=f"texto do site do Banco Central, versão {versao}",
                arquivo=f"{slug(titulo)}.html",
                # O trecho após # não vai ao site; faz baixar cada versão nova.
                url=f"{API}?p1={quote(tipo)}&p2={quote(numero)}#versao-{versao}",
            ),
        ),
    )


def montar_pagina(texto: str) -> bytes:
    """Página simples e segura com o texto do ato em HTML."""
    return _MODELO.format(texto).encode("utf-8")


def pagina_para_guardar(resposta: bytes) -> bytes:
    """Página HTML com o texto oficial contido na resposta."""
    try:
        dados = json.loads(resposta.decode("utf-8-sig"))
    except ValueError as erro:
        raise ErroBancoCentral("resposta inesperada do Banco Central") from erro
    texto = _ficha(dados, "resposta")["Texto"].replace("\r\n", "\n").strip()
    return montar_pagina(texto)


def _risca(no: html.HtmlElement) -> bool:
    return no.tag == "del" or "line-through" in str(no.get("style") or "").lower()


def _trechos(no: html.HtmlElement, riscado: bool = False) -> Iterator[Trecho]:
    if not isinstance(no.tag, str):
        return
    riscado = riscado or _risca(no)
    yield Trecho(" " if no.tag == "br" else no.text or "", riscado)
    for filho in no:
        yield from _trechos(filho, riscado)
        yield Trecho(filho.tail or "", riscado)


def ler_pagina(caminho: Path) -> tuple[Pagina, ...]:
    """Página guardada, no formato usado para os PDFs: uma linha por parágrafo.

    `letras` conta o texto inteiro. Assim, a conversão acusa o que estiver fora
    de parágrafos, como tabelas.
    """
    # O leitor de HTML fecha <s> antes de <p> e perderia o risco; <del>, não.
    bruto = re.sub(
        rb"<(/?)(?:s|strike)(?=[\s>])",
        rb"<\1del",
        caminho.read_bytes(),
        flags=re.IGNORECASE,
    )
    documento = html.fromstring(bruto)
    corpo = documento.find("body")
    if corpo is None:
        raise ErroBancoCentral("página guardada sem texto")
    etree.strip_elements(corpo, "title", "style", "script", with_tail=False)
    trechos = [
        tuple(t for t in _trechos(p, any(map(_risca, p.iterancestors()))) if t.texto)
        for p in corpo.iter("p")
    ]
    cheios = [t for t in trechos if "".join(x.texto for x in t).strip()]
    altura = 4 * _ENTRE_PARAGRAFOS * (len(cheios) + 1)
    linhas = tuple(
        Linha(t, x=0, y=altura / 4 + i * _ENTRE_PARAGRAFOS, pagina=1)
        for i, t in enumerate(cheios)
    )
    letras = contar_letras("".join(str(t) for t in corpo.itertext()))
    return (Pagina(1, linhas, sem_texto=not letras, letras=letras, altura=altura),)
