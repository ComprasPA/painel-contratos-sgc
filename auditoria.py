"""Trilha de auditoria do Painel de Controle de Contratos.

Funções puras: sem Streamlit e sem st.secrets. Montam as linhas da aba "Auditoria",
conferem os valores lidos da planilha antes de gravar e convertem números e datas.
As únicas funções que tocam a planilha (garante_aba_auditoria, grava_linhas_auditoria)
recebem o objeto da planilha por parâmetro.
"""
import math
import re
from datetime import date, datetime, timedelta, timezone

ABA_AUDITORIA = "Auditoria"
CABECALHO = ["Data e hora", "Ação", "Nº contrato", "Linha da planilha", "Campo",
             "Valor anterior", "Valor novo", "Origem (tela)", "Usuário"]

ACAO_CADASTRO = "Cadastro"
ACAO_SALDO = "Alteração de saldo"
ORIGEM_CADASTRO = "Cadastrar contrato"
ORIGEM_SALDO = "Manutenção de saldos"
USUARIO_PENDENTE = "PENDENTE"

FUSO_MANAUS = timezone(timedelta(hours=-4))  # Manaus não tem horário de verão
TOLERANCIA = 0.005

CAMPOS_SALDO = ["Valor Atual", "Saldo", "Valor Aditv", "Fase"]
NUMERICOS = {"Vl. Inicial", "Vigência", "Valor Atual", "Saldo", "Valor Aditv"}
DATAS = {"Data Início", "Data Final", "Data Revisão"}

MENSAGEM_CONFLITO = ("Os dados desta linha mudaram na planilha desde que a tela foi carregada. "
                     "Clique em Atualizar dados e confira antes de salvar de novo.")


class ConflitoPlanilha(Exception):
    """A planilha mudou depois que a tela foi carregada. Nada foi gravado."""


# ---------------------------------------------------------------- conversões
def to_num(v):
    if v is None or v == "":
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("R$", "").replace(" ", "")
    if not s or s == "-":
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def to_date(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):  # serial do Sheets
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1]))
    return None


def texto_chave(v):
    """Texto para comparar e gravar: None vira '', 27.0 vira '27', espaços são retirados."""
    if v is None:
        return ""
    if isinstance(v, float) and math.isnan(v):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


# ---------------------------------------------------------------- data e hora
def para_manaus(instante):
    """Converte para o fuso de Manaus. Datetime sem fuso é tratado como UTC."""
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(FUSO_MANAUS)


def agora_manaus():
    return datetime.now(FUSO_MANAUS)


def formata_data_hora(instante):
    return para_manaus(instante).strftime("%d/%m/%Y %H:%M:%S")


# ---------------------------------------------------------------- valores
def formata_valor(campo, valor):
    """Valor como vai para a aba Auditoria. Número continua número (sem formatação de moeda)."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return ""
    if isinstance(valor, str) and not valor.strip():
        return ""
    if campo in DATAS:
        d = to_date(valor)
        return d.strftime("%d/%m/%Y") if d else texto_chave(valor)
    if campo in NUMERICOS:
        n = to_num(valor)
        if n is None:
            return texto_chave(valor)
        return int(n) if n.is_integer() else n
    return texto_chave(valor)


def valores_iguais(campo, a, b):
    """Número: diferença até TOLERANCIA, vazio conta como zero. Texto: igual depois de limpar."""
    if campo in NUMERICOS:
        return abs((to_num(a) or 0.0) - (to_num(b) or 0.0)) <= TOLERANCIA
    return texto_chave(a) == texto_chave(b)


def usuario_atual():
    """Única origem do campo Usuário. Hoje o app não identifica quem está usando."""
    return USUARIO_PENDENTE


def cabecalho_auditoria():
    return list(CABECALHO)


# ---------------------------------------------------------------- linhas de auditoria
def linhas_cadastro(nr, linha_planilha, colunas, valores, instante):
    """Uma linha por campo gravado no cadastro. Valor anterior sempre vazio.

    colunas: cabeçalhos da Página1 na ordem da gravação (COLUNAS em app.py).
    valores: a própria lista gravada (o aditivo já vem calculado).
    """
    if len(colunas) != len(valores):
        raise ValueError("Cadastro com número de valores diferente do número de colunas.")
    momento = formata_data_hora(instante)
    return [[momento, ACAO_CADASTRO, texto_chave(nr), linha_planilha, campo, "",
             formata_valor(campo, valor), ORIGEM_CADASTRO, usuario_atual()]
            for campo, valor in zip(colunas, valores)]


def campos_alterados(anterior, novo):
    """Campos de saldo cujo valor novo difere do anterior (anterior = o que a planilha tem agora)."""
    return [campo for campo in CAMPOS_SALDO if not valores_iguais(campo, novo.get(campo), anterior.get(campo))]


def linhas_saldo(nr, linha_planilha, anterior, novo, instante):
    """Uma linha por campo de saldo efetivamente alterado. Sem alteração, nenhuma linha."""
    momento = formata_data_hora(instante)
    return [[momento, ACAO_SALDO, texto_chave(nr), linha_planilha, campo,
             formata_valor(campo, anterior.get(campo)), formata_valor(campo, novo.get(campo)),
             ORIGEM_SALDO, usuario_atual()]
            for campo in campos_alterados(anterior, novo)]


COLUNA_POR_CAMPO = {"Valor Atual": "K", "Saldo": "L", "Valor Aditv": "M", "Fase": "Q"}


def valor_da_tela(v):
    """Valor de uma célula editada na tela. Vazio (None ou NaN) continua None: nunca vira zero."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return v


