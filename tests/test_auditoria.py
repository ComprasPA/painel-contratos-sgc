"""Testes das funções puras de auditoria.py. Não chamam a planilha.

Rodar a partir da pasta do projeto: python -m pytest tests -q
"""
from datetime import date, datetime, timezone

import gspread
import pytest

from auditoria import (
    ACAO_CADASTRO, ACAO_SALDO, CABECALHO, ConflitoPlanilha, MENSAGEM_CONFLITO, ORIGEM_CADASTRO,
    ORIGEM_SALDO, USUARIO_PENDENTE, agora_manaus, confere_lidos, cabecalho_auditoria, extrai_lidos,
    faixas_leitura, formata_data_hora, formata_valor, garante_aba_auditoria, grava_linhas_auditoria,
    linha_do_append, linhas_cadastro, linhas_saldo, linhas_saldos, texto_chave, to_date, to_num,
    usuario_atual, valores_iguais,
)

# Os 17 cabeçalhos da Página1, na ordem de gravação do cadastro (mesma ordem de COLUNAS em app.py).
COLUNAS_CADASTRO = ["Nr. Contrato", "Esp. Contr", "Descrição", "CNPJ", "Regime Tributário", "Data Início",
                    "Data Final", "Vigência", "Revisão", "Vl. Inicial", "Valor Atual", "Saldo", "Valor Aditv",
                    "Data Revisão", "Tipo de Serviço", "Responsável", "Fase"]

INSTANTE = datetime(2026, 12, 26, 3, 30, 0, tzinfo=timezone.utc)  # 25/12/2026 23:30 em Manaus


def valores_cadastro(**mudancas):
    base = {
        "Nr. Contrato": "CT-100", "Esp. Contr": "Compra", "Descrição": "FORNECEDOR EXEMPLO LTDA",
        "CNPJ": "12.345.678/0001-90", "Regime Tributário": "LUCRO REAL", "Data Início": "2026-01-05",
        "Data Final": "2026-12-31", "Vigência": 12, "Revisão": "", "Vl. Inicial": 1000.0,
        "Valor Atual": 1200.0, "Saldo": 800.0, "Valor Aditv": 200.0, "Data Revisão": "",
        "Tipo de Serviço": "LIMPEZA", "Responsável": "FULANO", "Fase": "Iniciar contrato",
    }
    base.update(mudancas)
    return [base[c] for c in COLUNAS_CADASTRO]


def cadastro(valores=None):
    return linhas_cadastro("CT-100", 27, COLUNAS_CADASTRO, valores or valores_cadastro(), INSTANTE)


def por_campo(linhas):
    return {linha[4]: linha for linha in linhas}


# ---------------------------------------------------------------- cabeçalho e usuário
def test_cabecalho_tem_9_colunas_na_ordem_da_arquitetura():
    assert cabecalho_auditoria() == [
        "Data e hora", "Ação", "Nº contrato", "Linha da planilha", "Campo",
        "Valor anterior", "Valor novo", "Origem (tela)", "Usuário",
    ]
    assert len(CABECALHO) == 9


def test_usuario_fica_pendente():
    assert usuario_atual() == USUARIO_PENDENTE == "PENDENTE"


# ---------------------------------------------------------------- cadastro
def test_cadastro_gera_uma_linha_por_campo_gravado():
    linhas = cadastro()
    assert len(linhas) == 17
    assert [linha[4] for linha in linhas] == COLUNAS_CADASTRO


def test_cadastro_tem_acao_origem_nr_e_linha_corretos():
    for linha in cadastro():
        assert linha[1] == ACAO_CADASTRO
        assert linha[2] == "CT-100"
        assert linha[3] == 27
        assert linha[7] == ORIGEM_CADASTRO
        assert linha[8] == "PENDENTE"


def test_cadastro_valor_anterior_sempre_vazio():
    assert all(linha[5] == "" for linha in cadastro())


def test_cadastro_aditivo_calculado_aparece_como_valor_novo():
    # Quando o aditivo vem zero, a tela grava atual - inicial. A auditoria usa esse valor gravado.
    valores = valores_cadastro(**{"Valor Aditv": 1200.0 - 1000.0})  # 200.0 calculado
    linha = por_campo(cadastro(valores))["Valor Aditv"]
    assert linha[6] == 200
    assert not isinstance(linha[6], str)


def test_cadastro_datas_iso_viram_dd_mm_aaaa():
    campos = por_campo(cadastro())
    assert campos["Data Início"][6] == "05/01/2026"
    assert campos["Data Final"][6] == "31/12/2026"
    assert campos["Data Revisão"][6] == ""


