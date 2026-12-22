import subprocess
from pathlib import Path

import pytest

from exemplos import ATO_1020
from fabrica_pdf import Folha
from previc.converter import caminho_md, converter_ato
from previc.ocr import ErroOcr, Ocr, corrigir, localizar
from test_converter import _baixado, _folha


@pytest.mark.parametrize(
    ("lido", "certo"),
    [
        ("Ill - renda", "III - renda"),
        ("|V - prazo", "IV - prazo"),
        ("Vl — taxa", "VI — taxa"),
        ("8 3º O plano", "§ 3º O plano"),
        ("$ 1º O plano", "§ 1º O plano"),
        ("início\nll - fim", "início\nII - fim"),
        # Não inventa correção.
        ("LL. Na intenção", "LL. Na intenção"),
        ("8 planos de benefícios", "8 planos de benefícios"),
        ("Ilha - texto", "Ilha - texto"),
        ("11 - onze", "11 - onze"),
    ],
)
def test_corrigir_erros_sistematicos(lido: str, certo: str) -> None:
    assert corrigir(lido) == certo


class OcrFalso:
    def __init__(self, texto: str) -> None:
        self.texto = texto
        self.chamadas = 0

    def pagina(self, imagem_png: bytes) -> str:
        assert imagem_png.startswith(b"\x89PNG")
        self.chamadas += 1
        return self.texto


def _mista() -> Folha:
    folha = _folha("Art. 1º Texto do arquivo.")
    folha.nova()
    folha.imagem()
    return folha


def _converter(pasta: Path, folha: Folha, texto: str) -> tuple[str, OcrFalso]:
    ato = _baixado(pasta, ATO_1020, folha)
    ocr = OcrFalso(texto)
    assert converter_ato(pasta, ato, ocr) == ()
    md = pasta / caminho_md(ato, ato.documentos[0])
    return md.read_text(encoding="utf-8"), ocr


def test_so_paginas_sem_texto_passam_por_ocr(tmp_path: Path) -> None:
    lido = "Art. 2º Texto\nlido da imagem.\n8 1º Regra.\n\nCAPÍTULO II\n\nFim_1."
    md, ocr = _converter(tmp_path, _mista(), corrigir(lido))
    assert ocr.chamadas == 1
    assert 'extracao: "texto e ocr"' in md
    assert md.endswith(
        "**Art. 1º** Texto do arquivo.\n\n**Art. 2º** Texto lido da imagem.\n\n"
        "§ 1º Regra.\n\n## CAPÍTULO II\n\nFim\\_1.\n"
    )


def test_ocr_avisa_que_nao_detecta_risco(tmp_path: Path) -> None:
    md, _ = _converter(tmp_path, _mista(), "Texto")
    assert 'redacao_anterior: "não verificável nas páginas lidas por OCR"' in md
    assert "> Texto lido por OCR" in md


def test_texto_comum_nao_recebe_aviso_de_ocr(tmp_path: Path) -> None:
    md, ocr = _converter(tmp_path, _folha(), "x")
    assert ocr.chamadas == 0
    assert "OCR" not in md


def test_imagem_sem_texto_reconhecido_nao_fica_pendente(tmp_path: Path) -> None:
    md, _ = _converter(tmp_path, _mista(), "  \n")
    assert "Página 2: imagem sem texto reconhecido" in md


def test_pagina_em_branco_nao_e_pendencia(tmp_path: Path) -> None:
    folha = _folha()
    folha.nova()
    ato = _baixado(tmp_path, ATO_1020, folha)
    assert converter_ato(tmp_path, ato) == ()


def test_erro_do_tesseract_vira_falha(tmp_path: Path) -> None:
    class Quebrado:
        def pagina(self, imagem_png: bytes) -> str:
            del imagem_png
            raise ErroOcr("Tesseract: idioma por ausente")

    ato = _baixado(tmp_path, ATO_1020, _mista())
    (falha,) = converter_ato(tmp_path, ato, Quebrado())
    assert "idioma por ausente" in falha.motivo


def test_chamada_do_tesseract(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list[list[str]] = []

    def executar(comando: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        chamadas.append(comando)
        erro = len(chamadas) == 2
        return subprocess.CompletedProcess(
            comando, int(erro), "Ill - ação".encode(), b"falhou"
        )

    monkeypatch.setattr(subprocess, "run", executar)
    ocr = Ocr(Path("tess.exe"), Path("dados"))
    assert ocr.pagina(b"x") == "III - ação"
    assert chamadas[0][1:5] == ["stdin", "stdout", "-l", "por"]
    assert "dados" in chamadas[0]
    with pytest.raises(ErroOcr, match="falhou"):
        ocr.pagina(b"x")


def test_localizar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "vazio"))
    monkeypatch.delenv("PREVIC_TESSDATA", raising=False)
    monkeypatch.setenv("PREVIC_TESSERACT", str(tmp_path / "nao-existe.exe"))
    assert localizar() is None
    programa = tmp_path / "tess.exe"
    programa.touch()
    monkeypatch.setenv("PREVIC_TESSERACT", str(programa))
    achado = localizar()
    assert achado is not None
    assert achado.executavel == programa
