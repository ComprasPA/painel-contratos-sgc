"""Leitura da aba Página1 em registros. Funções puras: sem Streamlit e sem chamar a planilha.

Extraído de app.py para ser testável sem o Streamlit. Comportamento igual ao de antes.
"""
from auditoria import to_date, to_num

COLUNAS = ["Nr. Contrato", "Esp. Contr", "Descrição", "CNPJ", "Regime Tributário", "Data Início",
           "Data Final", "Vigência", "Revisão", "Vl. Inicial", "Valor Atual", "Saldo", "Valor Aditv",
           "Data Revisão", "Tipo de Serviço", "Responsável", "Fase"]
CHAVES = ["nr", "especie", "fornecedor", "cnpj", "regime", "inicio", "fim", "vigencia_meses", "revisao",
          "vl_inicial", "valor_atual", "saldo", "aditivos", "data_revisao", "servico", "responsavel", "fase"]


def registros_da_planilha(linhas):
    """linhas: retorno de get_all_values (linha 0 = cabeçalho). Cada registro leva _linha = número da linha na Página1."""
    if not linhas:
        return []
    cab = [str(h).strip() for h in linhas[0]]
    pos = {h: i for i, h in enumerate(cab)}
    out = []
    for num_linha, row in enumerate(linhas[1:], start=2):  # linha 1 é o cabeçalho
        if not row or not str(row[0]).strip():
            continue

        def cel(nome):
            i = pos.get(nome)
            return row[i] if i is not None and i < len(row) else ""

        d = {}
        for chave, nome in zip(CHAVES, COLUNAS):
            v = cel(nome)
            if chave in ("inicio", "fim", "data_revisao"):
                d[chave] = to_date(v)
            elif chave in ("vl_inicial", "valor_atual", "saldo", "aditivos"):
                d[chave] = to_num(v)
            elif chave == "vigencia_meses":
                vigencia = to_num(v)
                d[chave] = int(vigencia) if vigencia is not None else None
            else:
                d[chave] = str(v).strip()
        d["_linha"] = num_linha
        out.append(d)
    return out
