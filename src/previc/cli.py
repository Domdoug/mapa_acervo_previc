"""Linha de comando do acervo."""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from previc import busca_normas, complementares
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
from previc.converter import OCR_PENDENTE, caminho_md, converter
from previc.indice import ErroIndice, buscar, indexar
from previc.mapa import gerar
from previc.modelo import (
    BUSCA_NORMAS,
    COMPLEMENTAR,
    SITUACOES,
    Ato,
    Falha,
    Filtro,
)
from previc.ocr import localizar
from previc.rede import Cliente, ErroRede
from previc.texto import sem_acento

OK, PENDENCIAS, ERRO = 0, 1, 2

ATOS = Path("catalogo/atos.jsonl")
CORRECOES = Path("catalogo/correcoes.toml")
FALHAS = Path("catalogo/falhas.jsonl")
FONTES = Path("fontes_complementares.toml")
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


def _avisar_repetidos(atos: Sequence[Ato]) -> None:
    """Avisa sobre ato complementar que o Busca-Normas também tem."""
    do_portal = {
        (sem_acento(a.tipo), a.numero, a.ano)
        for a in atos
        if a.origem == BUSCA_NORMAS and a.numero
    }
    for ato in atos:
        chave = (sem_acento(ato.tipo), ato.numero, ato.ano)
        if ato.origem == COMPLEMENTAR and chave in do_portal:
            print(f"Aviso: {ato.titulo} já está no Busca-Normas", file=sys.stderr)


def catalogar(raiz: Path, cliente: Cliente, origem: str = "") -> tuple[int, set[str]]:
    """Atualiza o catálogo; uma fonte com erro não impede as outras.

    Devolve o código de saída e os atos incluídos ou alterados.
    """
    resultado = OK
    mudados: set[str] = set()
    for fonte in (BUSCA_NORMAS, COMPLEMENTAR):
        if origem and origem != fonte:
            continue
        nome = "Busca-Normas" if fonte == BUSCA_NORMAS else "Complementares"
        falhas: tuple[Falha, ...] = ()
        try:
            if fonte == BUSCA_NORMAS:
                novos = busca_normas.coletar(cliente)
            else:
                entradas = complementares.ler_entradas(raiz / FONTES)
                novos, falhas = complementares.coletar(cliente, entradas)
                gravar_falhas(
                    raiz / FALHAS,
                    [
                        *(
                            f
                            for f in ler_falhas(raiz / FALHAS)
                            if f.etapa != "catalogar"
                        ),
                        *falhas,
                    ],
                )
        except (ErroCatalogo, ErroRede, complementares.ErroComplementares) as erro:
            print(f"Erro em {nome}: {erro}", file=sys.stderr)
            resultado = ERRO
            continue
        novos = aplicar_correcoes(novos, raiz / CORRECOES)
        atos, m = mesclar(ler_atos(raiz / ATOS), novos, fonte)
        gravar_atos(raiz / ATOS, atos)
        mudados |= {*m.incluidos, *m.alterados, *m.ausentes}
        print(
            f"{nome}: {len(novos)} atos; {len(m.incluidos)} incluídos, "
            f"{len(m.alterados)} alterados, {len(m.ausentes)} ausentes"
        )
        if falhas:
            print(f"{nome}: {len(falhas)} links não aproveitados; veja {FALHAS}")
        if fonte == COMPLEMENTAR:
            _avisar_repetidos(atos)
    return resultado, mudados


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
        tratados, falhas = baixar(cliente, raiz, escolhidos, _hoje(), conferir, salvar)
    finally:
        gravar_atos(raiz / ATOS, por_id.values())
    _trocar_falhas(raiz, "baixar", (a.id for a in tratados), falhas)
    print(
        f"Download: {baixados} PDFs baixados, {prontos} já baixados, "
        f"{len(falhas)} pendências"
    )
    if len(tratados) < len(escolhidos):
        print(
            f"Aviso: a fonte deixou de responder; faltaram "
            f"{len(escolhidos) - len(tratados)} atos. Rode de novo mais tarde.",
            file=sys.stderr,
        )
    return PENDENCIAS if falhas else OK


def executar_conversao(raiz: Path, escolhidos: Sequence[Ato]) -> int:
    """Converte os atos escolhidos que já têm PDF."""
    prontos = [a for a in escolhidos if any(d.sha256 for d in a.documentos)]
    if not prontos:
        raise ErroUso("Nenhum desses atos foi baixado. Rode antes: previc baixar")
    ocr = localizar()
    falhas = converter(raiz, prontos, ocr=ocr)
    _trocar_falhas(raiz, "converter", (a.id for a in prontos), falhas)
    print(f"Conversão: {len(prontos)} atos, {len(falhas)} pendências")
    if ocr is None and any(f.motivo.startswith(OCR_PENDENTE) for f in falhas):
        print("Há páginas digitalizadas. Indique o Tesseract em PREVIC_TESSERACT.")
    return PENDENCIAS if falhas else OK


def executar_indexacao(raiz: Path) -> int:
    """Refaz o índice de busca."""
    total = indexar(raiz, _ler_catalogo(raiz))
    print(f"Índice: {total} trechos")
    return OK


def executar_mapa(raiz: Path) -> int:
    """Refaz o mapa do acervo."""
    destino = gerar(raiz, _ler_catalogo(raiz), ler_falhas(raiz / FALHAS))
    print(f"Mapa: {destino}")
    return OK


