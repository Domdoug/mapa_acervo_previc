"""Leitura de PDF: linhas visuais, texto riscado e tabelas."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

type Traco = tuple[float, float, float]
type Caixa = tuple[float, float, float, float]

_OPCOES = (
    pymupdf.TEXTFLAGS_RAWDICT
    & ~pymupdf.TEXT_PRESERVE_LIGATURES
    & ~pymupdf.TEXT_PRESERVE_IMAGES
)
_MESMA_LINHA = 2.0
_NEGRITO = 16
_LIGADURAS = {"Ɵ": "ti", "ơ": "tí", "Ʃ": "tt"}
_SUBSTITUIR = {"\xa0": " ", "\t": " ", "\xad": "", "\uf0b7": "•", "\u200b": ""}


@dataclass(frozen=True)
class Trecho:
    """Texto contínuo com ou sem risco."""

    texto: str
    riscado: bool


type Celula = tuple[Trecho, ...]


@dataclass(frozen=True)
class Linha:
    """Linha visual, ou uma tabela inteira quando `tabela` tem conteúdo."""

    trechos: tuple[Trecho, ...]
    x: float
    y: float
    pagina: int
    negrito: bool = False
    tabela: tuple[tuple[Celula, ...], ...] = ()


@dataclass(frozen=True)
class Pagina:
    """Página lida; `letras` é a contagem de controle feita pelo PyMuPDF."""

    numero: int
    linhas: tuple[Linha, ...]
    sem_texto: bool
    letras: int = 0
    altura: float = 842.0


@dataclass(frozen=True)
class _Caractere:
    texto: str
    caixa: Caixa
    base: float
    riscado: bool
    negrito: bool
    ganho: int = 0


def contar_letras(texto: str) -> int:
    """Quantidade de letras e dígitos."""
    return sum(c.isalnum() for c in texto)


def corrigir_ligadura(texto: str, fonte: str, largura: float) -> str:
    """Desfaz as ligaduras que alguns PDFs em Calibri gravam trocadas.

    "últimos benefícios" vem como "úl/mos beneRcios". A largura, relativa ao
    corpo da letra, denuncia a troca: na Calibri, a barra tem 0,39 e "ti" tem
    0,55; "R" tem 0,54, "#" tem 0,50 e "fi" tem 0,53. Em
    negrito e na versão Light, as larguras de "R" são outras. Há ainda as que
    vêm com letra própria, como em "NormaƟva".
    """
    if texto in _LIGADURAS:
        return _LIGADURAS[texto]
    if "Calibri" not in fonte:
        return texto
    if texto == "/" and 0.5 < largura < 0.6:
        return "ti"
    if fonte.endswith("Calibri") and texto in ("R", "#"):
        if 0.515 < largura < 0.535:
            return "fi"
        if 0.548 < largura < 0.558:
            return "tí" if texto == "R" else "ti"
    return texto


def _segmentos(pagina: Any) -> tuple[list[Traco], list[Traco], list[Traco]]:
    """Traços horizontais `(x0, x1, y)`, verticais `(y0, y1, x)` e bordas.

    As bordas são os lados horizontais das molduras: servem às tabelas, mas não
    riscam texto.
    """
    horizontais, verticais, bordas = [], [], []
    for desenho in pagina.get_drawings():
        for item in desenho["items"]:
            if item[0] == "l":
                (xa, ya), (xb, yb) = item[1], item[2]
            elif item[0] == "re":
                xa, ya, xb, yb = item[1]
            else:
                continue
            x0, x1 = sorted((xa, xb))
            y0, y1 = sorted((ya, yb))
            largura, altura = x1 - x0, y1 - y0
            fino = 2.5 if item[0] == "re" else 1.0
            if altura < fino and largura > altura:
                horizontais.append((x0, x1, (y0 + y1) / 2))
            elif largura < fino and altura > largura:
                verticais.append((y0, y1, (x0 + x1) / 2))
            elif item[0] == "re":
                # Moldura de célula: vale pelos quatro lados.
                bordas += [(x0, x1, y0), (x0, x1, y1)]
                verticais += [(y0, y1, x0), (y0, y1, x1)]
    return horizontais, verticais, bordas


def _riscos(caixa: Caixa, tracos: Sequence[Traco]) -> list[Traco]:
    """Traços que cortam o caractere à meia altura e em quase toda a largura.

    Nos atos conferidos, o risco fica entre 47% e 64% da altura. Sublinhado,
    molduras e o traço do ordinal vizinho ficam fora desses limites.
    """
    x0, y0, x1, y1 = caixa
    altura, minimo = y1 - y0, 0.7 * (x1 - x0)
    topo, fundo = y0 + 0.40 * altura, y0 + 0.66 * altura
    return [
        (a, b, y)
        for a, b, y in tracos
        if topo < y < fundo and min(b, x1) - max(a, x0) >= minimo
    ]


class _Visiveis:
    """Confere na imagem da página se um traço aparece de fato.

    Alguns PDFs trazem traços cobertos, recortados ou da cor do fundo. A página
    é desenhada uma vez, e só quando há traço a conferir.
    """

    _AMPLIACAO = 3

    def __init__(self, pagina: Any) -> None:
        self._pagina = pagina
        self._imagem: Any = None
        self._vistos: dict[Traco, bool] = {}

    def __call__(self, traco: Traco) -> bool:
        if traco not in self._vistos:
            self._vistos[traco] = self._conferir(traco)
        return self._vistos[traco]

    def _conferir(self, traco: Traco) -> bool:
        if self._imagem is None:
            escala = pymupdf.Matrix(self._AMPLIACAO, self._AMPLIACAO)
            self._imagem = self._pagina.get_pixmap(
                matrix=escala, colorspace=pymupdf.csGRAY, alpha=False
            )
        imagem = self._imagem
        x0, x1 = (round(x * self._AMPLIACAO) for x in traco[:2])
        x0, x1 = max(0, x0), min(imagem.width, x1)
        meio = round(traco[2] * self._AMPLIACAO)
        if x1 <= x0 or meio < 4 or meio + 12 >= imagem.height:
            return False
        pontos = imagem.samples_mv
        linhas = [
            bytes(pontos[y * imagem.stride + x0 : y * imagem.stride + x1])
            for y in range(meio - 4, meio + 13)
        ]
        limite = max(map(max, linhas)) - 25
        tinta = [sum(p < limite for p in x) / len(x) for x in linhas]
        # O texto sozinho deixa claros entre as letras; o risco, não. E a letra
        # riscada continua abaixo do traço, o que não ocorre no sublinhado.
        return max(tinta[:9]) >= 0.93 and max(tinta[7:]) >= 0.08


def _linhas_brutas(
    pagina: Any, tracos: Sequence[Traco]
) -> Iterable[tuple[bool, list[_Caractere]]]:
    """Linhas na ordem do arquivo, com a indicação de texto horizontal."""
    visivel = _Visiveis(pagina)
    for bloco in pagina.get_text("rawdict", flags=_OPCOES)["blocks"]:
        for linha in bloco.get("lines", ()):
            y0, y1 = linha["bbox"][1], linha["bbox"][3]
            proximos = [t for t in tracos if y0 <= t[2] <= y1]
            caracteres = []
            for trecho in linha["spans"]:
                negrito = bool(trecho["flags"] & _NEGRITO)
                for c in trecho["chars"]:
                    texto = _SUBSTITUIR.get(c["c"], c["c"])
                    if not texto or not texto.isprintable():
                        continue
                    largura = (c["bbox"][2] - c["bbox"][0]) / (trecho["size"] or 1)
                    certo = corrigir_ligadura(texto, trecho["font"], largura)
                    risco = any(visivel(t) for t in _riscos(c["bbox"], proximos))
                    caracteres.append(
                        _Caractere(
                            texto=certo,
                            caixa=c["bbox"],
                            base=c["origin"][1],
                            riscado=risco,
                            negrito=negrito,
                            ganho=contar_letras(certo) - contar_letras(texto),
                        )
                    )
            if caracteres:
                yield linha["dir"][0] > 0.99, caracteres


def _reunir(
    brutas: Iterable[tuple[bool, list[_Caractere]]],
) -> list[list[_Caractere]]:
    """Junta pedaços vizinhos da mesma linha visual.

    O DOU justifica o texto separando as palavras. A ordem do arquivo é
    mantida, para não misturar colunas.
    """
    linhas: list[list[_Caractere]] = []
    anterior_horizontal = False
    for horizontal, caracteres in brutas:
        if linhas and horizontal and anterior_horizontal:
            ultimo, primeiro = linhas[-1][-1], caracteres[0]
            mesma_base = abs(ultimo.base - primeiro.base) < _MESMA_LINHA
            if mesma_base and primeiro.caixa[0] >= ultimo.caixa[2] - _MESMA_LINHA:
                linhas[-1].extend(caracteres)
                continue
        linhas.append(list(caracteres))
        anterior_horizontal = horizontal
    return linhas


def _trechos(caracteres: Sequence[_Caractere]) -> tuple[Trecho, ...]:
    """Agrupa por risco; põe espaço onde há afastamento entre letras."""
    partes: list[tuple[str, bool]] = []
    anterior: _Caractere | None = None
    for c in caracteres:
        if anterior is not None and not anterior.texto.isspace():
            afastado = c.caixa[0] - anterior.caixa[2]
            altura = c.caixa[3] - c.caixa[1]
            if not c.texto.isspace() and afastado > 0.18 * altura:
                partes.append((" ", partes[-1][1]))
        # O espaço acompanha o texto anterior, para não partir o trecho. O
        # ordinal também: seu sublinhado cai à meia altura e parece risco.
        neutro = c.texto.isspace() or c.texto in "ºª°"
        risco = partes[-1][1] if neutro and partes else c.riscado
        partes.append((c.texto, risco))
        anterior = c
    trechos: list[Trecho] = []
    for texto, risco in partes:
        if trechos and trechos[-1].riscado == risco:
            trechos[-1] = Trecho(trechos[-1].texto + texto, risco)
        else:
            trechos.append(Trecho(texto, risco))
    return tuple(trechos)


def _linha(caracteres: Sequence[_Caractere], numero: int) -> Linha:
    visiveis = [c for c in caracteres if not c.texto.isspace()]
    return Linha(
        trechos=_trechos(caracteres),
        x=visiveis[0].caixa[0],
        y=visiveis[0].base,
        pagina=numero,
        negrito=all(c.negrito for c in visiveis),
    )


def _dentro(c: _Caractere, caixa: Caixa) -> bool:
    x, y = (c.caixa[0] + c.caixa[2]) / 2, (c.caixa[1] + c.caixa[3]) / 2
    return caixa[0] <= x <= caixa[2] and caixa[1] <= y <= caixa[3]


def _celula(caracteres: Sequence[_Caractere]) -> Celula:
    trechos: list[Trecho] = []
    for linha in _reunir([(True, [c]) for c in caracteres]):
        if trechos:
            trechos.append(Trecho(" ", trechos[-1].riscado))
        trechos.extend(_trechos(linha))
    return tuple(trechos)


def _montar_tabela(
    tabela: Any, caracteres: Sequence[_Caractere], numero: int
) -> Linha | None:
    """Tabela com os mesmos caracteres do texto; None se não for segura."""
    linhas = []
    usados = 0
    for linha in tabela.rows:
        celulas = []
        for caixa in linha.cells:
            conteudo = [c for c in caracteres if caixa and _dentro(c, caixa)]
            usados += sum(not c.texto.isspace() for c in conteudo)
            celulas.append(_celula(conteudo))
        if any(celulas):
            linhas.append(tuple(celulas))
    visiveis = sum(not c.texto.isspace() for c in caracteres)
    colunas = {j for linha in linhas for j, c in enumerate(linha) if c}
    if len(linhas) < 2 or len(colunas) < 2 or usados != visiveis:
        return None
    x, y = tabela.bbox[0], tabela.bbox[1]
    return Linha((), x, y, numero, tabela=tuple(linhas))


def _pode_ter_tabela(horizontais: Sequence[Traco], verticais: Sequence[Traco]) -> bool:
    """Evita a busca de tabelas, que é lenta, em página sem grade."""
    return (
        len({round(t[2]) for t in horizontais}) >= 3
        and len({round(t[2]) for t in verticais}) >= 3
    )


def _ler_pagina(pagina: Any, numero: int) -> Pagina:
    horizontais, verticais, bordas = _segmentos(pagina)
    linhas = _reunir(_linhas_brutas(pagina, horizontais))
    linhas = [x for x in linhas if any(not c.texto.isspace() for c in x)]
    tabelas: list[tuple[Caixa, Linha]] = []
    if linhas and _pode_ter_tabela([*horizontais, *bordas], verticais):
        # Sem o modelo de leiaute, que é lento e varia com a posição na página.
        for tabela in pagina.find_tables(use_layout=False).tables:
            caixa: Caixa = tuple(tabela.bbox)
            dentro = [c for linha in linhas for c in linha if _dentro(c, caixa)]
            montada = _montar_tabela(tabela, dentro, numero)
            if montada:
                tabelas.append((caixa, montada))

    saida: list[Linha] = []
    colocadas: set[int] = set()
    for caracteres in linhas:
        restantes = caracteres
        for i, (caixa, tabela) in enumerate(tabelas):
            fora = [c for c in restantes if not _dentro(c, caixa)]
            if len(fora) < len(restantes) and i not in colocadas:
                colocadas.add(i)
                saida.append(tabela)
            restantes = fora
        if any(not c.texto.isspace() for c in restantes):
            saida.append(_linha(restantes, numero))

    letras = contar_letras(pagina.get_text("text", flags=_OPCOES))
    # As ligaduras corrigidas mudam a conta: "/" não era letra e "ti" são duas.
    letras += sum(c.ganho for linha in linhas for c in linha)
    return Pagina(
        numero=numero,
        linhas=tuple(saida),
        sem_texto=_precisa_ocr(pagina, letras),
        letras=letras,
        altura=float(pagina.rect.height),
    )


def _precisa_ocr(pagina: Any, letras: int) -> bool:
    """Página com pouco texto e coberta por imagem, ou desenhada em traços."""
    if letras >= 200:
        return False
    area = abs(pagina.rect.get_area()) or 1.0
    coberta = sum(
        abs((pymupdf.Rect(i["bbox"]) & pagina.rect).get_area())
        for i in pagina.get_image_info()
    )
    if coberta / area > 0.4:
        return True
    return letras < 30 and (coberta / area > 0.02 or len(pagina.get_drawings()) > 100)


def ler_pdf(caminho: Path) -> tuple[Pagina, ...]:
    """Lê todas as páginas do arquivo."""
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(caminho) as documento:
        return tuple(_ler_pagina(p, i) for i, p in enumerate(documento, start=1))


def imagem_da_pagina(caminho: Path, numero: int, pontos: int = 300) -> bytes:
    """Página em PNG, para leitura por OCR."""
    with pymupdf.open(caminho) as documento:
        mapa = documento[numero - 1].get_pixmap(
            dpi=pontos, colorspace=pymupdf.csGRAY, alpha=False
        )
        return bytes(mapa.tobytes("png"))
