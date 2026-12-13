"""Rotina agendada (melhoria 6): conversão do parquet do Scimago."""

import csv

import pytest

from tools.journals import db as jdb
from tools.journals.rotina import ano_scimago_no_banco, parquet_para_csvs


def test_parquet_para_csvs(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    t = pa.table({
        "year": [2024.0, 2025.0], "issn": ["14726920", "14726920, 00000000"],
        "title": ["BMC Medical Education"] * 2, "sjr": [1.0, 1.2],
        "sjr_best_quartile": ["Q1", "Q1"], "h_index": [100.0, 110.0],
        "categories": ["Education (Q1)", "Education (Q1); Medicine (miscellaneous) (Q2)"],
    })
    pq.write_table(t, tmp_path / "s.parquet")
    ano, cats, sjr = parquet_para_csvs(tmp_path / "s.parquet", tmp_path)
    assert ano == 2025
    linhas = list(csv.DictReader(open(cats)))
    assert {"issn": "1472-6920", "categoria": "Medicine (miscellaneous)", "quartil": "Q2", "ano": "2025"} in linhas
    assert len(list(csv.DictReader(open(sjr)))) == 2


def test_ano_scimago_no_banco(tmp_path):
    conn = jdb.connect(tmp_path / "b.db")
    jdb.init_db(conn)
    assert ano_scimago_no_banco(conn) == 0


def test_faxina_corrige_a_revista_trocada_uma_vez(tmp_path):
    from tools.journals.faxina import rodar
    conn = jdb.connect(tmp_path / "b.db")
    jdb.init_db(conn)
    conn.execute("INSERT INTO curados (origem, titulo, issn_l) VALUES "
                 "('briefing-area22', 'International Journal of Public Health', '1660-4601')")
    mud = rodar(conn)
    assert mud[0]["antes"] == "ISSN 1660-4601" and mud[0]["depois"] == "ISSN 1661-8556"
    assert conn.execute("SELECT issn_l FROM curados").fetchone()[0] == "1661-8556"
    assert rodar(conn) == []


def test_similaridade_nao_casa_titulo_contido():
    from tools.journals.seed_vault import _similaridade
    assert _similaridade("International Journal of Public Health",
                         "International Journal of Environmental Research and Public Health") < 85
    assert _similaridade("Digital Health", "The Lancet Digital Health") < 85
    assert _similaridade("BMC Public Health", "BMC Public Health") == 100