def _resumo(falhas: Sequence[Falha]) -> None:
    """Pendências contadas por motivo, sem endereços nem números."""
    motivos = Counter(
        re.split(r"[:;]", re.sub(r"https?://\S+:\s*", "", f.motivo))[0] for f in falhas
    )
    print(f"Pendências: {len(falhas)}" + (f" (veja {FALHAS})" if falhas else ""))
    for motivo, quantidade in motivos.most_common():
        print(f"  {quantidade} × {motivo}")


def executar_tudo(raiz: Path, cliente: Cliente, completo: bool, conferir: bool) -> int:
    """Todas as etapas; sem `completo`, só o que é novo, mudou ou está pendente."""
    codigo, mudados = catalogar(raiz, cliente)
    antes = {a.id: a for a in _ler_catalogo(raiz)}
    com_falha = {f.ato_id for f in ler_falhas(raiz / FALHAS) if f.etapa != "catalogar"}
    a_baixar = [
        a
        for a in antes.values()
        if completo
        or conferir
        or a.id in com_falha
        or not a.documentos
        or any(not d.sha256 for d in a.documentos)
    ]
    if a_baixar:
        executar_download(raiz, cliente, a_baixar, conferir)
    atos = _ler_catalogo(raiz)
    a_converter = [
        a
        for a in atos
        if any(d.sha256 for d in a.documentos)
        and (
            completo
            or a.id in mudados | com_falha
            or a != antes[a.id]
            or any(
                d.sha256 and not (raiz / caminho_md(a, d)).exists()
                for d in a.documentos
            )
        )
    ]
    if a_converter:
        executar_conversao(raiz, a_converter)
    executar_indexacao(raiz)
    executar_mapa(raiz)
    falhas = ler_falhas(raiz / FALHAS)
    _resumo(falhas)
    return PENDENCIAS if codigo or any(f.etapa != "catalogar" for f in falhas) else OK


def executar_busca(args: argparse.Namespace) -> int:
    """Mostra os trechos encontrados, para leitura ou em JSON."""
    achados = buscar(
        args.raiz,
        " ".join(args.consulta),
        _filtro(args),
        situacao=args.situacao,
        redacao_anterior=args.redacao_anterior,
        tudo=args.tudo,
        limite=args.limite,
    )
    if args.json:
        print(json.dumps([asdict(a) for a in achados], ensure_ascii=False, indent=2))
        return OK
    if not achados:
        print("Nada encontrado.")
    for i, a in enumerate(achados, start=1):
        dispositivo = f" — {a.dispositivo}" if a.dispositivo else ""
        aviso = " | REDAÇÃO ANTERIOR" if a.redacao_anterior else ""
        print(f"{i}. {a.titulo}{dispositivo}")
        print(f"   [{a.situacao} | {a.versao}{aviso}]")
        print(f"   {a.trecho}")
        print(f"   {a.caminho}\n")
    return OK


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
    comandos.add_parser(
        "completo", help="cataloga, baixa, converte, indexa e gera o mapa"
    )
    atu = comandos.add_parser(
        "atualizar", help="trata só o que é novo, mudou ou está pendente"
    )
    cat = comandos.add_parser("catalogar", help="atualiza o catálogo de atos")
    cat.add_argument("--origem", choices=[BUSCA_NORMAS, COMPLEMENTAR], default="")
    bai = comandos.add_parser(
        "baixar", parents=[recorte], help="baixa os PDFs que faltam"
    )
    for comando in (atu, bai):
        comando.add_argument(
            "--conferir-arquivos",
            action="store_true",
            help="baixa de novo e compara com o que já existe",
        )
    comandos.add_parser(
        "converter", parents=[recorte], help="gera os Markdowns dos PDFs baixados"
    )
    comandos.add_parser("indexar", help="refaz o índice de busca")
    comandos.add_parser("mapa", help="refaz o mapa do acervo")
    bus = comandos.add_parser("buscar", parents=[recorte], help="pesquisa no acervo")
    bus.add_argument("consulta", nargs="+", help="palavras ou frase")
    bus.add_argument("--situacao", choices=SITUACOES, default="")
    bus.add_argument(
        "--redacao-anterior",
        action="store_true",
        help="inclui o texto riscado, já substituído ou revogado",
    )
    bus.add_argument(
        "--tudo",
        action="store_true",
        help="inclui outras versões, documentos de apoio e a coletânea",
    )
    bus.add_argument("--limite", type=int, default=20)
    bus.add_argument("--json", action="store_true", help="saída para programas e IA")
    return analisador


def _filtro(args: argparse.Namespace) -> Filtro:
    return Filtro(args.tipo, args.ano, args.numero, args.origem)


def _executar(args: argparse.Namespace, cliente: Cliente) -> int:
    if args.comando == "catalogar":
        return catalogar(args.raiz, cliente, args.origem)[0]
    if args.comando in ("completo", "atualizar"):
        conferir = args.comando == "atualizar" and args.conferir_arquivos
        return executar_tudo(args.raiz, cliente, args.comando == "completo", conferir)
    if args.comando == "indexar":
        return executar_indexacao(args.raiz)
    if args.comando == "mapa":
        return executar_mapa(args.raiz)
    if args.comando == "buscar":
        return executar_busca(args)
    escolhidos = _escolher(args.raiz, _filtro(args))
    if args.comando == "converter":
        return executar_conversao(args.raiz, escolhidos)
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
    except (ErroCatalogo, ErroIndice, ErroRede, ErroUso, OSError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return ERRO
    except KeyboardInterrupt:
        print("Interrompido; o que já foi feito está salvo.", file=sys.stderr)
        return ERRO
