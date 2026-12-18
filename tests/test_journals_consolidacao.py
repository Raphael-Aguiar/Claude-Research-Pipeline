"""Testes do motor de consolidação da Área 22 (regras de 2025-2028), sem rede."""

import pytest

from tools.journals import db as jdb
from tools.journals.consolidacao import avaliar, HEALTH_CATEGORIES


def _cat(conn, issn, categoria, quartil, ano=2025):
    conn.execute(
        "INSERT OR REPLACE INTO scimago_categorias "
        "(issn, categoria, quartil, ano, ingerido_em) VALUES (?,?,?,?,?)",
        (issn, categoria, quartil, ano, "2026-07-14"),
    )
    conn.commit()


@pytest.fixture
def conn():
    c = jdb.connect(":memory:")
    jdb.init_db(c)
    yield c
    c.close()


def test_porta_a_q1_consolida(conn):
    _cat(conn, "1111-1111", "Epidemiology", "Q1")
    v = avaliar(conn, ["1111-1111"])
    assert v["porta_a_status"] == "consolidado"
    assert v["porta_a_categoria"] == "Epidemiology"
    assert v["porta_a_quartil"] == "Q1"
    assert v["consolidado"] is True
    assert v["veredito"] == "consolidado"
    assert v["veredito_via"] == "scopus_wos"
    assert v["veredito_confianca"] == "alta"


def test_melhor_quartil_de_saude_vence(conn):
    # tem Q3 em Public Health mas Q1 em Health Policy → consolidado por Q1
    _cat(conn, "2222-2222", "Public Health, Environmental and Occupational Health", "Q3")
    _cat(conn, "2222-2222", "Health Policy", "Q1")
    v = avaliar(conn, ["2222-2222"])
    assert v["porta_a_quartil"] == "Q1"
    assert v["porta_a_categoria"] == "Health Policy"


def test_educacao_pura_fica_incerta(conn):
    # percentil 50 só fora da saúde: a área não disse quais categorias contam
    _cat(conn, "3333-3333", "Education", "Q1")
    _cat(conn, "3333-3333", "Computer Science Applications", "Q1")
    v = avaliar(conn, ["3333-3333"])
    assert v["porta_a_status"] == "sem_categoria_saude"
    assert v["consolidado"] is False
    assert v["veredito"] == "incerto"
    assert "não é categoria de saúde" in v["veredito_motivo"]


def test_fora_da_saude_e_abaixo_do_corte_nao_consolida(conn):
    _cat(conn, "3334-3334", "Education", "Q3")
    v = avaliar(conn, ["3334-3334"])
    assert v["veredito"] == "nao_consolidado"


def test_saude_so_q3_nao_consolida(conn):
    _cat(conn, "4444-4444", "Health Informatics", "Q3")
    v = avaliar(conn, ["4444-4444"])
    assert v["porta_a_status"] == "nao_por_scimago"
    assert v["porta_a_quartil"] == "Q3"
    assert v["consolidado"] is False
    assert v["veredito"] == "nao_consolidado"
    assert v["veredito_confianca"] == "media"


def test_segundo_quartil_consolida_com_ressalva(conn):
    _cat(conn, "4445-4445", "Health Policy", "Q2")
    v = avaliar(conn, ["4445-4445"])
    assert v["veredito"] == "consolidado"
    assert v["veredito_confianca"] == "media"
    assert any("CiteScore" in p for p in v["veredito_pendencias"])


def test_sem_dado_quando_ausente_de_tudo(conn):
    v = avaliar(conn, ["9999-9999"])
    assert v["porta_a_status"] == "sem_dado"
    assert v["consolidado"] is False
    assert v["veredito"] == "nao_consolidado"
    assert v["veredito_confianca"] == "baixa"  # lista da Scopus não carregada
    assert v["scopus_status"] is None


def _scielo_sp(conn, issn):
    conn.execute(
        "INSERT INTO scielo_sp (issn, titulo, fonte, ingerido_em) VALUES (?,?,?,?)",
        (issn, "Rev SP", "spa", "2026-07-14"),
    )
    conn.commit()


