"""Testes de registros_da_planilha (dados_planilha.py). Dados sintéticos, sem planilha e sem Streamlit."""
from dados_planilha import COLUNAS, registros_da_planilha

CABECALHO = list(COLUNAS)


def linha(**campos):
    """Monta uma linha da Página1 na ordem de COLUNAS. Campos não informados ficam vazios."""
    base = {c: "" for c in COLUNAS}
    base.update({
        "Nr. Contrato": "CT-1", "Descrição": "FORNECEDOR EXEMPLO", "Data Início": "2026-01-05",
        "Data Final": "2026-12-31", "Vl. Inicial": 1000.0, "Valor Atual": 1200.0, "Saldo": 800.0,
        "Valor Aditv": 200.0, "Tipo de Serviço": "LIMPEZA", "Responsável": "FULANO",
    })
    base.update(campos)
    return [base[c] for c in COLUNAS]


def test_linha_com_vigencia_preenchida_tem_numero_da_linha_real():
    linhas = [CABECALHO,
              linha(**{"Nr. Contrato": "CT-1", "Vigência": 12}),    # linha 2
              linha(**{"Nr. Contrato": "CT-2", "Vigência": 24})]    # linha 3
    regs = registros_da_planilha(linhas)
    assert [r["_linha"] for r in regs] == [2, 3]
    assert [r["vigencia_meses"] for r in regs] == [12, 24]


def test_vigencia_preenchida_como_texto_continua_sendo_numero_de_meses():
    regs = registros_da_planilha([CABECALHO, linha(**{"Vigência": "12,0"})])
    assert regs[0]["vigencia_meses"] == 12
    assert regs[0]["_linha"] == 2


def test_linha_com_vigencia_vazia_tem_numero_da_linha_real():
    linhas = [CABECALHO,
              linha(**{"Nr. Contrato": "CT-1", "Vigência": ""}),    # linha 2
              linha(**{"Nr. Contrato": "CT-2", "Vigência": 6})]     # linha 3
    regs = registros_da_planilha(linhas)
    assert regs[0]["vigencia_meses"] is None
    assert regs[0]["_linha"] == 2
    assert regs[1]["_linha"] == 3
    assert regs[1]["vigencia_meses"] == 6


def test_linha_vazia_no_meio_nao_muda_a_numeracao():
    linhas = [CABECALHO,
              linha(**{"Nr. Contrato": "CT-1"}),                    # linha 2
              [""] * len(COLUNAS),                                  # linha 3, sem nº: ignorada
              linha(**{"Nr. Contrato": "CT-3", "Vigência": 3})]     # linha 4
    regs = registros_da_planilha(linhas)
    assert [r["nr"] for r in regs] == ["CT-1", "CT-3"]
    assert [r["_linha"] for r in regs] == [2, 4]


def test_sem_linhas_devolve_lista_vazia():
    assert registros_da_planilha([]) == []
    assert registros_da_planilha([CABECALHO]) == []
