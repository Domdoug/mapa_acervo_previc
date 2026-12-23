"""Conversão dos PDFs em Markdown com metadados."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from itertools import pairwise, repeat
from pathlib import Path, PurePosixPath
from posixpath import relpath
from statistics import median
from typing import Protocol

from previc.baixar import pasta
from previc.banco_central import ler_pagina
from previc.catalogo import gravar_texto
from previc.modelo import ALTERNATIVO, BUSCA_NORMAS, Ato, Documento, Falha
from previc.pdf import (
    Celula,
    Linha,
    Pagina,
    Trecho,
    contar_letras,
    imagem_da_pagina,
    ler_pdf,
)
from previc.texto import nome_base, nome_documento, sem_acento

APROVEITAMENTO_MINIMO = 0.98
OCR_PENDENTE = "ocr-pendente"
# Abaixo disso, abrir processos demora mais do que converter.
_VOLUME_PARALELO = 3_000_000

_ROMANO = r"[IVXLC]+(?:-[A-Z])?"
_ARTIGO = re.compile(r"Art\.?\s*\d+(?:\.\d{3})*(?:\s?[ºo°]\b|°)?(?:\s?-\s?[A-Z]\b)?\.?")
_TITULO = re.compile(
    rf"(?:TÍTULO|CAPÍTULO|LIVRO|ANEXO)(?:\s+(?:{_ROMANO}|ÚNICO|ÚNICA))?"
)
_SECAO = re.compile(rf"(?:Subseção|SUBSEÇÃO|Seção|SEÇÃO)\s+(?:{_ROMANO}|Única|ÚNICA)")
# Só iniciam parágrafo quando a linha anterior termina uma frase ou item.
_ITEM = re.compile(
    rf"(?:§\s*\d|Parágrafo único|{_ROMANO}\s*[-–—]|[a-z]{{1,2}}\)|\d{{1,3}}(?:\.\d+)*[.)]\s)"
)
_FIM = re.compile(r"(?:[.;:!?)\]”\"]|;\s*(?:e|ou|e/ou))\s*$")
_SUMARIO = re.compile(r"\s*(?:\.\s?|_){6,}\s*")
_DOU = re.compile(
    r"Publicado em:\s*(?P<data>[\d/]+)\s*\|\s*Edição:\s*(?P<edicao>[^|]+?)\s*"
    r"\|\s*Seção:\s*(?P<secao>[^|]+?)\s*\|\s*Página:\s*(?P<pagina>\S+)"
)
_LINHAS_DO_ORGAO = 2
_INICIO_DO_ATO = re.compile(
    r"(?:PORTARIA|RESOLUÇÃO|INSTRUÇÃO|DECRETO|LEI|DELIBERAÇÃO|RECOMENDAÇÃO|DESPACHO"
    r"|EDITAL|ATO|RETIFICAÇÃO|ANEXO)\b|Art\."
)
_MARCA_DOU = re.compile(r"<!ID\d+-\d+>\s*")
_SEMPRE_FORA = re.compile(
    r"DIÁRIO OFICIAL DA UNIÃO$|BAIXAR$"
    r"|Este conteúdo não substitui o publicado na versão certificada\.?$"
)
_FORA_NA_MARGEM = re.compile(
    r"\d{1,4}$|\d+\s*/\s*\d+$|(?:Página|Pág\.?)\s*\d+(?:\s*(?:de|/)\s*\d+)?$"
    r"|\d\d/\d\d/\d{2,4},? \d\d:\d\d|https?://\S+(?:\s+\d+/\d+)?$"
    r"|.*- DOU - Imprensa Nacional$|.*\bSEI \S+ / pg\. \d+$"
)


class LeitorOcr(Protocol):
    """Transforma a imagem de uma página em texto."""

    def pagina(self, imagem_png: bytes) -> str:
        """Texto da página, com linha em branco entre parágrafos."""


@dataclass(frozen=True)
class Conversao:
    """Resultado da leitura de um PDF."""

    markdown: str
    publicacao: str
    aproveitamento: float
    extracao: str
    paginas_sem_texto: tuple[int, ...]


@dataclass
class _Bloco:
    """Parágrafo em montagem ou tabela."""

    trechos: list[Trecho] = field(default_factory=list)
    negrito: bool = False
    tabela: list[tuple[Celula, ...]] = field(default_factory=list)
    literal: str = ""


def _simples(trechos: Sequence[Trecho]) -> str:
    return " ".join("".join(t.texto for t in trechos).split())


def _sem_marca(linha: Linha) -> Linha:
    """Retira a marca interna do DOU antigo, como `<!ID61868-0>`."""
    if linha.tabela or "<!ID" not in _simples(linha.trechos):
        return linha
    trechos = tuple(
        Trecho(_MARCA_DOU.sub("", t.texto), t.riscado) for t in linha.trechos
    )
    return replace(linha, trechos=trechos)


def _letras(linha: Linha) -> int:
    celulas = [linha.trechos, *(c for r in linha.tabela for c in r)]
    return sum(contar_letras(t.texto) for c in celulas for t in c)


# --- Cabeçalhos e rodapés ---------------------------------------------------


def _na_margem(linha: Linha, pagina: Pagina) -> bool:
    return not linha.tabela and not 0.08 < linha.y / pagina.altura < 0.92


def _repetidos(paginas: Sequence[Pagina]) -> set[str]:
    """Textos de margem presentes em metade das páginas, sem os números."""
    contagem = Counter(
        chave
        for p in paginas
        for chave in {
            re.sub(r"\d+", "9", _simples(x.trechos))
            for x in p.linhas
            if _na_margem(x, p)
        }
        if len(chave) > 4
    )
    minimo = max(3, len(paginas) / 2)
    return {chave for chave, n in contagem.items() if n >= minimo}


def _limpar(paginas: Sequence[Pagina]) -> tuple[list[Linha], str, int]:
    """Linhas do ato, dados de publicação e letras retiradas por regra."""
    repetidos = _repetidos(paginas)
    linhas: list[Linha] = []
    publicacao, retiradas = "", 0
    for pagina in paginas:
        orgao: float | None = None
        extras = 0
        for linha in pagina.linhas:
            limpa = _sem_marca(linha)
            retiradas += _letras(linha) - _letras(limpa)
            linha = limpa
            texto = _simples(linha.trechos)
            if not texto and not linha.tabela:
                continue
            if orgao is not None:
                # O nome do órgão pode ocupar mais de uma linha.
                extras += 1
                continua = (
                    extras <= _LINHAS_DO_ORGAO
                    and not linha.tabela
                    and not linha.negrito
                    and 0 < linha.y - orgao < 22
                    and not _INICIO_DO_ATO.match(texto)
                )
                orgao = linha.y if continua else None
            dou = _DOU.search(texto)
            if dou:
                publicacao = publicacao or (
                    f"DOU de {dou['data']}, edição {dou['edicao']}, "
                    f"seção {dou['secao']}, p. {dou['pagina']}"
                )
            elif publicacao and texto.startswith("Órgão:"):
                orgao = linha.y
            margem = _na_margem(linha, pagina)
            if not linha.tabela and (
                dou
                or orgao is not None
                or _SEMPRE_FORA.match(texto)
                or (margem and _FORA_NA_MARGEM.match(texto))
                or (margem and re.sub(r"\d+", "9", texto) in repetidos)
            ):
                retiradas += _letras(linha)
                continue
            linhas.append(linha)
    return linhas, publicacao, retiradas


# --- Parágrafos -------------------------------------------------------------


def _entrelinha(linhas: Sequence[Linha]) -> float:
    """Distância usual entre linhas do mesmo parágrafo."""
    distancias = [
        round(b.y - a.y, 1)
        for a, b in pairwise(linhas)
        if a.pagina == b.pagina and 4 < b.y - a.y < 40
    ]
    return median(distancias) if distancias else 14.0


def _e_titulo(texto: str) -> bool:
    achado = _TITULO.match(texto) or _SECAO.match(texto)
    if not achado or _SUMARIO.search(texto):
        return False
    resto = texto[achado.end() :]
    return not resto.strip() or bool(re.match(r"\s*[-–—:]\s*\S", resto))


def _inicia(linha: Linha, anterior: Linha, entrelinha: float) -> bool:
    """A linha começa um novo parágrafo?"""
    texto, antes = _simples(linha.trechos), _simples(anterior.trechos)
    sem_aspas = texto.lstrip("\"“'")
    if _ARTIGO.match(sem_aspas) or _e_titulo(texto) or _e_titulo(antes):
        return True
    if _SUMARIO.search(texto) or _SUMARIO.search(antes):
        return True
    fim = bool(_FIM.search(antes))
    if fim and _ITEM.match(sem_aspas):
        return True
    if fim and linha.trechos[0].riscado != anterior.trechos[-1].riscado:
        return True
    if linha.pagina != anterior.pagina or linha.y < anterior.y:
        return fim and not texto[:1].islower()
    if linha.negrito != anterior.negrito and (
        fim or (antes.isupper() and texto[:1].isupper())
    ):
        return True
    return linha.y - anterior.y > 1.25 * entrelinha


def _palavras(linhas: Sequence[Linha]) -> set[str]:
    return {p.lower() for x in linhas for p in re.findall(r"\w+", _simples(x.trechos))}


def _emendar(bloco: _Bloco, linha: Linha, palavras: set[str]) -> None:
    """Acrescenta a linha ao parágrafo, resolvendo o hífen do fim."""
    ultimo = bloco.trechos[-1]
    antes, depois = ultimo.texto.rstrip(), linha.trechos[0].texto.lstrip()
    ligacao = " "
    partida = re.search(r"(\w+)-$", antes)
    seguinte = re.match(r"\w+", depois)
    if partida and seguinte and seguinte[0].islower():
        ligacao = ""
        if (partida[1] + seguinte[0]).lower() in palavras:
            antes = antes[:-1]
    bloco.trechos[-1] = Trecho(antes + ligacao, ultimo.riscado)
    bloco.trechos.append(Trecho(depois, linha.trechos[0].riscado))
    bloco.trechos.extend(linha.trechos[1:])


def _blocos_ocr(numero: int, texto: str) -> list[_Bloco]:
    """Parágrafos do texto lido por OCR."""
    paragrafos: list[str] = []
    emenda = False
    for bruta in texto.splitlines():
        linha = " ".join(bruta.split())
        if not linha:
            emenda = False
            continue
        novo = _ARTIGO.match(linha) or (
            emenda and _FIM.search(paragrafos[-1]) and _ITEM.match(linha)
        )
        if emenda and not novo:
            paragrafos[-1] += f" {linha}"
        else:
            paragrafos.append(linha)
        emenda = True
    if not paragrafos:
        return [_Bloco(literal=f"> Página {numero}: imagem sem texto reconhecido.")]
    return [_Bloco([Trecho(p, riscado=False)]) for p in paragrafos]


def _blocos(linhas: Sequence[Linha], ocr: dict[int, list[_Bloco]]) -> list[_Bloco]:
    blocos: list[_Bloco] = []
    palavras = _palavras(linhas)
    por_pagina: dict[int, list[Linha]] = {}
    for linha in linhas:
        por_pagina.setdefault(linha.pagina, []).append(linha)
    anterior: Linha | None = None
    for numero in sorted({*por_pagina, *ocr}):
        da_pagina = por_pagina.get(numero, [])
        if numero in ocr:
            blocos.extend(ocr[numero])
            anterior = None
        entrelinha = _entrelinha([x for x in da_pagina if not x.tabela])
        for linha in da_pagina:
            if linha.tabela:
                igual = blocos and len(blocos[-1].tabela or [()]) and blocos[-1].tabela
                if igual and len(igual[0]) == len(linha.tabela[0]):
                    igual.extend(linha.tabela)
                else:
                    blocos.append(_Bloco(tabela=list(linha.tabela)))
                anterior = None
            elif anterior is None or _inicia(linha, anterior, entrelinha):
                blocos.append(_Bloco(list(linha.trechos), linha.negrito))
                anterior = linha
            else:
                _emendar(blocos[-1], linha, palavras)
                blocos[-1].negrito = blocos[-1].negrito and linha.negrito
                anterior = linha
    return blocos


# --- Markdown ---------------------------------------------------------------


def escapar(texto: str) -> str:
    """Impede que caracteres do original virem formatação."""
    return re.sub(r"([\\`*_~|<])", r"\\\1", texto)


def _marcar(trechos: Sequence[Trecho]) -> str:
    """Texto com `~~` na redação antiga."""
    unidos: list[Trecho] = []
    for t in trechos:
        if unidos and (unidos[-1].riscado == t.riscado or not t.texto.strip()):
            unidos[-1] = Trecho(unidos[-1].texto + t.texto, unidos[-1].riscado)
        else:
            unidos.append(t)
    saida = ""
    for i, t in enumerate(unidos):
        texto = " ".join(t.texto.split())
        if not texto:
            continue
        encostado = not (
            t.texto[:1].isspace() or (i and unidos[i - 1].texto[-1:].isspace())
        )
        marcado = f"~~{escapar(texto)}~~" if t.riscado else escapar(texto)
        # Depois de pontuação, `~~` só fecha se houver espaço em seguida.
        antes = unidos[i - 1].texto.rstrip()[-1:] if i else ""
        colado = encostado and (antes.isalnum() or not texto[0].isalnum())
        saida += marcado if not saida or colado else f" {marcado}"
    return saida


def _tabela(linhas: Sequence[Sequence[Celula]]) -> str:
    prontas = ["| " + " | ".join(_marcar(c) for c in r) + " |" for r in linhas]
    prontas.insert(1, "|" + " --- |" * len(linhas[0]))
    return "\n".join(re.sub(r"\|  (?=\|)", "| ", x) for x in prontas)


def _paragrafo(bloco: _Bloco) -> str:
    texto = _marcar(bloco.trechos)
    puro = _simples(bloco.trechos)
    if any(t.riscado and t.texto.strip() for t in bloco.trechos):
        return texto
    if _SUMARIO.search(puro):
        return escapar(_SUMARIO.sub(" … ", puro).strip())
    if _e_titulo(puro):
        return f"{'##' if _TITULO.match(puro) else '###'} {texto}"
    artigo = _ARTIGO.match(puro)
    if artigo:
        rotulo = artigo[0].strip()
        return f"**{escapar(rotulo)}**{texto[len(escapar(rotulo)) :]}"
    texto = re.sub(r"^(#|[-+>](?=\s))", r"\\\1", texto)
    texto = re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", texto)
    if bloco.negrito and len(puro) <= 200:
        return f"**{texto}**"
    return texto


def _nome_de_titulo(anterior: _Bloco, bloco: _Bloco) -> bool:
    """O parágrafo dá nome ao título da linha de cima?"""
    if anterior.tabela or anterior.literal or bloco.tabela or bloco.literal:
        return False
    puro = _simples(bloco.trechos)
    titulo = _simples(anterior.trechos)
    if any(t.riscado for t in (*anterior.trechos, *bloco.trechos)):
        return False
    so_rotulo = _TITULO.fullmatch(titulo) or _SECAO.fullmatch(titulo)
    return bool(
        so_rotulo
        and len(puro) <= 200
        and not _FIM.search(puro)
        and not _ARTIGO.match(puro)
        and not _ITEM.match(puro)
        and not _e_titulo(puro)
        and not _SUMARIO.search(puro)
    )


def montar_corpo(
    paginas: Sequence[Pagina], ocr: dict[int, str] | None = None
) -> Conversao:
    """Texto do ato em Markdown; `ocr` traz o texto lido por página."""
    lidas = ocr or {}
    vazias = tuple(p.numero for p in paginas if p.sem_texto)
    pendentes = tuple(n for n in vazias if n not in lidas)
    imagens = {n: _blocos_ocr(n, t) for n, t in lidas.items()}
    aviso = "> Página {} sem texto: é imagem e ainda não foi lida por OCR."
    imagens |= {n: [_Bloco(literal=aviso.format(n))] for n in pendentes}
    # O pouco texto de uma página digitalizada também está na imagem lida.
    com_texto = [p for p in paginas if p.numero not in lidas]
    linhas, publicacao, retiradas = _limpar(com_texto)
    if lidas and not publicacao:
        achado = _DOU.search(" ".join(" ".join(lidas.values()).split()))
        if achado:
            publicacao = f"DOU de {achado['data']}"

    partes: list[str] = []
    blocos = _blocos(linhas, imagens)
    conservadas = retiradas - sum(
        contar_letras(_simples(b.trechos)) for n in lidas for b in imagens[n]
    )
    for i, bloco in enumerate(blocos):
        if bloco.literal:
            partes.append(bloco.literal)
        elif bloco.tabela:
            partes.append(_tabela(bloco.tabela))
            conservadas += contar_letras(partes[-1])
        else:
            texto = _paragrafo(bloco)
            conservadas += contar_letras(texto)
            if partes and _nome_de_titulo(blocos[i - 1], bloco):
                nome = _marcar(bloco.trechos)
                partes[-1] += f" – {nome}"
            else:
                partes.append(texto)
    total = sum(p.letras for p in com_texto)
    if pendentes:
        extracao = OCR_PENDENTE
    elif lidas:
        extracao = "ocr" if len(lidas) == len(paginas) else "texto e ocr"
    else:
        extracao = "texto"
    return Conversao(
        markdown="\n\n".join(p for p in partes if p) + "\n",
        publicacao=publicacao,
        aproveitamento=conservadas / total if total else 1.0,
        extracao=extracao,
        paginas_sem_texto=pendentes,
    )


# --- Arquivo ----------------------------------------------------------------


def caminho_md(ato: Ato, doc: Documento) -> str:
    """Caminho do Markdown, relativo à raiz do acervo."""
    return f"normas/{pasta(ato)}/{nome_documento(ato, doc)}.md"


def _versao(ato: Ato, doc: Documento) -> str:
    if ato.origem != BUSCA_NORMAS:
        return doc.descricao or f"conforme arquivo {doc.arquivo}"
    if doc.id == ALTERNATIVO:
        return ", ".join(x for x in ("publicação original", doc.descricao) if x)
    descricao = sem_acento(doc.descricao)
    marcas = r"consolidada|compilada|com alteracoes|republicada|retificada"
    if doc.descricao and (doc.papel != "principal" or re.search(marcas, descricao)):
        return doc.descricao
    return "publicação original"


def cabecalho(ato: Ato, doc: Documento, conversao: Conversao) -> str:
    """Metadados em YAML, com os valores escapados como em JSON."""

    def texto(valor: object) -> str:
        return json.dumps(valor, ensure_ascii=False)

    fim = {"revogada", "revogado", "tornada sem efeito por"}
    sofridas = [r for r in ato.relacoes if r.direcao == 1]
    revogada = [r.alvo_titulo for r in sofridas if r.tipo.lower() in fim]
    alterada = [r.alvo_titulo for r in sofridas if r.tipo.lower() not in fim]
    if conversao.extracao != "texto":
        redacao = "não verificável nas páginas lidas por OCR"
    elif "~~" in conversao.markdown.replace("\\~", ""):
        redacao = "marcada com ~~riscado~~"
    else:
        redacao = ""
    campos = {
        "titulo": texto(ato.titulo),
        "orgao": texto(ato.orgao),
        "tipo": texto(ato.tipo),
        "numero": texto(ato.numero),
        "data": ato.data or '""',
        "situacao": texto(ato.situacao),
        "revogada": texto("; ".join(revogada)),
        "alterada_por": texto(alterada),
        "versao_texto": texto(_versao(ato, doc)),
        "redacao_anterior": texto(redacao),
        "publicacao": texto(conversao.publicacao),
        "ementa": texto(ato.ementa),
        "fonte": texto(doc.url if doc.id == ALTERNATIVO else ato.url),
        "sha256_pdf": texto(doc.sha256),
        "extracao": texto(conversao.extracao),
        "baixado_em": doc.baixado_em or '""',
    }
    return "\n".join(["---", *(f"{k}: {v}" for k, v in campos.items()), "---"])


def _ligacao(rotulo: str, destino: str, origem: str) -> str:
    rotulo = re.sub(r"([\[\]])", r"\\\1", escapar(rotulo))
    return f"[{rotulo}]({relpath(destino, str(PurePosixPath(origem).parent))})"


_NOMES = {
    "principal": "Texto principal",
    "versao": "Outra versão",
    "anexo": "Anexo",
    "retificacao": "Retificação",
    "apoio": "Apoio",
}


def _abertura(ato: Ato, doc: Documento) -> tuple[str, str]:
    """Título com o link do original e lista dos outros documentos."""
    destino = caminho_md(ato, doc)
    titulo = escapar(ato.titulo)
    outros = [d for d in ato.documentos if d.id != doc.id and d.sha256]
    if doc.papel != "principal":
        titulo += f" — {escapar(doc.descricao or doc.arquivo)}"
        outros = [d for d in outros if d.papel == "principal"]
    original = "PDF" if doc.caminho.endswith(".pdf") else "Página"
    original += " original"
    topo = f"# {titulo}\n\n{_ligacao(original, doc.caminho, destino)}"
    lista = "\n".join(
        f"- {_NOMES[d.papel]}: "
        + _ligacao(d.descricao or "publicação original", caminho_md(ato, d), destino)
        for d in outros
    )
    return topo, lista


def _documento(ato: Ato, doc: Documento, conversao: Conversao) -> str:
    topo, lista = _abertura(ato, doc)
    partes = [cabecalho(ato, doc, conversao), topo]
    if "ocr" in conversao.extracao and conversao.extracao != OCR_PENDENTE:
        partes.append(
            "> Texto lido por OCR: pode ter erros de leitura e não mostra trechos "
            "riscados. Confira no PDF."
        )
    if lista:
        partes.append(lista)
    return "\n\n".join([*partes, conversao.markdown])


_DA_LEITURA = ("redacao_anterior: ", "publicacao: ", "extracao: ")


def _em_dia(raiz: Path, ato: Ato, doc: Documento) -> bool:
    arquivo = raiz / caminho_md(ato, doc)
    if not doc.sha256:
        return not arquivo.exists()
    if not arquivo.exists():
        return False
    _, metadados, corpo = arquivo.read_text(encoding="utf-8").split("---\n", 2)
    linhas = set(metadados.splitlines())
    vazia = Conversao("", "", 1.0, "texto", ())
    esperadas = {
        x
        for x in cabecalho(ato, doc, vazia).splitlines()
        if x != "---" and not x.startswith(_DA_LEITURA)
    }
    topo, lista = _abertura(ato, doc)
    return (
        esperadas <= linhas
        and f'extracao: "{OCR_PENDENTE}"' not in linhas
        and corpo.lstrip().startswith(f"{topo}\n\n")
        and lista in corpo
    )


def atualizado(raiz: Path, ato: Ato) -> bool:
    """Os Markdowns do ato correspondem ao catálogo?

    A resposta vem dos próprios arquivos, e por isso vale mesmo que a execução
    anterior tenha sido interrompida.
    """
    return all(_em_dia(raiz, ato, doc) for doc in ato.documentos)


def retirar_sem_dono(raiz: Path, atos: Sequence[Ato]) -> int:
    """Apaga Markdowns gerados que nenhum documento do catálogo usa mais."""
    usados = {raiz / caminho_md(a, d) for a in atos for d in a.documentos}
    retirados = 0
    for arquivo in (raiz / "normas").rglob("*.md"):
        if arquivo in usados:
            continue
        # Só o que este programa gerou: anotações de outra origem ficam.
        inicio = arquivo.read_text(encoding="utf-8", errors="replace")
        if inicio.startswith("---\ntitulo: ") and "\nsha256_pdf: " in inicio:
            arquivo.unlink()
            retirados += 1
    return retirados


def _retirar_antigos(raiz: Path, ato: Ato, convertidos: set[Path]) -> None:
    """Apaga Markdowns do ato que não vieram desta conversão.

    Se o PDF novo não foi baixado ou lido, o texto antigo não pode continuar
    com a situação e o nome do atual. O PDF antigo permanece em `fonte`.
    """
    for doc in ato.documentos:
        sobra = raiz / caminho_md(ato, doc)
        if sobra not in convertidos:
            sobra.unlink(missing_ok=True)
    atuais = {raiz / caminho_md(ato, d) for d in ato.documentos}
    local = raiz / "normas" / pasta(ato)
    for arquivo in local.glob(f"{nome_base(ato)}--*.md"):
        if arquivo not in atuais:
            arquivo.unlink()


def _ler_ocr(
    caminho: Path, paginas: Sequence[Pagina], ocr: LeitorOcr | None
) -> dict[int, str]:
    if ocr is None:
        return {}
    return {
        p.numero: ocr.pagina(imagem_da_pagina(caminho, p.numero))
        for p in paginas
        if p.sem_texto
    }


def converter_ato(
    raiz: Path, ato: Ato, ocr: LeitorOcr | None = None
) -> tuple[Falha, ...]:
    """Converte os documentos baixados do ato e devolve as pendências."""
    falhas = []
    convertidos: set[Path] = set()
    for doc in ato.documentos:
        if not doc.sha256:
            continue
        origem = raiz / doc.caminho
        try:
            do_site = origem.suffix == ".html"
            paginas = ler_pagina(origem) if do_site else ler_pdf(origem)
            conversao = montar_corpo(paginas, _ler_ocr(origem, paginas, ocr))
        except Exception as erro:
            motivo = f"PDF não pôde ser lido ({type(erro).__name__}: {erro})"
            falhas.append(Falha(ato.id, doc.id, "converter", motivo))
            continue
        if abs(1 - conversao.aproveitamento) > 1 - APROVEITAMENTO_MINIMO:
            percentual = f"{conversao.aproveitamento:.1%}".replace(".", ",")
            motivo = f"texto do Markdown difere do PDF: {percentual} das letras"
            falhas.append(Falha(ato.id, doc.id, "converter", motivo))
            continue
        if conversao.paginas_sem_texto:
            numeros = ", ".join(map(str, conversao.paginas_sem_texto))
            plural = "s" if len(conversao.paginas_sem_texto) > 1 else ""
            motivo = f"{OCR_PENDENTE}: página{plural} {numeros}"
            falhas.append(Falha(ato.id, doc.id, "converter", motivo))
        destino = raiz / caminho_md(ato, doc)
        gravar_texto(destino, _documento(ato, doc, conversao))
        convertidos.add(destino)
    _retirar_antigos(raiz, ato, convertidos)
    return tuple(falhas)


def converter(
    raiz: Path,
    atos: Sequence[Ato],
    processos: int = 4,
    ocr: LeitorOcr | None = None,
) -> tuple[Falha, ...]:
    """Converte vários atos; a ordem das pendências segue a dos atos."""
    volume = sum(d.bytes for a in atos for d in a.documentos)
    if processos <= 1 or len(atos) <= 1 or volume < _VOLUME_PARALELO:
        return tuple(f for ato in atos for f in converter_ato(raiz, ato, ocr))
    with ProcessPoolExecutor(max_workers=processos) as executor:
        # Lotes pequenos: um ato pode ter centenas de páginas.
        lote = max(1, min(8, len(atos) // (processos * 8)))
        resultados = executor.map(
            converter_ato, repeat(raiz), atos, repeat(ocr), chunksize=lote
        )
        return tuple(f for falhas in resultados for f in falhas)