def test_cadastro_numeros_nao_viram_texto_formatado():
    campos = por_campo(cadastro())
    assert campos["Vl. Inicial"][6] == 1000
    assert campos["Valor Atual"][6] == 1200
    assert not isinstance(campos["Valor Atual"][6], str)


def test_cadastro_com_quantidade_de_valores_errada_falha():
    with pytest.raises(ValueError):
        linhas_cadastro("CT-100", 27, COLUNAS_CADASTRO, valores_cadastro()[:-1], INSTANTE)


# ---------------------------------------------------------------- alteração de saldo
def visto(valor_atual=1200.0, saldo=800.0, aditivo=200.0, fase="Iniciar contrato"):
    return {"Valor Atual": valor_atual, "Saldo": saldo, "Valor Aditv": aditivo, "Fase": fase}


def test_saldo_so_um_campo_alterado_gera_exatamente_uma_linha():
    linhas = linhas_saldo("CT-100", 27, visto(saldo=800.0), visto(saldo=650.0), INSTANTE)
    assert len(linhas) == 1
    linha = linhas[0]
    assert linha[4] == "Saldo"
    assert linha[1] == ACAO_SALDO
    assert linha[7] == ORIGEM_SALDO
    assert linha[5] == 800.0
    assert linha[6] == 650.0


def test_saldo_sem_alteracao_gera_zero_linhas():
    assert linhas_saldo("CT-100", 27, visto(), visto(), INSTANTE) == []


def test_saldo_diferenca_dentro_da_tolerancia_nao_gera_linha():
    assert linhas_saldo("CT-100", 27, visto(saldo=800.0), visto(saldo=800.004), INSTANTE) == []


def test_saldo_diferenca_acima_da_tolerancia_gera_linha():
    assert len(linhas_saldo("CT-100", 27, visto(saldo=800.0), visto(saldo=800.01), INSTANTE)) == 1


def test_saldo_fase_alterada_gera_linha_com_texto():
    linhas = linhas_saldo("CT-100", 27, visto(fase="Iniciar contrato"), visto(fase="Assinado"), INSTANTE)
    assert len(linhas) == 1
    assert linhas[0][4] == "Fase"
    assert linhas[0][5] == "Iniciar contrato"
    assert linhas[0][6] == "Assinado"


def test_saldo_dois_campos_geram_duas_linhas():
    linhas = linhas_saldo("CT-100", 27, visto(), visto(valor_atual=1500.0, aditivo=500.0), INSTANTE)
    assert [linha[4] for linha in linhas] == ["Valor Atual", "Valor Aditv"]


def test_saldo_vazio_no_anterior_conta_como_zero():
    # Célula vazia na planilha (None) e zero digitado na tela não são alteração.
    assert linhas_saldo("CT-100", 27, visto(aditivo=None), visto(aditivo=0.0), INSTANTE) == []


def test_saldos_junta_alteracoes_de_varias_linhas():
    alteracoes = [
        {"linha": 27, "nr": "CT-100", "visto": visto(), "novo": visto(saldo=700.0)},
        {"linha": 30, "nr": "CT-200", "visto": visto(), "novo": visto()},
    ]
    lidos = [
        {"nr": "CT-100", **visto()},
        {"nr": "CT-200", **visto()},
    ]
    linhas = linhas_saldos(alteracoes, lidos, INSTANTE)
    assert len(linhas) == 1
    assert linhas[0][2] == "CT-100" and linhas[0][3] == 27


# ---------------------------------------------------------------- data e hora
def test_data_hora_em_manaus_a_partir_de_utc():
    assert formata_data_hora(INSTANTE) == "25/12/2026 23:30:00"


def test_data_hora_usa_formato_dd_mm_aaaa_hh_mm_ss():
    texto = formata_data_hora(datetime(2026, 1, 5, 14, 7, 9, tzinfo=timezone.utc))
    assert texto == "05/01/2026 10:07:09"


def test_data_hora_sem_fuso_e_tratada_como_utc():
    assert formata_data_hora(datetime(2026, 12, 26, 3, 30, 0)) == "25/12/2026 23:30:00"


def test_agora_manaus_tem_deslocamento_de_menos_4_horas():
    agora = agora_manaus()
    assert agora.utcoffset().total_seconds() == -4 * 3600


