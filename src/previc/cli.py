"""Linha de comando do acervo."""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path

from previc import busca_normas
from previc.baixar import baixar
from previc.catalogo import (
    ErroCatalogo,
    aplicar_correcoes,
    filtrar,
    gravar_atos,
    gravar_falhas,
    ler_atos,
    ler_falhas,
    mesclar,
)
from previc.modelo import BUSCA_NORMAS, COMPLEMENTAR, Ato, Falha, Filtro
from previc.rede import Cliente, ErroRede

OK, PENDENCIAS, ERRO = 0, 1, 2

ATOS = Path("catalogo/atos.jsonl")
CORRECOES = Path("catalogo/correcoes.toml")
FALHAS = Path("catalogo/falhas.jsonl")
_SALVAR_A_CADA = 25


class ErroUso(ValueError):
    """O pedido não pode ser atendido; a mensagem diz o que fazer."""


def _saida_utf8() -> None:
    """Evita falha com acentos quando o Windows usa cp1252."""
    for fluxo in (sys.stdout, sys.stderr):
        if isinstance(fluxo, io.TextIOWrapper):
            fluxo.reconfigure(encoding="utf-8", errors="replace")


def _hoje() -> date:
    return datetime.now().astimezone().date()


def _ler_catalogo(raiz: Path) -> tuple[Ato, ...]:
    atos = ler_atos(raiz / ATOS)
    if not atos:
        raise ErroUso("O catálogo está vazio. Rode antes: previc catalogar")
    return atos


def _escolher(raiz: Path, filtro: Filtro) -> tuple[Ato, ...]:
    escolhidos = filtrar(_ler_catalogo(raiz), filtro)
    if not escolhidos:
        raise ErroUso("Nenhum ato do catálogo atende ao filtro.")
    return escolhidos


def _trocar_falhas(
    raiz: Path, etapa: str, ids: Iterable[str], novas: Iterable[Falha]
) -> None:
    """Substitui as pendências da etapa só para os atos tratados."""
    tratados = set(ids)
    mantidas = [
        f
        for f in ler_falhas(raiz / FALHAS)
        if f.etapa != etapa or f.ato_id not in tratados
    ]
    gravar_falhas(raiz / FALHAS, [*mantidas, *novas])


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


def executar_download(
    raiz: Path, cliente: Cliente, escolhidos: Sequence[Ato], conferir: bool
) -> int:
    """Baixa os atos escolhidos e grava o progresso no catálogo."""
    por_id = {a.id: a for a in _ler_catalogo(raiz)}
    feitos = baixados = prontos = 0

    def salvar(ato: Ato) -> None:
        nonlocal feitos, baixados, prontos
        antes = {d.id: d for d in por_id[ato.id].documentos}
        for doc in ato.documentos:
            baixados += bool(doc.sha256) and doc != antes[doc.id]
            prontos += bool(doc.sha256) and doc == antes[doc.id]
        por_id[ato.id] = ato
        feitos += 1
        if feitos % _SALVAR_A_CADA == 0:
            gravar_atos(raiz / ATOS, por_id.values())
            print(f"  {feitos} de {len(escolhidos)} atos", flush=True)

    try:
        _, falhas = baixar(cliente, raiz, escolhidos, _hoje(), conferir, salvar)
    finally:
        gravar_atos(raiz / ATOS, por_id.values())
    _trocar_falhas(raiz, "baixar", (a.id for a in escolhidos), falhas)
    print(
        f"Download: {baixados} PDFs baixados, {prontos} já baixados, "
        f"{len(falhas)} pendências"
    )
    return PENDENCIAS if falhas else OK


def _analisador() -> argparse.ArgumentParser:
    recorte = argparse.ArgumentParser(add_help=False)
    recorte.add_argument("--tipo", default="", help='exemplo: "Resolução CNPC"')
    recorte.add_argument("--ano", type=int)
    recorte.add_argument("--numero", default="", help="com ou sem ponto")
    recorte.add_argument("--origem", choices=[BUSCA_NORMAS, COMPLEMENTAR], default="")

    analisador = argparse.ArgumentParser(
        prog="previc", description="Acervo local de normativos da previdência."
    )
    analisador.add_argument(
        "--raiz", type=Path, default=Path(), help="pasta do acervo (padrão: a atual)"
    )
    comandos = analisador.add_subparsers(dest="comando", metavar="comando")
    cat = comandos.add_parser("catalogar", help="atualiza o catálogo de atos")
    cat.add_argument("--origem", choices=[BUSCA_NORMAS], default="")
    bai = comandos.add_parser(
        "baixar", parents=[recorte], help="baixa os PDFs que faltam"
    )
    bai.add_argument(
        "--conferir-arquivos",
        action="store_true",
        help="baixa de novo e compara com o que já existe",
    )
    return analisador


def _filtro(args: argparse.Namespace) -> Filtro:
    return Filtro(args.tipo, args.ano, args.numero, args.origem)


def _executar(args: argparse.Namespace, cliente: Cliente) -> int:
    if args.comando == "catalogar":
        return catalogar(args.raiz, cliente)
    escolhidos = _escolher(args.raiz, _filtro(args))
    return executar_download(args.raiz, cliente, escolhidos, args.conferir_arquivos)


def main(argv: Sequence[str] | None = None, cliente: Cliente | None = None) -> int:
    """Devolve 0 (certo), 1 (há pendências) ou 2 (erro)."""
    _saida_utf8()
    analisador = _analisador()
    args = analisador.parse_args(argv)
    if not args.comando:
        analisador.print_help()
        return OK
    try:
        return _executar(args, cliente or Cliente())
    except (ErroCatalogo, ErroRede, ErroUso, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return ERRO
    except KeyboardInterrupt:
        print("Interrompido; o que já foi feito está salvo.", file=sys.stderr)
        return ERRO
