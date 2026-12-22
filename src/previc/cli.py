"""Linha de comando do acervo."""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Sequence
from pathlib import Path

from previc import busca_normas
from previc.catalogo import (
    ErroCatalogo,
    aplicar_correcoes,
    gravar_atos,
    ler_atos,
    mesclar,
)
from previc.modelo import BUSCA_NORMAS
from previc.rede import Cliente, ErroRede

OK, PENDENCIAS, ERRO = 0, 1, 2

ATOS = Path("catalogo/atos.jsonl")
CORRECOES = Path("catalogo/correcoes.toml")


def _saida_utf8() -> None:
    """Evita falha com acentos quando o Windows usa cp1252."""
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):
            fluxo.reconfigure(encoding="utf-8", errors="replace")


def catalogar(raiz: Path, cliente: Cliente) -> int:
    """Atualiza o catálogo com o que as fontes informam."""
    antigos = ler_atos(raiz / ATOS)
    novos = aplicar_correcoes(busca_normas.coletar(cliente), raiz / CORRECOES)
    atos, m = mesclar(antigos, novos, BUSCA_NORMAS)
    gravar_atos(raiz / ATOS, atos)
    print(
        f"Busca-Normas: {len(novos)} atos; {len(m.incluidos)} incluídos, "
        f"{len(m.alterados)} alterados, {len(m.ausentes)} ausentes"
    )
    return OK


def _analisador() -> argparse.ArgumentParser:
    analisador = argparse.ArgumentParser(
        prog="previc", description="Acervo local de normativos da previdência."
    )
    analisador.add_argument(
        "--raiz", type=Path, default=Path(), help="pasta do acervo (padrão: a atual)"
    )
    comandos = analisador.add_subparsers(dest="comando", metavar="comando")
    cat = comandos.add_parser("catalogar", help="atualiza o catálogo de atos")
    cat.add_argument("--origem", choices=[BUSCA_NORMAS], default="")
    return analisador


def main(argv: Sequence[str] | None = None, cliente: Cliente | None = None) -> int:
    """Devolve 0 (certo), 1 (há pendências) ou 2 (erro)."""
    _saida_utf8()
    analisador = _analisador()
    args = analisador.parse_args(argv)
    if not args.comando:
        analisador.print_help()
        return OK
    try:
        return catalogar(args.raiz, cliente or Cliente())
    except (ErroCatalogo, ErroRede, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return ERRO
