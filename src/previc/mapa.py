"""Mapa do acervo: página única que mostra o que há e o que falta."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from previc.catalogo import gravar_texto
from previc.converter import caminho_md
from previc.modelo import Ato, Documento, Falha

type Estado = Literal["convertido", "baixado", "nao-baixado", "pendente"]

ESTADOS: tuple[Estado, ...] = ("convertido", "baixado", "nao-baixado", "pendente")
MAPA = Path("docs/mapa_acervo.html")
_MODELO = Path(__file__).with_name("mapa_modelo.html")


def _principal(ato: Ato) -> Documento | None:
    return next((d for d in ato.documentos if d.papel == "principal"), None)


def _estado(raiz: Path, ato: Ato, com_falha: set[str]) -> Estado:
    if ato.id in com_falha:
        return "pendente"
    doc = _principal(ato)
    if doc is None or not doc.sha256:
        return "nao-baixado"
    return "convertido" if (raiz / caminho_md(ato, doc)).exists() else "baixado"


def estado(raiz: Path, ato: Ato, falhas: Sequence[Falha]) -> Estado:
    """Ponto em que o ato está; pendência prevalece."""
    return _estado(raiz, ato, {f.ato_id for f in falhas})


def _pendencia(ato: Ato, falha: Falha) -> str:
    """Motivo; diz quando falta só um documento que acompanha o ato."""
    doc = next((d for d in ato.documentos if d.id == falha.documento_id), None)
    principal = _principal(ato)
    if doc is None or doc is principal or principal is None or not principal.sha256:
        return falha.motivo
    return (
        "O texto do ato está no acervo; falta só o documento "
        f"“{doc.descricao or doc.arquivo}”: {falha.motivo}"
    )


def dados_do_mapa(
    raiz: Path, atos: Sequence[Ato], falhas: Sequence[Falha]
) -> dict[str, Any]:
    """Conteúdo do mapa, com caminhos relativos à pasta `docs`."""
    por_ato: dict[str, list[Falha]] = {}
    for falha in falhas:
        por_ato.setdefault(falha.ato_id, []).append(falha)
    com_falha = set(por_ato)
    linhas = []
    for ato in atos:
        doc = _principal(ato)
        md = caminho_md(ato, doc) if doc else ""
        pdf = doc.caminho if doc else ""
        linhas.append(
            {
                "id": ato.id,
                "titulo": ato.titulo,
                "ementa": ato.ementa,
                "tipo": ato.tipo,
                "ano": ato.ano,
                "data": ato.data,
                "origem": ato.origem,
                "situacao": ato.situacao,
                "estado": _estado(raiz, ato, com_falha),
                "md": f"../{md}" if md and (raiz / md).exists() else "",
                "pdf": f"../{pdf}" if pdf else "",
                "url": ato.url,
                "ausente": ato.ausente,
                "divergencia": ato.divergencia,
                "pendencias": [_pendencia(ato, f) for f in por_ato.get(ato.id, [])],
            }
        )
    contagem = Counter(x["estado"] for x in linhas)
    conhecidos = {a.id for a in atos}
    return {
        "totais": {e: contagem[e] for e in ESTADOS},
        "atos": linhas,
        "avulsas": [f.motivo for f in falhas if f.ato_id not in conhecidos],
    }


def gerar(raiz: Path, atos: Sequence[Ato], falhas: Sequence[Falha]) -> Path:
    """Grava o mapa e devolve o caminho."""
    dados = json.dumps(
        dados_do_mapa(raiz, atos, falhas), ensure_ascii=False, separators=(",", ":")
    )
    # Impede que um texto do ato encerre o bloco de dados.
    dados = dados.replace("<", "\\u003c")
    modelo = _MODELO.read_text(encoding="utf-8")
    destino = raiz / MAPA
    gravar_texto(destino, modelo.replace("/*DADOS*/", dados))
    return destino
