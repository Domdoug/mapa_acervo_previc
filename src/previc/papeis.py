"""Escolha do texto principal entre os documentos de um ato."""

from __future__ import annotations

import re
from dataclasses import replace

from previc.modelo import Ato, Documento, Papel
from previc.texto import numero_do_titulo, sem_acento

_ESPECIE = re.compile(
    r"(?:resolucao|res\.|portaria|instrucao|decreto|lei|recomendacao|edital|oficio)\b"
)
# Aceita os erros de digitação do portal: "Retifcação", "RETFICAÇÃO".
_RETIFICACAO = re.compile(r"(?:\d+a\s+)?ret\w*f\w*c(?:ao|oes|ando)\b|correcao\b")
_ANEXO = re.compile(r"(?:anexo|lista)\b")
_APOIO = re.compile(
    r"(?:alteracoes d|art\.|nota\b|parecer|air\b|despacho|quadro|convalidacao)"
    r"|.*\banulada\b"
)
# Do texto preferido para o menos preferido; a descrição vazia é o original.
_TEXTOS = (
    re.compile(r".*consolidada"),
    re.compile(r".*compilada"),
    re.compile(r"com alteracoes"),
    re.compile(r".*(?:republicada|retificada)"),
    re.compile(r"$|publicacao original|.*valida\b|" + _ESPECIE.pattern),
)


def _classificar(ato: Ato, doc: Documento) -> tuple[Papel, int]:
    """Papel do documento e, se for texto do ato, sua ordem de preferência."""
    descricao = sem_acento(doc.descricao).strip()
    if _RETIFICACAO.match(descricao):
        return "retificacao", 0
    if _ANEXO.match(descricao):
        return "anexo", 0
    if _APOIO.match(descricao):
        return "apoio", 0
    if _ESPECIE.match(descricao):
        numero = numero_do_titulo(doc.descricao)
        if numero and ato.numero and numero != ato.numero:
            return "apoio", 0
    for ordem, padrao in enumerate(_TEXTOS):
        if padrao.match(descricao):
            return "versao", ordem
    return "apoio", 0


def _escolher(ato: Ato, classes: list[tuple[Papel, int]]) -> int:
    textos = [
        (ordem, i) for i, (papel, ordem) in enumerate(classes) if papel == "versao"
    ]
    if textos:
        return min(textos)[1]
    # O portal às vezes publica o ato com o número errado e depois o retifica.
    for i, (papel, _) in enumerate(classes):
        descricao = sem_acento(ato.documentos[i].descricao)
        if papel == "apoio" and not _APOIO.match(descricao):
            return i
    return 0


def definir_papeis(ato: Ato) -> Ato:
    """Atribui o papel de cada documento, com um único principal."""
    if not ato.documentos:
        return ato
    classes = [_classificar(ato, d) for d in ato.documentos]
    principal = _escolher(ato, classes)
    return replace(
        ato,
        documentos=tuple(
            replace(d, papel="principal" if i == principal else classes[i][0])
            for i, d in enumerate(ato.documentos)
        ),
    )
