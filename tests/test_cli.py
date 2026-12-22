import io
import sys
from pathlib import Path

import pytest

from fabrica_pdf import Folha
from falsos import DADOS, ClienteFalso, resposta_busca_normas
from previc.busca_normas import converter_registro
from previc.catalogo import ler_atos, ler_falhas
from previc.cli import ATOS, FALHAS, main
from previc.modelo import Ato


def _catalogar(raiz: Path, cliente: ClienteFalso) -> int:
    argumentos = ["--raiz", str(raiz), "catalogar", "--origem", "busca-normas"]
    return main(argumentos, cliente=cliente)


def test_catalogar_grava_e_informa_mudancas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cliente = ClienteFalso(busca_normas=resposta_busca_normas())
    assert _catalogar(tmp_path, cliente) == 0
    assert len(ler_atos(tmp_path / "catalogo" / "atos.jsonl")) == 7
    assert "7 incluídos" in capsys.readouterr().out
    assert _catalogar(tmp_path, cliente) == 0
    assert "0 incluídos, 0 alterados, 0 ausentes" in capsys.readouterr().out


def test_portal_fora_do_ar_preserva_catalogo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    antes = (tmp_path / "catalogo" / "atos.jsonl").read_bytes()
    assert _catalogar(tmp_path, ClienteFalso()) == 2
    assert (tmp_path / "catalogo" / "atos.jsonl").read_bytes() == antes
    assert "sem resposta" in capsys.readouterr().err


def test_sem_comando_mostra_ajuda_e_nao_acessa_rede(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cliente = ClienteFalso()
    assert main([], cliente=cliente) == 0
    assert "catalogar" in capsys.readouterr().out
    assert cliente.pedidos == []


def test_saida_em_cp1252_nao_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saida = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(saida, "cp1252"))
    cliente = ClienteFalso(busca_normas=resposta_busca_normas())
    assert _catalogar(tmp_path / "ação→", cliente) == 0
    sys.stdout.flush()
    assert "incluídos" in saida.getvalue().decode("utf-8")


PDFS = {
    d.url: b"%PDF-1.5 " + d.id.encode()
    for r in resposta_busca_normas()["data"]
    for d in converter_registro(r).documentos
}


def _baixar(raiz: Path, *opcoes: str, arquivos: dict[str, bytes] | None = None) -> int:
    cliente = ClienteFalso(PDFS if arquivos is None else arquivos)
    return main(["--raiz", str(raiz), "baixar", *opcoes], cliente=cliente)


def test_baixar_com_filtro_atualiza_catalogo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    filtro = ("--tipo", "portaria previc", "--numero", "1020", "--ano", "2026")
    assert _baixar(tmp_path, *filtro) == 0
    baixados = [a.id for a in ler_atos(tmp_path / ATOS) if _tem_pdf(a)]
    assert baixados == ["bn2265"]
    assert _baixar(tmp_path, *filtro, arquivos={}) == 0
    assert "1 já baixados" in capsys.readouterr().out


def _tem_pdf(ato: Ato) -> bool:
    return any(d.sha256 for d in ato.documentos)


def test_baixar_tudo_registra_pendencia_e_depois_a_retira(tmp_path: Path) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    assert _baixar(tmp_path, "--ano", "2026", arquivos={}) == 1
    assert len(ler_falhas(tmp_path / FALHAS)) == 2
    assert _baixar(tmp_path) == 1
    # Resta só a Portaria 208/2019, que não tem PDF no portal.
    assert [f.ato_id for f in ler_falhas(tmp_path / FALHAS)] == ["bn1555"]


def test_filtro_sem_resultado_avisa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    assert _baixar(tmp_path, "--numero", "999999") == 2
    assert "Nenhum ato" in capsys.readouterr().err


FONTE = "https://mps.test/orientacoes"


def _com_fonte(raiz: Path) -> bytes:
    (raiz / "fontes_complementares.toml").write_text(
        f'[[pagina]]\nurl = "{FONTE}"\ntipo = "Orientação MPS"\norgao = "MPS"\n',
        encoding="utf-8",
    )
    return (DADOS / "orientacoes.html").read_bytes()


def test_catalogar_todas_as_origens(tmp_path: Path) -> None:
    html = _com_fonte(tmp_path)
    cliente = ClienteFalso({FONTE: html}, resposta_busca_normas())
    assert main(["--raiz", str(tmp_path), "catalogar"], cliente=cliente) == 0
    assert len(ler_atos(tmp_path / ATOS)) == 9


def test_uma_fonte_fora_do_ar_nao_impede_a_outra(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    html = _com_fonte(tmp_path)
    cliente = ClienteFalso({FONTE: html})
    assert main(["--raiz", str(tmp_path), "catalogar"], cliente=cliente) == 2
    atos = ler_atos(tmp_path / ATOS)
    assert len(atos) == 2
    assert not any(a.ausente for a in atos)
    assert "Busca-Normas" in capsys.readouterr().err


def test_ato_avulso_que_ja_existe_no_busca_normas_gera_aviso(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "fontes_complementares.toml").write_text(
        '[[ato]]\nurl = "https://x.test/a.pdf"\ntipo = "Portaria Previc"\n'
        'orgao = "Previc"\n'
        'titulo = "Portaria Previc nº 1.020, de 15 de dezembro de 2026"\n',
        encoding="utf-8",
    )
    cliente = ClienteFalso(busca_normas=resposta_busca_normas())
    main(["--raiz", str(tmp_path), "catalogar"], cliente=cliente)
    assert "já está no Busca-Normas" in capsys.readouterr().err


def test_converter_so_o_que_foi_baixado(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folha = Folha()
    folha.texto(60, 100, "Art. 1º Texto.")
    pdf = folha.salvar(tmp_path / "modelo.pdf").read_bytes()
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    arquivos = dict.fromkeys(PDFS, pdf)
    _baixar(tmp_path, "--ano", "2026", arquivos=arquivos)
    assert main(["--raiz", str(tmp_path), "converter"]) == 0
    assert len(list(tmp_path.rglob("*.md"))) == 2
    assert "2 atos" in capsys.readouterr().out


def test_converter_registra_pendencia(tmp_path: Path) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    _baixar(tmp_path, "--numero", "1020")
    argumentos = ["--raiz", str(tmp_path), "converter", "--numero", "1020"]
    assert main(argumentos) == 1
    (falha,) = ler_falhas(tmp_path / FALHAS)
    assert (falha.ato_id, falha.etapa) == ("bn2265", "converter")


def test_converter_sem_nada_baixado_avisa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    assert main(["--raiz", str(tmp_path), "converter"]) == 2
    assert "previc baixar" in capsys.readouterr().err
