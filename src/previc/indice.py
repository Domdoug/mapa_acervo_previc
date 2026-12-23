"""Busca nos Markdowns do acervo, com SQLite FTS5."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from previc.converter import caminho_md
from previc.modelo import Ato, Documento, Filtro
from previc.texto import sem_acento

INDICE = Path("indice/normas.sqlite")
_POR_ATO = 3
_PAPEIS_PADRAO = {"principal", "anexo", "retificacao"}
# Palavras que não ajudam a escolher um trecho.
_COMUNS = re.compile(
    r"[aoe]|as|os|d[aeo]s?|em|n[ao]s?|aos?|com|por|para|que|uma?", re.IGNORECASE
)

_RISCADO = re.compile(r"(?<!\\)~~(.+?)(?<!\\)~~", re.DOTALL)
_ARTIGO = re.compile(
    r"[*~]*(Art\.?\s*\d+(?:\.\d{3})*(?:\s?[ºo°]\b|°)?(?:\s?-\s?[A-Z]\b)?)"
)
_LIGACOES = re.compile(r"(?:- [^\n:]+: \[.*\]\(.*\)(?:\n|$))+")

# "Resolução Previc nº 23, de 2023", "Portaria 1.467/2022".
_NOME_DE_ATO = re.compile(
    r"\s*([^\W\d][^\d]*?)\s+(?:n\s?[.ºo°]*\s*)?(\d+(?:\.\d{3})*)"
    r"(?:(?:\s*/|,?\s+de|,?)\s*(\d{4}))?\s*",
    re.IGNORECASE,
)

_ESQUEMA = """
CREATE TABLE atos (
    id TEXT PRIMARY KEY, titulo TEXT, tipo TEXT, numero TEXT,
    ano INTEGER, origem TEXT, situacao TEXT
);
CREATE VIRTUAL TABLE trechos USING fts5(
    texto, anterior, ato_id UNINDEXED, dispositivo UNINDEXED,
    versao UNINDEXED, caminho UNINDEXED, padrao UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""


class ErroIndice(RuntimeError):
    """O índice não existe ou não pode ser lido."""


@dataclass(frozen=True)
class Resultado:
    """Trecho encontrado, com o necessário para citar o ato."""

    ato_id: str
    titulo: str
    situacao: str
    versao: str
    dispositivo: str
    trecho: str
    caminho: str
    redacao_anterior: bool


@dataclass
class _Secao:
    dispositivo: str
    texto: list[str]
    anterior: list[str]


def _sem_marcacao(texto: str) -> str:
    """Texto puro: sem realces, molduras de tabela e escapes."""
    texto = re.sub(r"^\|(?: --- \|)+$", "", texto, flags=re.MULTILINE)
    texto = re.sub(r"^#+ ", "", texto, flags=re.MULTILINE)
    texto = re.sub(r"(?<!\\)(?:\*\*|~~)", "", texto)
    texto = re.sub(r"(?<!\\)\|", " ", texto)
    return " ".join(re.sub(r"\\(.)", r"\1", texto).split())


def _separar_cabecalho(markdown: str) -> tuple[str, list[str]]:
    """Versão do texto e blocos do corpo, sem metadados nem ligações."""
    _, metadados, corpo = markdown.split("---\n", 2)
    versao = ""
    for linha in metadados.splitlines():
        if linha.startswith("versao_texto: "):
            versao = str(json.loads(linha.split(": ", 1)[1]))
    blocos = [b for b in corpo.strip().split("\n\n") if b.strip()]
    while blocos and (
        blocos[0].startswith(
            ("# ", "[PDF original](", "[Página original](", "> Texto lido por OCR")
        )
        or _LIGACOES.fullmatch(blocos[0])
    ):
        blocos.pop(0)
    return versao, blocos


def _secoes(blocos: Sequence[str], inicio: str) -> Iterator[_Secao]:
    """Divide o corpo em artigos, capítulos e anexos."""
    secao = _Secao("", [inicio] if inicio else [], [])
    for bloco in blocos:
        artigo = _ARTIGO.match(bloco)
        if artigo or bloco.startswith("##"):
            yield secao
            rotulo = artigo[1] if artigo else _sem_marcacao(bloco).split(" – ")[0]
            secao = _Secao(rotulo, [], [])
        antigos = _RISCADO.findall(bloco)
        secao.texto.append(_sem_marcacao(_RISCADO.sub(" ", bloco)))
        secao.anterior.extend(_sem_marcacao(a) for a in antigos)
    yield secao


def _registros(
    raiz: Path, ato: Ato, doc: Documento
) -> Iterator[tuple[str, str, str, str, str, str, int]]:
    caminho = caminho_md(ato, doc)
    arquivo = raiz / caminho
    if not arquivo.exists():
        return
    versao, blocos = _separar_cabecalho(arquivo.read_text(encoding="utf-8"))
    inicio = f"{ato.titulo}. {ato.ementa}" if doc.papel == "principal" else ""
    padrao = int(doc.papel in _PAPEIS_PADRAO and ato.tipo != "Coletânea")
    for secao in _secoes(blocos, inicio):
        texto = " ".join(t for t in secao.texto if t)
        anterior = " ".join(secao.anterior)
        if texto or anterior:
            yield texto, anterior, ato.id, secao.dispositivo, versao, caminho, padrao


def indexar(raiz: Path, atos: Sequence[Ato]) -> int:
    """Refaz o índice por inteiro e devolve o número de trechos."""
    destino = raiz / INDICE
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.unlink(missing_ok=True)
    total = 0
    with closing(sqlite3.connect(temporario)) as banco:
        banco.executescript(_ESQUEMA)
        for ato in atos:
            valores = (sem_acento(ato.tipo), ato.numero, ato.ano, ato.origem)
            banco.execute(
                "INSERT INTO atos VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ato.id, ato.titulo, *valores, ato.situacao),
            )
            for doc in ato.documentos:
                registros = list(_registros(raiz, ato, doc))
                banco.executemany(
                    "INSERT INTO trechos VALUES (?, ?, ?, ?, ?, ?, ?)", registros
                )
                total += len(registros)
        banco.commit()
    os.replace(temporario, destino)  # noqa: PTH105 — troca atômica
    return total


def _expressoes(consulta: str) -> tuple[str, ...]:
    """Frase exata e, depois, todas as palavras em qualquer ordem."""
    consulta = re.sub(r"\bartigos?\b", "art", consulta, flags=re.IGNORECASE)
    consulta = re.sub(r"(?<=\d)\s?[oº°]\b|(?<=\d)°", "", consulta)
    palavras = re.findall(r"\w+", consulta.replace("_", " "))
    if not palavras:
        return ()

    def alternativas(termos: Sequence[str]) -> str:
        """O texto traz "4º" ou "4"; a consulta aceita os dois."""
        ordinal = " ".join(f"{t}º" if t.isdecimal() else t for t in termos)
        simples = " ".join(termos)
        if ordinal == simples:
            return f'"{simples}"'
        return f'("{simples}" OR "{ordinal}")'

    frase = alternativas(palavras)
    fortes = [p for p in palavras if not _COMUNS.fullmatch(p)] or palavras
    soltas = " AND ".join(alternativas([p]) for p in fortes)
    return (frase,) if soltas == frase else (frase, soltas)


def _condicoes(
    filtro: Filtro, situacao: str, tudo: bool
) -> tuple[str, list[str | int]]:
    partes: list[tuple[str, str | int]] = []
    if filtro.tipo:
        partes.append(("a.tipo = ?", sem_acento(filtro.tipo).strip()))
    if filtro.ano is not None:
        partes.append(("a.ano = ?", filtro.ano))
    if filtro.numero:
        partes.append(("a.numero = ?", filtro.numero.replace(".", "").lstrip("0")))
    if filtro.origem:
        partes.append(("a.origem = ?", filtro.origem))
    if situacao:
        partes.append(("a.situacao = ?", situacao))
    if not tudo:
        partes.append(("t.padrao = ?", 1))
    return "".join(f" AND {c}" for c, _ in partes), [v for _, v in partes]


def _atos_citados(
    banco: sqlite3.Connection, consulta: str, condicoes: str, valores: Sequence[object]
) -> Iterator[tuple[int, Resultado]]:
    """Atos cujo nome é a própria consulta, com o começo do texto."""
    nome = _NOME_DE_ATO.fullmatch(consulta)
    if not nome:
        return
    palavras = set(sem_acento(nome[1]).split())
    parametros: list[object] = [nome[2].replace(".", "").lstrip("0")]
    if nome[3]:
        condicoes += " AND a.ano = ?"
        valores = [*valores, int(nome[3])]
    linhas = banco.execute(
        "SELECT t.rowid, a.id, a.tipo, a.titulo, a.situacao, t.versao, "
        "t.dispositivo, t.texto, t.caminho "
        "FROM atos a JOIN trechos t ON a.id = t.ato_id "
        "WHERE a.numero = ? AND substr(t.texto, 1, length(a.titulo)) = a.titulo"
        f"{condicoes} ORDER BY a.ano DESC, t.rowid",
        [*parametros, *valores],
    )
    for rowid, ato_id, tipo, titulo, situacao, versao, artigo, texto, onde in linhas:
        if palavras <= set(tipo.split()):
            termos = texto.split()
            trecho = " ".join(termos[:48]) + ("…" if len(termos) > 48 else "")
            yield (
                rowid,
                Resultado(
                    ato_id, titulo, situacao, versao, artigo, trecho, onde, False
                ),
            )


def buscar(
    raiz: Path,
    consulta: str,
    filtro: Filtro | None = None,
    situacao: str = "",
    redacao_anterior: bool = False,
    tudo: bool = False,
    limite: int = 20,
) -> tuple[Resultado, ...]:
    """Trechos que atendem à consulta, dos mais aos menos relevantes.

    Se a consulta for o nome de um ato, ele vem primeiro. A redação anterior só
    entra quando pedida: vem identificada, depois do texto atual e com limite
    próprio, para não ficar de fora. `tudo` inclui outras versões, documentos de
    apoio e coletânea.
    """
    arquivo = raiz / INDICE
    if not arquivo.exists():
        raise ErroIndice("O índice não existe. Rode antes: previc indexar")
    condicoes, valores = _condicoes(filtro or Filtro(), situacao, tudo)
    colunas = [("texto", 0)] + ([("anterior", 1)] if redacao_anterior else [])
    achados: list[Resultado] = []
    vistos: set[tuple[int, int]] = set()
    with closing(
        sqlite3.connect(f"{arquivo.resolve().as_uri()}?mode=ro", uri=True)
    ) as b:
        for coluna, indice in colunas:
            por_ato: Counter[str] = Counter()
            if indice == 0:
                citados = _atos_citados(b, consulta, condicoes, valores)
                for rowid, resultado in islice(citados, limite):
                    vistos.add((rowid, 0))
                    por_ato[resultado.ato_id] += 1
                    achados.append(resultado)
            for expressao in _expressoes(consulta):
                # Só nomes fixos entram no texto da instrução.
                instrucao = (
                    "SELECT t.rowid, t.ato_id, a.titulo, a.situacao, t.versao, "
                    f"t.dispositivo, snippet(trechos, {indice}, '', '', '…', 48), "
                    "t.caminho FROM trechos t JOIN atos a ON a.id = t.ato_id "
                    f"WHERE trechos MATCH ?{condicoes} ORDER BY rank"
                )
                parametros = [f"{{{coluna}}} : ({expressao})", *valores]
                for linha in b.execute(instrucao, parametros):
                    rowid, ato_id, titulo, atual, versao, artigo, trecho, onde = linha
                    if por_ato.total() >= limite:
                        break
                    if (rowid, indice) in vistos or por_ato[ato_id] >= _POR_ATO:
                        continue
                    vistos.add((rowid, indice))
                    por_ato[ato_id] += 1
                    achados.append(
                        Resultado(
                            ato_id=ato_id,
                            titulo=titulo,
                            situacao=atual,
                            versao=versao,
                            dispositivo=artigo,
                            trecho=trecho,
                            caminho=onde,
                            redacao_anterior=indice == 1,
                        )
                    )
    return tuple(achados)