def valor_gravavel(v):
    """Valor que vai para a célula. Vazio vai como texto vazio (limpa a célula), nunca como 0."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return v


def monta_gravacao_saldos(alteracoes, lidos, instante):
    """Monta o que será gravado: (dados para batch_update, linhas de auditoria).

    Grava só as células que mudaram em relação ao que a planilha tem agora (lido). Cada célula
    gravada tem exatamente uma linha de auditoria, pois as duas listas usam campos_alterados().
    """
    dados, linhas = [], []
    for a, lido in zip(alteracoes, lidos):
        l = int(a["linha"])
        for campo in campos_alterados(lido, a["novo"]):
            dados.append({"range": f"{COLUNA_POR_CAMPO[campo]}{l}",
                          "values": [[valor_gravavel(a["novo"].get(campo))]]})
        linhas += linhas_saldo(a["nr"], a["linha"], lido, a["novo"], instante)
    return dados, linhas


# ---------------------------------------------------------------- leitura de conferência (saldos)
def faixas_leitura(alteracoes):
    """Faixas para ler, antes de gravar, o que a planilha tem agora: A, K:M e Q de cada linha."""
    faixas = []
    for a in alteracoes:
        l = int(a["linha"])
        faixas += [f"A{l}", f"K{l}:M{l}", f"Q{l}"]
    return faixas


def _primeira_celula(faixa):
    if not faixa or not faixa[0]:
        return None
    return faixa[0][0]


def _celulas_k_m(faixa):
    linha = list(faixa[0]) if faixa and faixa[0] else []
    return (linha + [None, None, None])[:3]


def extrai_lidos(respostas):
    """respostas: retorno do batch_get, na ordem de faixas_leitura (3 faixas por alteração)."""
    if len(respostas) % 3:
        raise ValueError("Leitura de conferência com número de faixas inesperado.")
    lidos = []
    for i in range(0, len(respostas), 3):
        valor_atual, saldo, aditivo = _celulas_k_m(respostas[i + 1])
        lidos.append({
            "nr": texto_chave(_primeira_celula(respostas[i])),
            "Valor Atual": to_num(valor_atual),
            "Saldo": to_num(saldo),
            "Valor Aditv": to_num(aditivo),
            "Fase": texto_chave(_primeira_celula(respostas[i + 2])),
        })
    return lidos


def confere_lidos(alteracoes, lidos):
    """Levanta ConflitoPlanilha se alguma linha não bate com o que a tela mostrava."""
    if len(alteracoes) != len(lidos):
        raise ValueError("Conferência com número de linhas diferente das alterações.")
    for a, lido in zip(alteracoes, lidos):
        if texto_chave(a["nr"]) != lido["nr"]:
            raise ConflitoPlanilha(MENSAGEM_CONFLITO)
        for campo in CAMPOS_SALDO:
            if not valores_iguais(campo, a["visto"].get(campo), lido.get(campo)):
                raise ConflitoPlanilha(MENSAGEM_CONFLITO)


def linhas_saldos(alteracoes, lidos, instante):
    """Linhas de auditoria de todas as alterações de saldo. Valor anterior = o que foi lido."""
    out = []
    for a, lido in zip(alteracoes, lidos):
        out += linhas_saldo(a["nr"], a["linha"], lido, a["novo"], instante)
    return out


# ---------------------------------------------------------------- cadastro: linha gravada
_RE_LINHA = re.compile(r"!\$?[A-Za-z]+\$?(\d+)")


def linha_do_append(resposta):
    """Número da linha gravada pelo append_row, lido de updates.updatedRange (ex.: Página1!A27:Q27)."""
    try:
        faixa = resposta["updates"]["updatedRange"]
    except (KeyError, TypeError):
        return None
    m = _RE_LINHA.search(str(faixa))
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------- gravação na planilha
def garante_aba_auditoria(planilha):
    """Obtém a aba Auditoria; cria com cabeçalho se não existir; grava cabeçalho se a linha 1 estiver vazia.

    Não apaga nada e não sobrescreve cabeçalho que já exista.
    """
    import gspread

    try:
        aba = planilha.worksheet(ABA_AUDITORIA)
    except gspread.WorksheetNotFound:
        aba = planilha.add_worksheet(title=ABA_AUDITORIA, rows=1000, cols=len(CABECALHO))
    if not aba.row_values(1):
        aba.update(values=[cabecalho_auditoria()], range_name="A1", value_input_option="RAW")
    return aba


def grava_linhas_auditoria(aba, linhas):
    """Uma única chamada à API para todas as linhas de uma ação (RAW: texto de data não é reinterpretado)."""
    if not linhas:
        return None
    return aba.append_rows(linhas, value_input_option="RAW")