# ---------------------------------------------------------------- formatação e conversão
def test_formata_valor_numero_nao_vira_texto_formatado():
    valor = formata_valor("Saldo", "R$ 1.234,50")
    assert valor == 1234.5
    assert not isinstance(valor, str)


def test_formata_valor_vazio_vira_string_vazia():
    assert formata_valor("Saldo", None) == ""
    assert formata_valor("Saldo", "") == ""
    assert formata_valor("Saldo", float("nan")) == ""
    assert formata_valor("Revisão", "   ") == ""


def test_formata_valor_data_texto_dd_mm_aaaa():
    assert formata_valor("Data Início", "2026-01-05") == "05/01/2026"
    assert formata_valor("Data Início", "05/01/2026") == "05/01/2026"


def test_formata_valor_texto_que_nao_e_data_fica_como_esta():
    assert formata_valor("Data Início", "sem data") == "sem data"


def test_formata_valor_nr_numerico_sem_casa_decimal():
    assert formata_valor("Nr. Contrato", 27.0) == "27"


def test_texto_chave_limpa_none_e_espacos():
    assert texto_chave(None) == ""
    assert texto_chave("  CT-1 ") == "CT-1"
    assert texto_chave(12.0) == "12"


def test_to_num_formatos_da_planilha():
    assert to_num("1.234,50") == 1234.5
    assert to_num("R$ 1.234,50") == 1234.5
    assert to_num("1234.5") == 1234.5
    assert to_num(10) == 10.0
    assert to_num("") is None
    assert to_num(None) is None
    assert to_num("-") is None
    assert to_num("abc") is None
    assert to_num(float("nan")) is None


def test_to_date_formatos_da_planilha():
    assert to_date("2026-01-05") == date(2026, 1, 5)
    assert to_date("05/01/2026") == date(2026, 1, 5)
    assert to_date(45658) == date(2025, 1, 1)  # serial do Sheets
    assert to_date("") is None
    assert to_date("texto") is None


def test_valores_iguais_numero_e_texto():
    assert valores_iguais("Saldo", None, 0.0)
    assert valores_iguais("Saldo", 1.0, 1.004)
    assert not valores_iguais("Saldo", 1.0, 1.01)
    assert valores_iguais("Fase", "Assinado ", "Assinado")
    assert not valores_iguais("Fase", "Assinado", "Para assinatura")


# ---------------------------------------------------------------- linha gravada (append)
def test_linha_do_append_le_updated_range():
    assert linha_do_append({"updates": {"updatedRange": "Página1!A27:Q27"}}) == 27


def test_linha_do_append_aceita_aspas_no_nome_da_aba():
    assert linha_do_append({"updates": {"updatedRange": "'Página1'!A140:Q140"}}) == 140


def test_linha_do_append_sem_updates_devolve_none():
    assert linha_do_append({}) is None
    assert linha_do_append(None) is None
    assert linha_do_append({"updates": {}}) is None


# ---------------------------------------------------------------- conferência antes de gravar
def alteracao(linha=27, nr="CT-100", visto_=None, novo=None):
    return {"linha": linha, "nr": nr, "visto": visto_ or visto(), "novo": novo or visto(saldo=700.0)}


def resposta_batch(nr="CT-100", k=1200.0, l=800.0, m=200.0, q="Iniciar contrato"):
    """Formato das faixas A, K:M e Q devolvidas pelo batch_get (uma linha por faixa)."""
    return [[[nr]], [[k, l, m]], [[q]]]


def test_faixas_leitura_tres_por_alteracao():
    assert faixas_leitura([alteracao(27), alteracao(30)]) == ["A27", "K27:M27", "Q27",
                                                              "A30", "K30:M30", "Q30"]


def test_extrai_lidos_le_nr_valores_e_fase():
    lidos = extrai_lidos(resposta_batch())
    assert lidos == [{"nr": "CT-100", "Valor Atual": 1200.0, "Saldo": 800.0,
                      "Valor Aditv": 200.0, "Fase": "Iniciar contrato"}]


def test_extrai_lidos_celula_vazia_fica_none():
    respostas = [[["CT-100"]], [[1200.0]], [["Iniciar contrato"]]]  # K:M com linha curta
    lido = extrai_lidos(respostas)[0]
    assert lido["Valor Atual"] == 1200.0
    assert lido["Saldo"] is None and lido["Valor Aditv"] is None


def test_extrai_lidos_faixa_vazia_fica_none():
    lido = extrai_lidos([[], [], []])[0]
    assert lido == {"nr": "", "Valor Atual": None, "Saldo": None, "Valor Aditv": None, "Fase": ""}


