"""Catálogo de atos e lista de pendências, em arquivos JSONL."""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from previc.modelo import (
    ALTERNATIVO,
    PAPEIS,
    SITUACOES,
    Ato,
    Documento,
    Falha,
    Filtro,
    Relacao,
)
from previc.texto import sem_acento


class ErroCatalogo(ValueError):
    """Catálogo, correção ou coleta inválida."""


@dataclass(frozen=True)
class Mudancas:
    """Identificadores afetados por uma nova coleta."""

    incluidos: tuple[str, ...]
    alterados: tuple[str, ...]
    ausentes: tuple[str, ...]


def gravar_texto(caminho: Path, texto: str) -> bool:
    """Grava por troca de arquivo; devolve False se o conteúdo já era igual."""
    dados = texto.encode("utf-8")
    if caminho.exists() and caminho.read_bytes() == dados:
        return False
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_bytes(dados)
    os.replace(temporario, caminho)  # noqa: PTH105 — ponto único de troca
    return True


def _chave(identificador: str) -> tuple[str, int, str]:
    achado = re.fullmatch(r"(bn)(\d+)", identificador)
    if achado:
        return achado.group(1), int(achado.group(2)), ""
    return "~", 0, identificador


def _linhas(caminho: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    if not caminho.exists():
        return
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    for numero, linha in enumerate(linhas, start=1):
        try:
            yield numero, json.loads(linha)
        except json.JSONDecodeError as erro:
            raise ErroCatalogo(f"{caminho.name}, linha {numero}: {erro}") from erro


def _carregar[T](caminho: Path, montar: Callable[[dict[str, Any]], T]) -> tuple[T, ...]:
    itens = []
    for numero, valores in _linhas(caminho):
        try:
            itens.append(montar(valores))
        except (KeyError, TypeError) as erro:
            raise ErroCatalogo(f"{caminho.name}, linha {numero}: {erro}") from erro
    return tuple(itens)


def _montar_ato(valores: dict[str, Any]) -> Ato:
    documentos = tuple(
        Documento(**{**d, "anteriores": tuple(d.get("anteriores", ()))})
        for d in valores.pop("documentos", ())
    )
    relacoes = tuple(Relacao(**r) for r in valores.pop("relacoes", ()))
    links = tuple(valores.pop("links", ()))
    return Ato(**valores, links=links, relacoes=relacoes, documentos=documentos)


def _jsonl(itens: Iterable[Mapping[str, Any]]) -> str:
    return "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in itens)


def ler_atos(caminho: Path) -> tuple[Ato, ...]:
    """Lê o catálogo; vazio quando o arquivo ainda não existe."""
    return _carregar(caminho, _montar_ato)


def gravar_atos(caminho: Path, atos: Iterable[Ato]) -> None:
    """Grava o catálogo em ordem estável, um ato por linha."""
    ordenados = sorted(atos, key=lambda a: _chave(a.id))
    gravar_texto(caminho, _jsonl(asdict(a) for a in ordenados))


def ler_falhas(caminho: Path) -> tuple[Falha, ...]:
    """Lê as pendências; vazio quando o arquivo ainda não existe."""
    return _carregar(caminho, lambda v: Falha(**v))


def gravar_falhas(caminho: Path, falhas: Iterable[Falha]) -> None:
    """Grava as pendências sem repetição e em ordem estável."""
    ordenadas = sorted(
        set(falhas), key=lambda f: (_chave(f.ato_id), f.etapa, f.documento_id, f.motivo)
    )
    gravar_texto(caminho, _jsonl(asdict(f) for f in ordenadas))


def _com_alternativo(ato: Ato, url: str, descricao: str) -> Ato:
    """Usa outro endereço oficial enquanto o portal não tiver o arquivo."""
    if ato.documentos:
        return ato
    arquivo = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])
    if not arquivo.lower().endswith((".pdf", ".html")):
        arquivo += ".html"
    return replace(ato, documentos=(Documento(ALTERNATIVO, descricao, arquivo, url),))


