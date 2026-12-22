from pathlib import Path

from fabrica_pdf import Folha
from previc.pdf import Linha, Pagina, corrigir_ligadura, ler_pdf


def _ler(folha: Folha, pasta: Path) -> tuple[Pagina, ...]:
    return ler_pdf(folha.salvar(pasta / "x.pdf"))


def _texto(linha: Linha, riscado: bool | None = None) -> str:
    partes = [t.texto for t in linha.trechos if riscado in (None, t.riscado)]
    return "".join(partes).strip()


def test_risco_por_retangulo_e_por_linha(tmp_path: Path) -> None:
    folha = Folha()
    for y, retangulo in ((100, True), (130, False)):
        fim = folha.texto(60, y, "Vale ate ")
        fim = folha.riscado(fim, y, "30 de junho", retangulo)
        folha.texto(fim, y, " 31 de agosto")
    (pagina,) = _ler(folha, tmp_path)
    assert len(pagina.linhas) == 2
    for linha in pagina.linhas:
        assert _texto(linha, riscado=True) == "30 de junho"
        assert "31 de agosto" in _texto(linha, riscado=False)


def test_sublinhado_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Texto sublinhado")
    folha.pagina.draw_line((60, 101.5), (fim, 101.5))
    folha.pagina.draw_line((60, 89), (fim, 89))
    (pagina,) = _ler(folha, tmp_path)
    assert _texto(pagina.linhas[0], riscado=True) == ""


def test_palavras_soltas_na_mesma_altura_formam_uma_linha(tmp_path: Path) -> None:
    folha = Folha()
    for x, palavra in ((60, "Previdencia"), (150, "bem"), (200, "como")):
        folha.texto(x, 100, palavra)
    folha.texto(60, 114, "normas")
    (pagina,) = _ler(folha, tmp_path)
    assert [_texto(x) for x in pagina.linhas] == ["Previdencia bem como", "normas"]


def test_negrito(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 100, "TITULO", negrito=True)
    folha.texto(60, 130, "corpo")
    (pagina,) = _ler(folha, tmp_path)
    assert [x.negrito for x in pagina.linhas] == [True, False]


def test_tabela_com_risco_na_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 80, "Antes")
    folha.grade(60, 100, [["Prazo", "Taxa"], ["1", "6,58"], ["2", ""]])
    folha.riscado(210, 154, "6,23")
    folha.texto(60, 200, "Depois")
    (pagina,) = _ler(folha, tmp_path)
    antes, tabela, depois = pagina.linhas
    assert (_texto(antes), _texto(depois)) == ("Antes", "Depois")
    celulas = [["".join(t.texto for t in c) for c in r] for r in tabela.tabela]
    assert celulas == [["Prazo", "Taxa"], ["1", "6,58"], ["2", "6,23"]]
    assert [t.riscado for t in tabela.tabela[2][1]] == [True]
    assert not any(t.riscado for t in tabela.tabela[1][1])


def test_moldura_de_uma_celula_continua_texto(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Texto em moldura"]], largura=300)
    (pagina,) = _ler(folha, tmp_path)
    assert pagina.linhas[0].tabela == ()
    assert _texto(pagina.linhas[0]) == "Texto em moldura"


def test_pagina_digitalizada_e_pagina_em_branco(tmp_path: Path) -> None:
    folha = Folha()
    folha.imagem()
    folha.nova()
    digitalizada, em_branco = _ler(folha, tmp_path)
    assert digitalizada.sem_texto
    assert not em_branco.sem_texto


def test_imagem_com_texto_suficiente_nao_pede_ocr(tmp_path: Path) -> None:
    folha = Folha()
    folha.imagem()
    folha.linhas(100, *["Texto que cobre a pagina digitalizada por inteiro"] * 10)
    (pagina,) = _ler(folha, tmp_path)
    assert not pagina.sem_texto


def test_ligadura_fi_gravada_como_outra_letra() -> None:
    assert corrigir_ligadura("R", "Calibri", 0.525) == "fi"
    assert corrigir_ligadura("#", "Calibri", 0.529) == "fi"
    assert corrigir_ligadura("R", "Calibri", 0.543) == "R"
    assert corrigir_ligadura("R", "Calibri-Bold", 0.558) == "R"
    assert corrigir_ligadura("#", "Calibri", 0.498) == "#"


def test_ligadura_ti_gravada_como_barra() -> None:
    # Em alguns PDFs do SEI, "ti" em Calibri vem como "/", porém mais largo.
    assert corrigir_ligadura("/", "Calibri", 0.55) == "ti"
    assert corrigir_ligadura("/", "ABCDEF+Calibri-Bold", 0.56) == "ti"
    assert corrigir_ligadura("/", "Calibri", 0.39) == "/"
    assert corrigir_ligadura("/", "Courier", 0.60) == "/"
    assert corrigir_ligadura("a", "Calibri", 0.55) == "a"


def test_ordinal_sublinhado_acompanha_o_texto_vizinho(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Art. 1")
    fim = folha.riscado(fim, 100, "º")
    folha.texto(fim, 100, " Regra")
    folha.riscado(60, 130, "Art. 2º Regra antiga")
    (pagina,) = _ler(folha, tmp_path)
    assert _texto(pagina.linhas[0], riscado=True) == ""
    assert _texto(pagina.linhas[1], riscado=True) == "Art. 2º Regra antiga"
