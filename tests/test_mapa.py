import json
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from exemplos import ATO_1020, ORIENTACAO_3
from previc.catalogo import gravar_atos, gravar_falhas
from previc.cli import ATOS, FALHAS, main
from previc.converter import caminho_md
from previc.mapa import dados_do_mapa, estado, gerar
from previc.modelo import Ato, Falha

DOC = ATO_1020.documentos[0]


def _ato(identificador: str, baixado: bool = False, **campos: Any) -> Ato:
    doc = DOC
    if baixado:
        doc = replace(DOC, caminho=f"fonte/{identificador}.pdf", sha256="0" * 64)
    ato = replace(ATO_1020, id=identificador, documentos=(doc,))
    return replace(ato, **campos)


@pytest.fixture
def cenario(tmp_path: Path) -> tuple[Path, tuple[Ato, ...], tuple[Falha, ...]]:
    convertido = _ato("bn1", baixado=True, ementa="Fecha </script><b>x</b>")
    baixado = _ato("bn2", baixado=True, divergencia="o título indica 2002")
    pendente = _ato("bn4", documentos=(), ausente=True)
    atos = (convertido, baixado, _ato("bn3"), pendente, ORIENTACAO_3)
    for ato in (convertido, baixado):
        pdf = tmp_path / ato.documentos[0].caminho
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF")
    md = tmp_path / caminho_md(convertido, convertido.documentos[0])
    md.parent.mkdir(parents=True)
    md.write_text("x", encoding="utf-8")
    falhas = (
        Falha("bn4", "", "baixar", "sem PDF na fonte"),
        Falha("planilha", "", "catalogar", "não é PDF"),
    )
    return tmp_path, atos, falhas


type Cenario = tuple[Path, tuple[Ato, ...], tuple[Falha, ...]]


def _embutidos(pagina: str) -> dict[str, Any]:
    achado = re.search(r'<script id="dados"[^>]*>(.*?)</script>', pagina, re.DOTALL)
    assert achado
    dados: dict[str, Any] = json.loads(achado[1])
    return dados


def test_estados(cenario: Cenario) -> None:
    raiz, atos, falhas = cenario
    assert [estado(raiz, a, falhas) for a in atos] == [
        "convertido",
        "baixado",
        "nao-baixado",
        "pendente",
        "nao-baixado",
    ]


def test_totais_fecham_com_o_catalogo(cenario: Cenario) -> None:
    raiz, atos, falhas = cenario
    dados = dados_do_mapa(raiz, atos, falhas)
    assert sum(dados["totais"].values()) == len(atos) == len(dados["atos"])
    assert dados["totais"] == Counter(a["estado"] for a in dados["atos"])


def test_fechamento_de_script_na_ementa_e_escapado(cenario: Cenario) -> None:
    pagina = gerar(*cenario).read_text(encoding="utf-8")
    assert "Fecha </script>" not in pagina
    ementas = [a["ementa"] for a in _embutidos(pagina)["atos"]]
    assert "Fecha </script><b>x</b>" in ementas


def test_nao_ha_recurso_externo(cenario: Cenario) -> None:
    pagina = gerar(*cenario).read_text(encoding="utf-8")
    codigo = re.sub(r'<script id="dados".*?</script>', "", pagina, flags=re.DOTALL)
    assert not re.search(r"https?://|@import|url\(", codigo)
    assert "innerHTML" not in codigo


def test_links_relativos_existem(cenario: Cenario) -> None:
    raiz, _, _ = cenario
    mapa = gerar(*cenario)
    assert mapa == raiz / "docs" / "mapa_acervo.html"
    dados = _embutidos(mapa.read_text(encoding="utf-8"))
    destinos = [a[k] for a in dados["atos"] for k in ("md", "pdf") if a[k]]
    assert len(destinos) == 3
    assert all((mapa.parent / d).resolve().exists() for d in destinos)


def test_mapa_e_reprodutivel(cenario: Cenario) -> None:
    antes = gerar(*cenario).read_bytes()
    assert gerar(*cenario).read_bytes() == antes


def test_pendencias_e_divergencias_sao_listadas(cenario: Cenario) -> None:
    dados = dados_do_mapa(*cenario)
    por_id = {a["id"]: a for a in dados["atos"]}
    assert por_id["bn4"]["pendencias"] == ["sem PDF na fonte"]
    assert por_id["bn4"]["ausente"]
    assert por_id["bn2"]["divergencia"] == "o título indica 2002"
    # Pendência de item que não virou ato também precisa aparecer.
    assert dados["avulsas"] == ["não é PDF"]


def test_comando_mapa(cenario: Cenario, capsys: pytest.CaptureFixture[str]) -> None:
    raiz, atos, falhas = cenario
    gravar_atos(raiz / ATOS, atos)
    gravar_falhas(raiz / FALHAS, falhas)
    assert main(["--raiz", str(raiz), "mapa"]) == 0
    assert "mapa_acervo.html" in capsys.readouterr().out


def test_pendencia_de_apoio_informa_que_o_texto_principal_existe(
    tmp_path: Path,
) -> None:
    apoio = replace(DOC, id="9", descricao="Relatório", papel="apoio")
    ato = _ato("bn1", baixado=True)
    ato = replace(ato, documentos=(*ato.documentos, apoio))
    dados = dados_do_mapa(tmp_path, [ato], [Falha("bn1", "9", "baixar", "HTTP 403")])
    assert dados["atos"][0]["pendencias"] == [
        "O texto do ato está no acervo; falta só o documento “Relatório”: HTTP 403"
    ]
