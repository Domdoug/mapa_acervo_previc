"""Download dos PDFs, com verificação de integridade."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path

from previc import diario_oficial
from previc.banco_central import ErroBancoCentral, pagina_para_guardar
from previc.diario_oficial import ErroDiarioOficial
from previc.modelo import Ato, Documento, Falha
from previc.rede import Cliente, ErroRede
from previc.texto import nome_documento, slug

_FALHAS_SEGUIDAS = 5


class ErroConteudo(ValueError):
    """O que a fonte enviou não serve como documento."""


_ERROS = (ErroRede, ErroConteudo, ErroBancoCentral, ErroDiarioOficial, OSError)


def pasta(ato: Ato) -> str:
    """Subpasta do ato: tipo e ano."""
    return f"{slug(ato.tipo, 60)}/{ato.ano or 'sem-ano'}"


def caminho_pdf(ato: Ato, doc: Documento) -> str:
    """Caminho do original, relativo à raiz do acervo."""
    extensao = ".html" if doc.arquivo.endswith(".html") else ".pdf"
    return f"fonte/{pasta(ato)}/{nome_documento(ato, doc)}{extensao}"


def _caminho_livre(ato: Ato, doc: Documento) -> str:
    """Caminho que não pertence a outro documento do ato.

    Uma consolidada publicada depois assume o nome do ato; o PDF que já usava
    esse nome precisa continuar onde está.
    """
    caminho = caminho_pdf(ato, doc)
    if caminho in {d.caminho for d in ato.documentos if d.id != doc.id}:
        return caminho_pdf(ato, replace(doc, papel="versao"))
    return caminho


def resumo(dados: bytes) -> str:
    """SHA-256 em hexadecimal."""
    return hashlib.sha256(dados).hexdigest()


def _gravar(destino: Path, dados: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".parcial")
    temporario.write_bytes(dados)
    os.replace(temporario, destino)  # noqa: PTH105 — troca atômica


def baixar_documento(
    cliente: Cliente,
    raiz: Path,
    ato: Ato,
    doc: Documento,
    hoje: date,
    conferir: bool = False,
) -> Documento:
    """Baixa o documento se for preciso e devolve seu registro atualizado.

    Se o conteúdo mudou na origem, ou se outro documento usava o mesmo nome, o
    arquivo anterior é guardado com parte de seu hash no nome. Arquivo local que não confere com o registro é
    considerado corrompido e apenas substituído.
    """
    caminho = doc.caminho or _caminho_livre(ato, doc)
    destino = raiz / caminho
    local = resumo(destino.read_bytes()) if destino.exists() else ""
    integro = bool(local) and local == doc.sha256
    if integro and not conferir:
        return doc
    dados = cliente.bytes(doc.url)
    if caminho.endswith(".html"):
        if doc.url.startswith(diario_oficial.SITE):
            dados = diario_oficial.pagina_para_guardar(dados)
        else:
            dados = pagina_para_guardar(dados)
    elif b"%PDF-" not in dados[:1024]:
        raise ErroConteudo("a resposta não é um PDF")
    novo = resumo(dados)
    if integro and novo == local:
        return doc
    anteriores = doc.anteriores
    if local and local != novo and (integro or not doc.sha256):
        original = Path(caminho)
        guardado = original.with_suffix(f".{local[:8]}{original.suffix}").as_posix()
        _gravar(raiz / guardado, destino.read_bytes())
        if guardado not in anteriores:
            anteriores = (*anteriores, guardado)
    if local != novo:
        _gravar(destino, dados)
    return replace(
        doc,
        caminho=caminho,
        sha256=novo,
        bytes=len(dados),
        baixado_em=hoje.isoformat(),
        anteriores=anteriores,
    )


def baixar(
    cliente: Cliente,
    raiz: Path,
    atos: Sequence[Ato],
    hoje: date,
    conferir: bool = False,
    salvar: Callable[[Ato], None] = lambda _: None,
) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]:
    """Baixa os documentos dos atos; `salvar` recebe cada ato concluído.

    Para depois de várias falhas de rede seguidas, sinal de portal fora do ar.
    Nesse caso, devolve só os atos tratados.
    """
    atualizados, falhas = [], []
    seguidas = 0
    for ato in atos:
        if seguidas >= _FALHAS_SEGUIDAS:
            break
        documentos = []
        if not ato.documentos:
            onde = f"; links: {', '.join(ato.links)}" if ato.links else ""
            falhas.append(Falha(ato.id, "", "baixar", f"sem PDF na fonte{onde}"))
        for doc in ato.documentos:
            try:
                documentos.append(
                    baixar_documento(cliente, raiz, ato, doc, hoje, conferir)
                )
            except _ERROS as erro:
                documentos.append(doc)
                falhas.append(Falha(ato.id, doc.id, "baixar", str(erro)))
                caiu = isinstance(erro, ErroRede) and erro.fora_do_ar
                seguidas = seguidas + 1 if caiu else 0
            else:
                seguidas = 0
        atualizado = replace(ato, documentos=tuple(documentos))
        atualizados.append(atualizado)
        salvar(atualizado)
    return tuple(atualizados), tuple(falhas)