def _h5(conn, issn, valor):
    conn.execute(
        "INSERT INTO h5_google (issn, titulo, h5, h5_mediana, lista, fonte, "
        "capturado_em) VALUES (?,?,?,?,?,?,?)",
        (issn, "Rev", valor, valor + 10, "teste", "teste", "2026-12-07"),
    )
    conn.commit()


def _scopus(conn, issn, ativo=1, descontinuado=0, asjc="[]"):
    conn.execute(
        "INSERT INTO scopus_fontes (issn, titulo, ativo, descontinuado, cobertura, "
        "tipo, asjc, fonte, ingerido_em) VALUES (?,?,?,?,?,?,?,?,?)",
        (issn, "Rev", ativo, descontinuado, None, "Journal", asjc, "teste", "2026-12-07"),
    )
    conn.commit()


def test_scielo_sp_sem_h5_nao_consolida_mais(conn):
    # antes de 07/12/2026 bastava estar na coleção; agora o h5 é exigido
    _scielo_sp(conn, "5555-5555")
    v = avaliar(conn, ["5555-5555"])
    assert v["porta_b_scielo_sp"] is True
    assert v["consolidado"] is False
    assert v["veredito"] == "incerto"


def test_scielo_sp_com_h5_acima_do_corte_consolida(conn):
    _scielo_sp(conn, "5556-5556")
    _h5(conn, "5556-5556", 32)
    v = avaliar(conn, ["5556-5556"])
    assert v["veredito"] == "consolidado"
    assert v["veredito_via"] == "scielo_sp"
    assert v["h5"] == 32


def test_scielo_sp_com_h5_no_corte_nao_consolida(conn):
    _scielo_sp(conn, "5557-5557")
    _h5(conn, "5557-5557", 25)  # o texto diz "maior do que 25"
    v = avaliar(conn, ["5557-5557"])
    assert v["veredito"] == "nao_consolidado"


def test_scielo_de_outra_colecao_com_h5_fica_incerta(conn):
    conn.execute(
        "INSERT INTO scielo_colecoes (issn, titulo, colecao, situacao, fonte, "
        "ingerido_em) VALUES (?,?,?,?,?,?)",
        ("5558-5558", "Rev BR", "scl", "corrente", "teste", "2026-12-07"),
    )
    _h5(conn, "5558-5558", 35)
    v = avaliar(conn, ["5558-5558"])
    assert v["veredito"] == "incerto"
    assert "19/06/2026" in v["veredito_motivo"]


def test_percentil_oficial_vence_o_scimago(conn):
    # caso real: JMIR Medical Education só tinha Education no Scimago
    _cat(conn, "6666-6666", "Education", "Q1")
    conn.execute(
        "INSERT INTO percentis_oficiais (issn, base, categoria, percentil, ano, "
        "fonte, verificado_em) VALUES (?,?,?,?,?,?,?)",
        ("6666-6666", "scopus", "General Medicine", 97, 2025, "página", "2026-12-07"),
    )
    conn.commit()
    v = avaliar(conn, ["6666-6666"])
    assert v["veredito"] == "consolidado"
    assert v["veredito_confianca"] == "alta"


def test_fora_da_scopus_com_lista_carregada(conn):
    _scopus(conn, "7777-7777")  # carrega a lista com outra revista
    v = avaliar(conn, ["8888-8888"])
    assert v["scopus_status"] == "fora"
    assert v["veredito"] == "nao_consolidado"
    assert v["veredito_confianca"] == "alta"
    assert "Fora da Scopus" in v["veredito_motivo"]


def test_categoria_de_saude_na_scopus_sem_percentil_fica_incerta(conn):
    _scopus(conn, "7778-7778", asjc='[["2739", "Public Health, Environmental and Occupational Health"]]')
    v = avaliar(conn, ["7778-7778"])
    assert v["scopus_status"] == "ativa"
    assert v["veredito"] == "incerto"


def test_health_categories_e_curadoria(conn):
    for c in ["Public Health, Environmental and Occupational Health",
              "Epidemiology", "Health Policy", "Health Informatics"]:
        assert c in HEALTH_CATEGORIES
    # a armadilha não é categoria de saúde
    assert "Education" not in HEALTH_CATEGORIES
    assert "Computer Science Applications" not in HEALTH_CATEGORIES


