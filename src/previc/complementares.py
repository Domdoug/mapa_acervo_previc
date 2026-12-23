"""Atos do Ministério da Previdência que não estão no Busca-Normas."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import unquote, urljoin, urlsplit

from lxml import etree, html

from previc.banco_central import (
    API,
    ErroBancoCentral,
    ato_da_norma,
    pagina_da_norma,
)
from previc.modelo import COMPLEMENTAR, Ato, Documento, Falha
from previc.rede import Cliente
from previc.texto import (
    ano_do_titulo,
    data_do_titulo,
    numero_do_titulo,
    sem_acento,
    slug,
)

_AREAS = ('//*[@id="content-core"]', '//*[@id="content"]')
_ESPECIES: tuple[Especie, ...] = ("pagina", "ato", "banco_central")
_CAMPOS = {"url", "tipo", "orgao", "titulo", "filtro", "ignorar"}

type Especie = Literal["pagina", "ato", "banco_central"]


class ErroComplementares(ValueError):
    """Lista de fontes inválida ou página com formato inesperado."""


@dataclass(frozen=True)
class Entrada:
    """Uma página com links, um ato avulso ou uma norma do Banco Central.

    `filtro` escolhe os links pelo texto, `ignorar` dispensa os que não interessam
    e `titulo` substitui esse texto.
    """

    especie: Especie
    url: str
    tipo: str
    orgao: str
    titulo: str = ""
    filtro: str = ""
    ignorar: str = ""
    numero: str = ""


def _do_banco_central(valores: Mapping[str, Any]) -> Entrada:
    tipo = str(valores.get("tipo", "")).strip()
    numero = str(valores.get("numero", "")).replace(".", "").strip()
    if not tipo or not numero.isdecimal() or set(valores) - {"tipo", "numero"}:
        raise ErroComplementares(
            f"[[banco_central]] {tipo} {numero}: informe só tipo e numero"
        )
    url = pagina_da_norma(tipo, numero)
    return Entrada("banco_central", url, tipo, orgao="", numero=numero)


def _entrada(especie: Especie, valores: Mapping[str, Any]) -> Entrada:
    if especie == "banco_central":
        return _do_banco_central(valores)
    onde = f"[[{especie}]] {valores.get('url', '')}".strip()
    desconhecidos = set(valores) - _CAMPOS
    if desconhecidos:
        raise ErroComplementares(f"{onde}: campo desconhecido {sorted(desconhecidos)}")
    exigidos = ["url", "tipo", "orgao"] + (["titulo"] if especie == "ato" else [])
    for campo in exigidos:
        if not str(valores.get(campo, "")).strip():
            raise ErroComplementares(f"{onde}: falta o campo {campo}")
    if not str(valores["url"]).startswith("https://"):
        raise ErroComplementares(f"{onde}: o endereço deve começar com https://")
    return Entrada(especie, **{k: str(v) for k, v in valores.items()})


def ler_entradas(caminho: Path) -> tuple[Entrada, ...]:
    """Lê a lista de fontes; lista vazia é erro, para não ocultar atos."""
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as erro:
        raise ErroComplementares(f"{caminho.name}: {erro}") from erro
    entradas = tuple(
        _entrada(especie, valores)
        for especie in _ESPECIES
        for valores in dados.get(especie, [])
    )
    if not entradas:
        raise ErroComplementares(f"{caminho.name}: nenhuma fonte informada")
    return entradas


def _limpo(texto: str) -> str:
    return " ".join(texto.split())


def _texto(no: html.HtmlElement) -> str:
    """Texto do elemento, com espaço no lugar das quebras de linha."""
    partes = []
    for parte in no.iter():
        if parte.tag == "br":
            partes.append(" ")
        if parte.text and isinstance(parte.tag, str):
            partes.append(parte.text)
        if parte is not no and parte.tail:
            partes.append(parte.tail)
    return _limpo("".join(partes))


def _ementa(ancora: html.HtmlElement, titulo: str) -> str:
    """Texto do item da lista que acompanha o link."""
    itens = ancora.xpath("ancestor::li")
    if not itens:
        return ""
    return _texto(itens[-1]).replace(titulo, "", 1).strip(" .;-–")


def _montar(
    entrada: Entrada, titulo: str, ementa: str, url: str, texto: str = ""
) -> Ato:
    data = data_do_titulo(titulo)
    ano = ano_do_titulo(titulo)
    if ano is None and not entrada.titulo:
        pasta = re.search(r"/((?:19|20)\d{2})/", url)
        ano = int(pasta.group(1)) if pasta else None
    return Ato(
        id=slug(titulo),
        origem=COMPLEMENTAR,
        tipo=entrada.tipo,
        orgao=entrada.orgao,
        numero=numero_do_titulo(titulo),
        titulo=titulo,
        ementa=ementa or texto,
        data=data.isoformat() if data else "",
        data_publicacao="",
        ano=ano or 0,
        situacao="a-confirmar",
        url=entrada.url,
        documentos=(
            Documento(
                id="pdf",
                descricao="",
                arquivo=unquote(urlsplit(url).path.rsplit("/", 1)[-1]),
                url=url,
            ),
        ),
    )


def _sem_repetir(atos: Sequence[Ato]) -> tuple[Ato, ...]:
    """Retira o mesmo endereço repetido e distingue títulos iguais."""
    por_id: dict[str, Ato] = {}
    vistos: set[str] = set()
    for ato in atos:
        url = ato.documentos[0].url
        if url in vistos:
            continue
        vistos.add(url)
        chave, n = ato.id, 1
        while chave in por_id:
            n += 1
            # O final não pode ser cortado depois, no nome do arquivo.
            chave = f"{slug(ato.id, 90)}-{n}"
        por_id[chave] = replace(ato, id=chave)
    return tuple(por_id.values())


def atos_da_pagina(
    pagina: bytes, entrada: Entrada
) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]:
    """Atos dos links da página e pendências dos links não aproveitados."""
    try:
        documento = html.fromstring(pagina)
    except etree.ParserError, ValueError:
        documento = html.fromstring("<html></html>")
    areas: list[html.HtmlElement] = []
    for caminho in _AREAS:
        areas = areas or cast("list[html.HtmlElement]", documento.xpath(caminho))
    ancoras: dict[str, list[html.HtmlElement]] = {}
    for ancora in areas[-1].xpath(".//a[@href]") if areas else ():
        url = urljoin(entrada.url, str(ancora.get("href")).strip())
        ancoras.setdefault(url, []).append(ancora)

    atos, falhas = [], []
    for url, repetidas in ancoras.items():
        if not url.startswith("http"):
            continue
        texto = next((t for t in map(_texto, repetidas) if t), "")
        if entrada.filtro and sem_acento(entrada.filtro) not in sem_acento(texto):
            continue
        if entrada.ignorar and sem_acento(entrada.ignorar) in sem_acento(texto):
            continue
        if not urlsplit(url).path.lower().endswith(".pdf"):
            falhas.append(
                Falha(slug(texto), "", "catalogar", f"não é PDF: {texto} — {url}")
            )
            continue
        titulo = entrada.titulo or texto.rstrip(" .;,")
        if not titulo:
            falhas.append(Falha("", "", "catalogar", f"link sem título: {url}"))
            continue
        ementa = "" if entrada.titulo else _ementa(repetidas[0], texto)
        rotulo = texto if entrada.titulo else ""
        atos.append(_montar(entrada, titulo, ementa, url, rotulo))
    if not atos:
        raise ErroComplementares(
            f"{entrada.url}: nenhum documento encontrado; a página pode ter mudado"
        )
    return _sem_repetir(atos), tuple(falhas)


def coletar(
    cliente: Cliente, entradas: Sequence[Entrada]
) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]:
    """Atos de todas as fontes da lista; falha se alguma não responder."""
    atos: list[Ato] = []
    falhas: list[Falha] = []
    for entrada in entradas:
        if entrada.especie == "ato":
            atos.append(_montar(entrada, entrada.titulo, "", entrada.url))
            continue
        if entrada.especie == "banco_central":
            dados = cliente.json(API, {"p1": entrada.tipo, "p2": entrada.numero})
            try:
                atos.append(ato_da_norma(dados, entrada.tipo, entrada.numero))
            except ErroBancoCentral as erro:
                raise ErroComplementares(str(erro)) from erro
            continue
        novos, pendentes = atos_da_pagina(cliente.bytes(entrada.url), entrada)
        atos.extend(novos)
        falhas.extend(pendentes)
    return _sem_repetir(atos), tuple(falhas)