def test_extrai_lidos_numero_de_faixas_invalido_falha():
    with pytest.raises(ValueError):
        extrai_lidos([[], []])


def test_confere_lidos_ok_nao_levanta():
    lidos = extrai_lidos(resposta_batch())
    confere_lidos([alteracao()], lidos)  # não levanta


def test_confere_lidos_nr_diferente_gera_conflito():
    lidos = extrai_lidos(resposta_batch(nr="CT-999"))
    with pytest.raises(ConflitoPlanilha) as info:
        confere_lidos([alteracao()], lidos)
    assert str(info.value) == MENSAGEM_CONFLITO


def test_confere_lidos_valor_diferente_gera_conflito():
    lidos = extrai_lidos(resposta_batch(l=750.0))  # planilha mudou o saldo depois da tela
    with pytest.raises(ConflitoPlanilha):
        confere_lidos([alteracao()], lidos)


def test_confere_lidos_fase_diferente_gera_conflito():
    lidos = extrai_lidos(resposta_batch(q="Assinado"))
    with pytest.raises(ConflitoPlanilha):
        confere_lidos([alteracao()], lidos)


def test_confere_lidos_tolerancia_de_ponto_flutuante_nao_gera_conflito():
    lidos = extrai_lidos(resposta_batch(l=800.001))
    confere_lidos([alteracao()], lidos)


def test_confere_lidos_quantidade_diferente_falha():
    with pytest.raises(ValueError):
        confere_lidos([alteracao()], [])


# ---------------------------------------------------------------- aba Auditoria (com objetos falsos)
class FakeAba:
    def __init__(self, cabecalho_inicial=None):
        self.linhas = [list(cabecalho_inicial)] if cabecalho_inicial else []
        self.atualizacoes = []
        self.appends = []

    def row_values(self, n):
        return list(self.linhas[n - 1]) if len(self.linhas) >= n else []

    def update(self, values, range_name=None, value_input_option=None, **_):
        self.atualizacoes.append((range_name, values, value_input_option))
        self.linhas = [list(values[0])] + self.linhas[1:]

    def append_rows(self, values, value_input_option=None, **_):
        self.appends.append((values, value_input_option))
        self.linhas += [list(v) for v in values]


class FakePlanilha:
    def __init__(self, abas=None):
        self.abas = dict(abas or {})
        self.criadas = []

    def worksheet(self, nome):
        if nome not in self.abas:
            raise gspread.WorksheetNotFound(nome)
        return self.abas[nome]

    def add_worksheet(self, title, rows, cols):
        aba = FakeAba()
        self.abas[title] = aba
        self.criadas.append((title, rows, cols))
        return aba


def test_garante_aba_cria_com_cabecalho_quando_nao_existe():
    planilha = FakePlanilha()
    aba = garante_aba_auditoria(planilha)
    assert planilha.criadas == [("Auditoria", 1000, 9)]
    assert aba.atualizacoes == [("A1", [cabecalho_auditoria()], "RAW")]


def test_garante_aba_nao_apaga_nem_recria_quando_existe_com_cabecalho():
    existente = FakeAba(cabecalho_inicial=cabecalho_auditoria())
    existente.linhas.append(["25/12/2026 10:00:00", "Cadastro"])  # dado antigo
    planilha = FakePlanilha({"Auditoria": existente})
    aba = garante_aba_auditoria(planilha)
    assert aba is existente
    assert planilha.criadas == []
    assert existente.atualizacoes == []
    assert len(existente.linhas) == 2


def test_garante_aba_com_linha_1_vazia_grava_cabecalho_sem_criar_outra():
    vazia = FakeAba()
    planilha = FakePlanilha({"Auditoria": vazia})
    garante_aba_auditoria(planilha)
    assert planilha.criadas == []
    assert vazia.atualizacoes == [("A1", [cabecalho_auditoria()], "RAW")]


def test_grava_linhas_auditoria_faz_uma_unica_chamada_raw():
    aba = FakeAba(cabecalho_inicial=cabecalho_auditoria())
    grava_linhas_auditoria(aba, cadastro())
    assert len(aba.appends) == 1
    valores, opcao = aba.appends[0]
    assert len(valores) == 17
    assert opcao == "RAW"


def test_grava_linhas_auditoria_sem_linhas_nao_chama_a_api():
    aba = FakeAba(cabecalho_inicial=cabecalho_auditoria())
    grava_linhas_auditoria(aba, [])
    assert aba.appends == []
