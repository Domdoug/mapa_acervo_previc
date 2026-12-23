import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from falsos import DADOS, ClienteFalso
from previc.baixar import baixar
from previc.banco_central import API, ErroBancoCentral, ato_da_norma
from previc.complementares import ErroComplementares, coletar, ler_entradas
from previc.converter import caminho_md, converter_ato

RESPOSTA = (DADOS / "banco_central.json").read_bytes()
LISTA = '[[banco_central]]\ntipo = "Resolução CMN"\nnumero = "4.963"\n'


def _dados(**campos: Any) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(RESPOSTA.decode("utf-8-sig"))
    dados["conteudo"][0].update(campos)
    return dados


def _lista(tmp_path: Path, texto: str = LISTA) -> Path:
    arquivo = tmp_path / "fontes.toml"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


def test_ato_traz_situacao_e_quem_revogou() -> None:
    ato = ato_da_norma(_dados(), "Resolução CMN", "4963")
    assert ato.titulo == "Resolução CMN nº 4.963, de 25 de novembro de 2021"
    # A hora vem em UTC no campo Data; vale o dia de Brasília.
    assert (ato.data, ato.ano, ato.numero) == ("2021-11-25", 2021, "4963")
    assert ato.situacao == "revogado"
    assert ato.relacoes[0].tipo == "revogada"
    assert ato.relacoes[0].alvo_titulo == (
        "Resolução CMN n° 5.272/2025 - Revogação total a partir de 2/2/2026"
    )
    assert ato.url.startswith("https://www.bcb.gov.br/estabilidadefinanceira/")


@pytest.mark.parametrize(
    ("atualizacoes", "situacao"),
    [
        (None, "vigente"),
        ("Resolução CMN n° 5.300/2026 - Altera: art. 3º.;#", "alterado"),
        ("Resolução CMN n° 5.300/2026 - Revogação parcial: art. 3º.;#", "alterado"),
    ],
)
def test_situacao_sem_revogacao(atualizacoes: str | None, situacao: str) -> None:
    dados = _dados(Revogado=False, Atualizacoes=atualizacoes)
    ato = ato_da_norma(dados, "Resolução CMN", "4963")
    assert ato.situacao == situacao
    assert all(r.tipo == "alterada" for r in ato.relacoes)


def test_nova_versao_muda_o_endereco_para_baixar_de_novo() -> None:
    urls = {
        ato_da_norma(_dados(VersaoNormativo=v), "Resolução CMN", "4963")
        .documentos[0]
        .url
        for v in (2.0, 3.0)
    }
    assert len(urls) == 2


@pytest.mark.parametrize("dados", [{}, {"conteudo": []}, {"conteudo": [{}]}])
def test_norma_nao_encontrada(dados: dict[str, Any]) -> None:
    with pytest.raises(ErroBancoCentral, match="4963"):
        ato_da_norma(dados, "Resolução CMN", "4963")


def test_da_lista_ao_markdown(tmp_path: Path) -> None:
    ficha = json.loads(RESPOSTA.decode("utf-8-sig"))
    cliente = ClienteFalso({API: RESPOSTA})
    atos, falhas = coletar(cliente, ler_entradas(_lista(tmp_path)))
    assert (len(atos), falhas) == (1, ())
    cliente.arquivos[atos[0].documentos[0].url] = json.dumps(ficha).encode()
    (ato,), pendencias = baixar(cliente, tmp_path, atos, date(2026, 12, 22))
    assert pendencias == ()
    assert ato.documentos[0].caminho.endswith(".html")
    assert converter_ato(tmp_path, ato) == ()
    texto = (tmp_path / caminho_md(ato, ato.documentos[0])).read_text("utf-8")
    assert 'situacao: "revogado"' in texto
    assert 'versao_texto: "texto do site do Banco Central, versão 2"' in texto
    assert "[Página original](" in texto
    assert "color" not in texto
    corpo = texto.split("RESOLUÇÃO CMN Nº 4.963", 1)[1].split("\n\n")[1:]
    assert corpo == [
        "Documento normativo revogado, a partir de 2/2/2026.",
        "## CAPÍTULO I – DO OBJETO",
        "**Art. 1º** Os recursos dos regimes próprios devem ser aplicados:",
        "I - com segurança;",
        "~~II - texto antigo;~~",
        "~~III - outro antigo;~~\n",
    ]


@pytest.mark.parametrize(
    "texto",
    ["<p>Art. 1º</p><table><tr><td>x</td></tr></table>", "<p>a</p>Solto sem parágrafo"],
)
def test_texto_que_seria_perdido_vira_pendencia(tmp_path: Path, texto: str) -> None:
    ato = ato_da_norma(_dados(), "Resolução CMN", "4963")
    resposta = json.dumps(_dados(Texto=texto)).encode()
    cliente = ClienteFalso({ato.documentos[0].url: resposta})
    (ato,), _ = baixar(cliente, tmp_path, [ato], date(2026, 12, 22))
    assert len(converter_ato(tmp_path, ato)) == 1


def test_resposta_estranha_no_download_vira_pendencia(tmp_path: Path) -> None:
    ato = ato_da_norma(_dados(), "Resolução CMN", "4963")
    cliente = ClienteFalso({ato.documentos[0].url: b"<html>manutencao</html>"})
    _, falhas = baixar(cliente, tmp_path, [ato], date(2026, 12, 22))
    assert "Banco Central" in falhas[0].motivo
    assert not (tmp_path / "fonte").exists()


def test_lista_exige_numero(tmp_path: Path) -> None:
    lista = _lista(tmp_path, '[[banco_central]]\ntipo = "Resolução CMN"\n')
    with pytest.raises(ErroComplementares, match="numero"):
        ler_entradas(lista)


@pytest.mark.parametrize(
    "texto",
    [
        "<s><p>Antigo.</p></s><p>Novo.</p>",
        '<div style="TEXT-DECORATION: LINE-THROUGH"><p>Antigo.</p></div><p>Novo.</p>',
    ],
)
def test_risco_no_elemento_de_fora_alcanca_o_paragrafo(
    tmp_path: Path, texto: str
) -> None:
    ato = ato_da_norma(_dados(), "Resolução CMN", "4963")
    resposta = json.dumps(_dados(Texto=texto)).encode()
    cliente = ClienteFalso({ato.documentos[0].url: resposta})
    (ato,), _ = baixar(cliente, tmp_path, [ato], date(2026, 12, 22))
    assert converter_ato(tmp_path, ato) == ()
    md = (tmp_path / caminho_md(ato, ato.documentos[0])).read_text("utf-8")
    assert md.endswith("~~Antigo.~~\n\nNovo.\n")


def test_data_em_formato_inesperado_tem_mensagem_clara() -> None:
    with pytest.raises(ErroBancoCentral, match="data"):
        ato_da_norma(_dados(DataTexto="2021-11-25"), "Resolução CMN", "4963")
