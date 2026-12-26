"""Testes da gravação de saldos (monta_gravacao_saldos e valor_da_tela). Não chamam a planilha."""
import pytest
from datetime import datetime, timezone

from auditoria import (COLUNA_POR_CAMPO, ConflitoPlanilha, confere_lidos, extrai_lidos, monta_gravacao_saldos,
                       valor_da_tela, valor_gravavel)

INSTANTE = datetime(2026, 12, 26, 3, 30, 0, tzinfo=timezone.utc)


def visto(valor_atual=1200.0, saldo=800.0, aditivo=200.0, fase="Iniciar contrato"):
    return {"Valor Atual": valor_atual, "Saldo": saldo, "Valor Aditv": aditivo, "Fase": fase}


def alteracao(linha=27, nr="CT-100", visto_=None, novo=None):
    return {"linha": linha, "nr": nr, "visto": visto_ or visto(), "novo": novo or visto()}


def lido_de(a, **mudancas):
    """Simula o que a planilha tem agora para a alteração: igual ao visto, salvo as mudanças dadas."""
    base = {"nr": a["nr"], **a["visto"]}
    base.update(mudancas)
    return base


def celulas_gravadas(dados):
    """Mapeia cada range gravado para o valor enviado. Ex.: {'L27': 650.0}."""
    return {d["range"]: d["values"][0][0] for d in dados}


def monta(alteracoes, lidos):
    return monta_gravacao_saldos(alteracoes, lidos, INSTANTE)


# ---------------------------------------------------------------- célula vazia não vira zero
def test_valor_da_tela_vazio_continua_none():
    assert valor_da_tela(float("nan")) is None
    assert valor_da_tela(None) is None
    assert valor_da_tela(0.0) == 0.0  # zero digitado é zero, não vazio
    assert valor_da_tela(12.5) == 12.5


def test_valor_gravavel_vazio_vai_como_texto_vazio_nunca_zero():
    assert valor_gravavel(None) == ""
    assert valor_gravavel(float("nan")) == ""
    assert valor_gravavel(0.0) == 0.0


def test_celula_vazia_editada_para_vazio_grava_vazio_e_nao_zero():
    # Saldo estava 800 e o usuário apagou o campo: a célula é limpa, não recebe 0.
    a = alteracao(novo=visto(saldo=None))
    dados, _ = monta([a], [lido_de(a)])
    assert celulas_gravadas(dados) == {"L27": ""}


def test_campo_vazio_na_planilha_que_continua_vazio_nao_e_regravado():
    # Aditivo vazio na planilha e vazio na tela: nada a gravar, nem zero.
    a = alteracao(visto_=visto(aditivo=None), novo=visto(aditivo=None, saldo=700.0))
    dados, _ = monta([a], [lido_de(a, **{"Valor Aditv": None})])
    assert "M27" not in celulas_gravadas(dados)
    assert celulas_gravadas(dados) == {"L27": 700.0}


def test_campo_vazio_preenchido_com_zero_digitado_nao_grava_nem_audita():
    # Vazio e 0 são tratados como o mesmo valor (sem alteração). Nem célula nem linha de auditoria.
    a = alteracao(visto_=visto(aditivo=None), novo=visto(aditivo=0.0))
    dados, linhas = monta([a], [lido_de(a, **{"Valor Aditv": None})])
    assert dados == [] and linhas == []


# ---------------------------------------------------------------- campos não editados não são regravados
def test_so_o_campo_alterado_e_gravado():
    a = alteracao(novo=visto(saldo=650.0))
    dados, _ = monta([a], [lido_de(a)])
    assert celulas_gravadas(dados) == {"L27": 650.0}


def test_nenhum_range_de_linha_inteira_e_gravado():
    # Antes o app regravava K:M inteiro com zeros. Agora cada célula é gravada sozinha.
    a = alteracao(novo=visto(saldo=650.0))
    dados, _ = monta([a], [lido_de(a)])
    assert all(":" not in d["range"] for d in dados)


def test_sem_alteracao_nao_grava_nada():
    a = alteracao()
    dados, linhas = monta([a], [lido_de(a)])
    assert dados == [] and linhas == []


def test_fase_alterada_grava_so_a_coluna_q():
    a = alteracao(novo=visto(fase="Assinado"))
    dados, linhas = monta([a], [lido_de(a)])
    assert celulas_gravadas(dados) == {"Q27": "Assinado"}
    assert [linha[4] for linha in linhas] == ["Fase"]


def test_colunas_mapeadas_para_a_planilha():
    assert COLUNA_POR_CAMPO == {"Valor Atual": "K", "Saldo": "L", "Valor Aditv": "M", "Fase": "Q"}


# ---------------------------------------------------------------- toda célula gravada tem linha de auditoria
def test_cada_celula_gravada_tem_exatamente_uma_linha_de_auditoria():
    a1 = alteracao(linha=27, nr="CT-100", novo=visto(valor_atual=1500.0, saldo=650.0))
    a2 = alteracao(linha=30, nr="CT-200", visto_=visto(aditivo=None), novo=visto(aditivo=50.0, fase="Assinado"))
    lidos = [lido_de(a1), lido_de(a2, **{"Valor Aditv": None})]
    dados, linhas = monta([a1, a2], lidos)
    assert len(dados) == len(linhas) == 4
    for d in dados:
        coluna, linha_n = d["range"][0], int(d["range"][1:])
        campo = {v: k for k, v in COLUNA_POR_CAMPO.items()}[coluna]
        achadas = [ln for ln in linhas if ln[3] == linha_n and ln[4] == campo]
        assert len(achadas) == 1, d["range"]


def test_linha_de_auditoria_traz_valor_anterior_e_novo_corretos():
    a = alteracao(novo=visto(saldo=650.0))
    _, linhas = monta([a], [lido_de(a)])
    linha = linhas[0]
    assert (linha[1], linha[2], linha[3], linha[4]) == ("Alteração de saldo", "CT-100", 27, "Saldo")
    assert linha[5] == 800 and linha[6] == 650


def test_auditoria_de_campo_vazio_novo_fica_em_branco():
    a = alteracao(novo=visto(saldo=None))
    dados, linhas = monta([a], [lido_de(a)])
    assert celulas_gravadas(dados) == {"L27": ""}
    assert linhas[0][6] == ""


def test_gravacao_e_auditoria_comparam_com_o_lido_da_planilha():
    # Tela mostrava 800.004 (dentro da tolerância do que foi visto), planilha tem 800.0, usuário digitou 800.008.
    # A comparação é feita contra o lido: a diferença é real, então grava a célula e audita com anterior 800.
    a = alteracao(visto_=visto(saldo=800.004), novo=visto(saldo=800.008))
    dados, linhas = monta([a], [lido_de(a, Saldo=800.0)])
    assert celulas_gravadas(dados) == {"L27": 800.008}
    assert len(linhas) == 1 and linhas[0][4] == "Saldo" and linhas[0][5] == 800


def test_conflito_levantado_antes_de_montar_a_gravacao():
    # grava_saldos chama confere_lidos antes de monta_gravacao_saldos: conflito não deixa nada ser gravado.
    a = alteracao(novo=visto(saldo=650.0))
    lidos = extrai_lidos([[["CT-100"]], [[1200.0, 999.0, 200.0]], [["Iniciar contrato"]]])
    with pytest.raises(ConflitoPlanilha):
        confere_lidos([a], lidos)
