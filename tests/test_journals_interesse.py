"""Testes do filtro por área de interesse (sem rede)."""

import json

import pytest

from tools.journals import db as jdb
from tools.journals.interesse import aplicar_todos, avaliar_interesse


@pytest.fixture
def conn():
    c = jdb.connect(":memory:")
    jdb.init_db(c)
    yield c
    c.close()


def _cat(conn, issn, categoria, quartil="Q1"):
    conn.execute(
        "INSERT OR REPLACE INTO scimago_categorias (issn, categoria, quartil, ano, "
        "ingerido_em) VALUES (?,?,?,?,?)",
        (issn, categoria, quartil, 2025, "2026-12-07"),
    )
    conn.commit()


def test_imunologia_fica_fora(conn):
    _cat(conn, "1111-1111", "Immunology")
    _cat(conn, "1111-1111", "Immunology and Allergy")
    dentro, motivo = avaliar_interesse(conn, "1111-1111", ["1111-1111"])
    assert dentro is False
    assert "Immunology" in motivo


def test_categoria_decisiva_entra_mesmo_em_minoria(conn):
    _cat(conn, "2222-2222", "Artificial Intelligence")
    _cat(conn, "2222-2222", "Language and Linguistics")
    _cat(conn, "2222-2222", "Linguistics and Language")
    assert avaliar_interesse(conn, "2222-2222", ["2222-2222"])[0] is True


def test_categoria_de_apoio_em_minoria_fica_fora(conn):
    _cat(conn, "3333-3333", "Information Systems")
    _cat(conn, "3333-3333", "Hardware and Architecture")
    _cat(conn, "3333-3333", "Signal Processing")
    assert avaliar_interesse(conn, "3333-3333", ["3333-3333"])[0] is False


def test_revista_medica_geral_entra(conn):
    _cat(conn, "4444-4444", "Medicine (miscellaneous)")
    assert avaliar_interesse(conn, "4444-4444", ["4444-4444"])[0] is True


def test_geral_e_miscellaneous_contam_uma_vez(conn):
    # Dentistry (miscellaneous) + General Dentistry = uma categoria de fora
    _cat(conn, "5555-5555", "Public Health, Environmental and Occupational Health")
    _cat(conn, "5555-5555", "Dentistry (miscellaneous)")
    _cat(conn, "5555-5555", "General Dentistry")
    assert avaliar_interesse(conn, "5555-5555", ["5555-5555"])[0] is True


def test_sem_categoria_decide_pelo_topico(conn):
    dentro, _ = avaliar_interesse(
        conn, "6666-6666", ["6666-6666"], ["Health and Medical Education"]
    )
    assert dentro is True
    fora, _ = avaliar_interesse(
        conn, "6667-6667", ["6667-6667"], ["Concrete and Cement Materials Research"]
    )
    assert fora is False


def test_lista_de_curadoria_sempre_entra(conn):
    _cat(conn, "7777-7777", "Oncology")
    conn.execute(
        "INSERT INTO curados (origem, titulo, issn_l) VALUES (?,?,?)",
        ("teste", "Rev", "7777-7777"),
    )
    conn.commit()
    assert avaliar_interesse(conn, "7777-7777", ["7777-7777"])[0] is True


def test_aplicar_todos_grava_a_coluna(conn):
    jdb.upsert_periodico(conn, "1111-1111", titulo="Imuno", issns=json.dumps(["1111-1111"]))
    jdb.upsert_periodico(conn, "4444-4444", titulo="Geral", issns=json.dumps(["4444-4444"]))
    _cat(conn, "1111-1111", "Immunology")
    _cat(conn, "4444-4444", "Medicine (miscellaneous)")
    assert aplicar_todos(conn) == {"dentro": 1, "fora": 1}
    assert jdb.get_periodico(conn, "1111-1111")["area_interesse"] == 0
    assert jdb.get_periodico(conn, "4444-4444")["area_interesse"] == 1