def _corrigir(ato: Ato, correcao: Mapping[str, Any]) -> Ato:
    campo, valor = correcao.get("campo"), correcao.get("valor")
    if not str(correcao.get("motivo", "")).strip():
        raise ErroCatalogo(f"correção de {ato.id}: informe o motivo")
    if campo == "ano" and isinstance(valor, int):
        return replace(ato, ano=valor)
    if campo == "data" and isinstance(valor, str):
        return replace(ato, data=valor)
    if campo == "situacao" and valor in SITUACOES:
        return replace(ato, situacao=valor)
    if campo == "documento" and str(valor).startswith("https://"):
        return _com_alternativo(ato, str(valor), str(correcao.get("descricao", "")))
    if campo == "dispensar":
        alvo = str(correcao.get("documento", ""))
        dispensado = next((d for d in ato.documentos if d.id == alvo), None)
        if alvo and (dispensado is None or dispensado.papel != "principal"):
            restantes = tuple(d for d in ato.documentos if d.id != alvo)
            return replace(ato, documentos=restantes)
    if campo == "papel" and valor in PAPEIS:
        alvo = str(correcao.get("documento", ""))
        if alvo in {d.id for d in ato.documentos}:
            # Só um documento pode ser o principal.
            rebaixar = valor == "principal"
            documentos = tuple(
                replace(d, papel=valor)
                if d.id == alvo
                else replace(d, papel="versao")
                if rebaixar and d.papel == "principal"
                else d
                for d in ato.documentos
            )
            return replace(ato, documentos=documentos)
    raise ErroCatalogo(f"correção de {ato.id}: campo ou valor inválido ({campo})")


def aplicar_correcoes(atos: Sequence[Ato], caminho: Path) -> tuple[Ato, ...]:
    """Aplica `correcoes.toml`. Correção de ato fora do conjunto é ignorada."""
    if not caminho.exists():
        return tuple(atos)
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as erro:
        raise ErroCatalogo(f"{caminho.name}: {erro}") from erro
    por_id = {a.id: a for a in atos}
    for correcao in dados.get("correcao", []):
        identificador = str(correcao.get("id", ""))
        if identificador in por_id:
            por_id[identificador] = _corrigir(por_id[identificador], correcao)
    return tuple(por_id.values())


def filtrar(atos: Sequence[Ato], filtro: Filtro) -> tuple[Ato, ...]:
    """Atos que atendem a todos os campos preenchidos do filtro."""
    tipo = sem_acento(filtro.tipo).strip()
    numero = filtro.numero.replace(".", "").lstrip("0")
    return tuple(
        a
        for a in atos
        if (not tipo or sem_acento(a.tipo) == tipo)
        and (filtro.ano is None or a.ano == filtro.ano)
        and (not numero or a.numero == numero)
        and (not filtro.origem or a.origem == filtro.origem)
    )


def _com_download(antigo: Ato, novo: Ato) -> Ato:
    anteriores = {d.id: d for d in antigo.documentos}
    documentos = []
    for doc in novo.documentos:
        velho = anteriores.get(doc.id)
        if velho is not None:
            mesma_url = velho.url == doc.url
            doc = replace(
                doc,
                caminho=velho.caminho,
                anteriores=velho.anteriores,
                sha256=velho.sha256 if mesma_url else "",
                bytes=velho.bytes if mesma_url else 0,
                baixado_em=velho.baixado_em if mesma_url else "",
            )
        documentos.append(doc)
    return replace(novo, documentos=tuple(documentos))


def mesclar(
    antigos: Sequence[Ato], novos: Sequence[Ato], origem: str
) -> tuple[tuple[Ato, ...], Mudancas]:
    """Junta uma nova coleta de `origem` ao catálogo, sem perder downloads.

    Ato da mesma origem que não veio na coleta é marcado como ausente, nunca
    retirado.
    """
    por_id = {a.id: a for a in antigos}
    recebidos = {a.id for a in novos}
    incluidos, alterados, ausentes = [], [], []
    for novo in novos:
        antigo = por_id.get(novo.id)
        if antigo is None:
            incluidos.append(novo.id)
            por_id[novo.id] = novo
            continue
        atual = _com_download(antigo, novo)
        if atual != antigo:
            alterados.append(novo.id)
            por_id[novo.id] = atual
    for ato in antigos:
        if ato.origem == origem and ato.id not in recebidos and not ato.ausente:
            ausentes.append(ato.id)
            por_id[ato.id] = replace(ato, ausente=True)
    atos = tuple(sorted(por_id.values(), key=lambda a: _chave(a.id)))
    return atos, Mudancas(tuple(incluidos), tuple(alterados), tuple(ausentes))
