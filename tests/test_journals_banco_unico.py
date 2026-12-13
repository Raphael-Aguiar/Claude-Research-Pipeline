"""Um banco só (melhoria 5 da revisão de 07/12/2026): fusão sem perda."""

import csv

from tools.journals import db as jdb
from tools.journals.fundir import fundir
from tools.journals.report import titulo_curto


def _banco(caminho):
    conn = jdb.connect(caminho)
    jdb.init_db(conn)
    return conn


def test_fusao_nao_perde_dado(tmp_path):
    aqui = _banco(tmp_path / "vps.db")
    la = _banco(tmp_path / "pc.db")
    jdb.upsert_periodico(aqui, "1111-1111", titulo="A", sjr=None, h_index=10,
                         metricas_verificado_em="2026-07-21")
    jdb.upsert_periodico(la, "1111-1111", titulo="A", sjr=1.5, h_index=12,
                         metricas_verificado_em="2026-12-07")
    jdb.upsert_periodico(la, "2222-2222", titulo="Só no pc")
    aqui.execute("INSERT INTO curados (origem, titulo, issn_l) VALUES ('lista', 'X', NULL)")
    la.execute("INSERT INTO curados (origem, titulo, issn_l, resolvido_em) VALUES ('lista', 'X', '3333-3333', '2026-07-11')")
    aqui.commit(); la.commit(); la.close()

    stats = fundir(aqui, tmp_path / "pc.db", tmp_path / "aud.csv")
    r = aqui.execute("SELECT * FROM periodicos WHERE issn_l='1111-1111'").fetchone()
    assert r["sjr"] == 1.5            # vazio aqui, preenchido lá
    assert r["h_index"] == 12         # família verificada mais recentemente lá
    assert aqui.execute("SELECT 1 FROM periodicos WHERE issn_l='2222-2222'").fetchone()
    assert aqui.execute("SELECT issn_l FROM curados WHERE titulo='X'").fetchone()[0] == "3333-3333"
    assert stats["revistas_novas"] == 1
    linhas = list(csv.reader(open(tmp_path / "aud.csv", encoding="utf-8")))
    assert linhas[0][0] == "tabela" and len(linhas) > 3


def test_fusao_mantem_o_valor_mais_novo_deste_banco(tmp_path):
    aqui = _banco(tmp_path / "vps.db")
    la = _banco(tmp_path / "pc.db")
    jdb.upsert_periodico(aqui, "1111-1111", h_index=20, metricas_verificado_em="2026-12-08")
    jdb.upsert_periodico(la, "1111-1111", h_index=12, metricas_verificado_em="2026-07-14")
    aqui.commit(); la.commit(); la.close()
    fundir(aqui, tmp_path / "pc.db", tmp_path / "aud.csv")
    assert aqui.execute("SELECT h_index FROM periodicos").fetchone()[0] == 20


def test_titulo_curto_da_recomendacao():
    assert titulo_curto({"titulo": "Encargo do Internato Rural"}) == "Encargo do Internato Rural"
    longo = {"tema": " ".join(f"p{i}" for i in range(20))}
    assert titulo_curto(longo).endswith("…")