def test_estrato_c_impede_o_veredito_consolidado(conn):
    _cat(conn, "8889-8889", "Public Health, Environmental and Occupational Health", "Q1")
    conn.execute(
        "INSERT INTO qualis_raw (issn, titulo, estrato, areas, fonte, ingerido_em) "
        "VALUES (?,?,?,?,?,?)",
        ("8889-8889", "Rev C", "C", "[]", "teste", "2026-07-14"),
    )
    conn.commit()
    v = avaliar(conn, ["8889-8889"])
    assert v["veredito"] == "incerto"
    assert "Qualis 2021-2024 C" in v["veredito_motivo"]


def test_duas_vias_juntas_dao_confianca_alta(conn):
    _cat(conn, "8890-8890", "Health Policy", "Q2")
    _scielo_sp(conn, "8890-8890")
    _h5(conn, "8890-8890", 80)
    v = avaliar(conn, ["8890-8890"])
    assert v["veredito"] == "consolidado"
    assert v["veredito_confianca"] == "alta"
    assert v["veredito_pendencias"] == []



# --- CiteScore oficial (API da Elsevier, 18/12/2026) -------------------------

def _cs(conn, issn, categoria, percentil, ano=2025):
    conn.execute(
        "INSERT OR REPLACE INTO percentis_oficiais (issn, base, categoria, percentil, ano, "
        "fonte, verificado_em) VALUES (?,?,?,?,?,?,?)",
        (issn, "scopus", categoria, percentil, ano,
         f"API Serial Title da Elsevier, CiteScore {ano}", "2026-12-18"))
    conn.commit()


def test_citescore_abaixo_de_50_vence_q1_do_scimago(conn):
    _cat(conn, "4444-4444", "Health Policy", "Q1")
    _cs(conn, "4444-4444", "Health Policy", 42)
    v = avaliar(conn, ["4444-4444"])
    assert v["veredito"] == "nao_consolidado"
    assert "CiteScore" in v["veredito_motivo"] and "42" in v["veredito_motivo"]


def test_citescore_a_partir_de_50_consolida(conn):
    _cat(conn, "5555-5555", "Health Policy", "Q3")
    _cs(conn, "5555-5555", "Health Policy", 61)
    v = avaliar(conn, ["5555-5555"])
    assert v["veredito"] == "consolidado" and v["veredito_confianca"] == "alta"


def test_sem_citescore_vale_scimago_marcado(conn):
    _cat(conn, "6666-6666", "Epidemiology", "Q1")
    v = avaliar(conn, ["6666-6666"])
    assert v["veredito"] == "consolidado"
    assert "Sem CiteScore oficial" in v["veredito_motivo"]


def test_interpretar_resposta_da_api():
    from tools.journals.citescore import interpretar
    resp = {"serial-metadata-response": {"entry": [{
        "dc:title": "X", "prism:issn": "1413-8123",
        "subject-area": [{"@code": "2739", "$": "Public Health, Environmental and Occupational Health"}],
        "citeScoreYearInfoList": {"citeScoreYearInfo": [
            {"@year": "2026", "@status": "In-Progress", "citeScoreInformationList": [{"citeScoreInfo": [
                {"docType": "all", "citeScore": "2.2", "citeScoreSubjectRank": [
                    {"subjectCode": "2739", "rank": "444", "percentile": "42"}]}]}]},
            {"@year": "2025", "@status": "Complete", "citeScoreInformationList": [{"citeScoreInfo": [
                {"docType": "all", "citeScore": "2.5", "citeScoreSubjectRank": [
                    {"subjectCode": "2739", "rank": "400", "percentile": "44"}]}]}]}]}}]}}
    r = interpretar(resp)
    assert r["ano"] == 2025 and r["citescore"] == 2.5
    assert r["categorias"][0]["percentil"] == 44.0
    assert interpretar({"serial-metadata-response": {"entry": [{"error": "x"}]}}) is None


def test_medicine_all_da_api_conta_como_saude(conn):
    _cs(conn, "7777-7777", "Medicine (all)", 97)
    assert avaliar(conn, ["7777-7777"])["veredito"] == "consolidado"
