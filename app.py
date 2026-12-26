"""Painel de Controle de Contratos (SGC) - Streamlit ligado à planilha Google Sheets.

A tela do painel é o protótipo SGC (template.html); os dados vêm da planilha.
Cadastro de novo contrato: aba própria do Streamlit, grava na planilha.
Sem credenciais: tenta contratos.json local (somente leitura).
"""
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from auditoria import (CABECALHO, ConflitoPlanilha, agora_manaus, campos_alterados, confere_lidos, extrai_lidos,
                       faixas_leitura, formata_valor, garante_aba_auditoria, grava_linhas_auditoria,
                       linha_do_append, linhas_cadastro, monta_gravacao_saldos, to_date, valor_da_tela)
from dados_planilha import COLUNAS, registros_da_planilha

HERE = Path(__file__).parent
SHEET_ID_PADRAO = "1pCcstziOdMJ11-DNv2rUXAQIQfqs-oHQlG7bZW_Ao-U"
ABA = "Página1"
FASES = ["Iniciar contrato", "Gerando contrato", "Para assinatura", "Assinado"]

st.set_page_config(page_title="Painel de Controle de Contratos", layout="wide")

# Assinatura fixa no canto inferior esquerdo (regra do projeto)
import base64

LOGO_B64 = base64.b64encode((HERE / "assets" / "logo_escuro.png").read_bytes()).decode()
st.markdown(
    f"""<div style="background:#0E1512;border-radius:10px;padding:12px 18px;margin:0 0 12px 0;display:flex;align-items:center;gap:14px">
<img src="data:image/png;base64,{LOGO_B64}" alt="Parente Andrade" style="height:44px">
<div><div style="color:#E6EDE8;font-size:18px;font-weight:700;line-height:1.1">Painel de Controle de Contratos</div>
<div style="color:#93A39A;font-size:12px">Gestão de contratos de terceiros · Compras</div></div></div>""",
    unsafe_allow_html=True,
)
st.markdown(
    """<style>
.assinatura {position: fixed; left: 12px; bottom: 6px; font-size: 12px; opacity: .7; z-index: 999;}
</style>
<div class="assinatura">Created by SS.</div>""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------- fontes
# registros_da_planilha (leitura da Página1) está em dados_planilha.py, testável sem Streamlit.
def tem_credenciais():
    try:
        return "gcp_service_account" in st.secrets
    except Exception:
        return False


def sheet_id():
    try:
        return st.secrets.get("sheet_id", SHEET_ID_PADRAO)
    except Exception:
        return SHEET_ID_PADRAO


@st.cache_resource(show_spinner=False)
def abre_spreadsheet():
    """Objeto da planilha inteira (usado também para a aba Auditoria)."""
    import gspread
    from google.oauth2.service_account import Credentials

    cred = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    return gspread.authorize(cred).open_by_key(sheet_id())


@st.cache_resource(show_spinner=False)
def abre_planilha():
    """Aba Página1 (comportamento de antes, preservado)."""
    return abre_spreadsheet().worksheet(ABA)


@st.cache_data(ttl=300, show_spinner="Lendo a planilha…")
def carrega_planilha():
    ws = abre_planilha()
    linhas = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    return registros_da_planilha(linhas)


def carrega_local():
    arquivo = HERE / "contratos.json"
    if not arquivo.exists():
        raise FileNotFoundError("sem credenciais da planilha. Configure os Secrets (gcp_service_account e sheet_id).")
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    regs = []
    for c in dados["contratos"]:
        d = dict(c)
        for k in ("inicio", "fim", "data_revisao"):
            d[k] = to_date(c.get(k))
        regs.append(d)
    return regs


# ---------------------------------------------------------------- dados para o painel
def qualidade(regs):
    out = []
    conta = Counter(r["nr"] for r in regs)
    for r in regs:
        dig = re.sub(r"\D", "", r.get("cnpj") or "")
        base = {"nr": r["nr"], "fornecedor": r["fornecedor"]}
        if r.get("cnpj") and len(dig) not in (11, 14):
            out.append({**base, "tipo": "CNPJ/CPF inválido", "detalhe": f"Valor '{r['cnpj']}' não tem 11 nem 14 dígitos."})
        if not r.get("regime"):
            out.append({**base, "tipo": "Regime tributário em branco", "detalhe": "Campo vazio na planilha."})
        if (r.get("aditivos") or 0) < 0:
            out.append({**base, "tipo": "Aditivo negativo", "detalhe": f"Valor aditivo = {r['aditivos']:,.2f}. Confirmar se é redução de escopo."})
        if r.get("vl_inicial") is not None and (r.get("valor_atual") or 0) < r["vl_inicial"]:
            out.append({**base, "tipo": "Valor atual menor que o inicial", "detalhe": f"Inicial {r['vl_inicial']:,.2f} > atual {r['valor_atual']:,.2f}."})
        if not r.get("servico") or not r.get("responsavel"):
            out.append({**base, "tipo": "Campo obrigatório vazio", "detalhe": "Tipo de serviço ou responsável em branco."})
        if conta[r["nr"]] > 1:
            out.append({**base, "tipo": "Nº de contrato repetido", "detalhe": f"Aparece {conta[r['nr']]} vezes com fornecedores ou filiais diferentes."})
        if r.get("data_revisao") is None and r.get("revisao") not in (None, "", "0"):
            out.append({**base, "tipo": "Revisão sem data", "detalhe": f"Revisão {r['revisao']} sem data de revisão."})
    return out


def iso(v):
    return v.isoformat() if v else None


def monta_payload(regs, hoje):
    contratos = []
    for r in regs:
        contratos.append({
            "nr": r["nr"], "especie": r["especie"], "fornecedor": r["fornecedor"], "cnpj": r["cnpj"],
            "regime": r["regime"], "inicio": iso(r["inicio"]), "fim": iso(r["fim"]),
            "vigencia_meses": r["vigencia_meses"], "revisao": r["revisao"], "vl_inicial": r["vl_inicial"],
            "valor_atual": r["valor_atual"], "saldo": r["saldo"], "aditivos": r["aditivos"],
            "data_revisao": iso(r["data_revisao"]), "servico": r["servico"], "responsavel": r["responsavel"],
            "fase": r.get("fase") or "",
        })
    return {"hoje": hoje.isoformat(), "fonte": "Planilha Google Sheets · aba Página1",
            "contratos": contratos, "qualidade": qualidade(regs)}


def html_painel(payload):
    html = (HERE / "template.html").read_text(encoding="utf-8")
    # Somente leitura no app: os botões de cadastro ficam ocultos (o cadastro é a aba do Streamlit).
    esconde = "<style>#novo-top,#novo,#copia-novos{display:none!important} header h1{display:none!important}</style></head>"
    html = html.replace("</head>", esconde, 1)
    html = html.replace('<span class="tag">PROTÓTIPO</span>', "")
    return html.replace("/*__DATA__*/null", json.dumps(payload, ensure_ascii=False))


# ---------------------------------------------------------------- cadastro (grava na planilha)
def grava_novo(valores):
    """Acrescenta a linha do contrato. Retorna a resposta do append (updates.updatedRange tem a linha gravada)."""
    return abre_planilha().append_row(valores, value_input_option="USER_ENTERED")


@st.cache_resource(show_spinner=False)
def aba_auditoria():
    """Aba Auditoria, criada e com cabeçalho conferidos uma vez por processo."""
    return garante_aba_auditoria(abre_spreadsheet())


def grava_auditoria(linhas):
    """Grava as linhas de auditoria de uma ação em uma única chamada. Chamar só depois da gravação dos dados."""
    grava_linhas_auditoria(aba_auditoria(), linhas)


def tenta_auditoria(linhas):
    """Tenta a auditoria uma vez, sem nova tentativa automática (um retry poderia duplicar linhas).

    Retorna True se gravou ou se não havia nada a gravar; False se falhou.
    """
    if not linhas:
        return True
    try:
        grava_auditoria(linhas)
        return True
    except Exception:  # noqa: BLE001
        return False


FALHA_COLUNAS = ["Nº contrato", "Linha da planilha", "Campo", "Valor anterior", "Valor novo"]


def resumo_falha(linhas):
    """Só as colunas que o usuário precisa para anotar à mão as linhas que não foram auditadas."""
    idx = [CABECALHO.index(c) for c in FALHA_COLUNAS]
    return [[linha[i] for i in idx] for linha in linhas]


MSG_FALHA_AUDITORIA = "A alteração foi gravada na planilha, mas não foi registrada na aba Auditoria."


def mostra_falha_auditoria(origem):
    """Aviso de auditoria que falhou. Só aparece na aba onde a falha aconteceu (origem: 'cadastro' ou 'saldos').

    Fica na tela até o próximo salvamento (sobrevive ao st.rerun). O Streamlit executa o conteúdo de todas
    as abas a cada rerun, então sem o filtro por origem o mesmo aviso apareceria nas duas abas.
    """
    falha = st.session_state.get("auditoria_falha")
    if not falha or falha.get("origem") != origem:
        return
    import pandas as pd

    st.error(falha["titulo"])
    st.caption("Registre à mão as linhas abaixo. Não tente salvar de novo esses contratos sem conferir a planilha.")
    st.dataframe(pd.DataFrame(falha["linhas"], columns=FALHA_COLUNAS), hide_index=True)


def consulta_cnpj(cnpj):
    """Consulta o CNPJ na BrasilAPI (base pública da Receita Federal)."""
    import urllib.request
    dig = re.sub(r"\D", "", cnpj or "")
    if len(dig) != 14:
        raise ValueError("Informe um CNPJ com 14 dígitos. CPF não tem consulta na Receita.")
    req = urllib.request.Request(f"https://brasilapi.com.br/api/cnpj/v1/{dig}",
                                 headers={"User-Agent": "painel-contratos-sgc"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def formata_fone(ddd_tel):
    """Só telefone fixo: (XX) XXXX-XXXX. Celular não vem da Receita."""
    dig = re.sub(r"\D", "", ddd_tel or "")
    if len(dig) == 10:
        return f"({dig[:2]}) {dig[2:6]}-{dig[6:]}"
    return ""


CAMPOS_CADASTRO = ["cnpj_form", "fornecedor", "regime", "nr", "especie", "servico", "responsavel",
                   "inicio", "fim", "vl_ini", "va", "saldo", "aditivos", "revisao", "data_rev", "fase"]


def buscar_cnpj_cb():
    """Disparado ao sair do campo CNPJ: preenche fornecedor e regime pela Receita."""
    cnpj = st.session_state.get("cnpj_form", "")
    st.session_state["consulta_info"] = ""
    st.session_state["consulta_erro"] = ""
    if len(re.sub(r"\D", "", cnpj or "")) != 14:
        if cnpj:
            st.session_state["consulta_erro"] = "CPF não tem consulta na Receita: preencha o fornecedor e o regime."
        return
    try:
        d = consulta_cnpj(cnpj)
    except Exception as e:  # noqa: BLE001
        st.session_state["consulta_erro"] = f"Não consegui consultar o CNPJ: {e}"
        return
    st.session_state["fornecedor"] = d.get("razao_social") or ""
    if d.get("opcao_pelo_simples"):
        st.session_state["regime"] = "SIMPLES NACIONAL"
    fone = formata_fone(d.get("ddd_telefone_1"))
    st.session_state["consulta_info"] = (
        f"{d.get('razao_social') or '—'} · {d.get('municipio') or '—'}/{d.get('uf') or '—'} · "
        f"situação: {d.get('descricao_situacao_cadastral') or '—'}"
        + (f" · telefone fixo: {fone}" if fone else "")
    )


def form_cadastro(modo_planilha):
    st.subheader("Cadastrar novo contrato")
    if not modo_planilha:
        st.warning("Cadastro desabilitado: sem credenciais da planilha.")
    mostra_falha_auditoria("cadastro")
    if st.session_state.pop("msg_cadastro", None):
        st.success(st.session_state.pop("msg_cadastro_txt", "Contrato gravado na planilha."))
    if st.session_state.pop("limpar_cadastro", False):
        for k in CAMPOS_CADASTRO:
            st.session_state.pop(k, None)

    a, b = st.columns(2)
    cnpj = a.text_input("CNPJ / CPF", key="cnpj_form", on_change=buscar_cnpj_cb,
                        placeholder="Digite o CNPJ: o fornecedor e o regime são buscados na Receita")
    if st.session_state.get("consulta_info"):
        a.caption("Dados da Receita: " + st.session_state["consulta_info"])
    if st.session_state.get("consulta_erro"):
        a.warning(st.session_state["consulta_erro"])
    fornecedor = b.text_input("Fornecedor *", key="fornecedor")

    nr = a.text_input("Nº do contrato *", key="nr")
    especie = b.text_input("Espécie", value="Compra", key="especie")
    regime = a.selectbox("Regime tributário", ["", "SIMPLES NACIONAL", "LUCRO PRESUMIDO", "LUCRO REAL",
                                               "NÃO optante pelo Simples Nacional", "CPF"], key="regime")
    servico = b.text_input("Tipo de serviço *", key="servico")
    responsavel = a.text_input("Responsável *", key="responsavel")
    fase = b.selectbox("Fase", FASES, index=0, key="fase")
    inicio = a.date_input("Data de início *", value=date.today(), format="DD/MM/YYYY", key="inicio")
    fim = b.date_input("Data final *", value=date.today(), format="DD/MM/YYYY", key="fim")
    vl_ini = a.number_input("Valor inicial *", min_value=0.0, step=0.01, format="%.2f", key="vl_ini")
    va = b.number_input("Valor atual *", min_value=0.0, step=0.01, format="%.2f", key="va")
    saldo = a.number_input("Saldo *", min_value=0.0, step=0.01, format="%.2f", key="saldo")
    aditivos = b.number_input("Valor aditivo (0 = atual − inicial)", step=0.01, format="%.2f", key="aditivos")
    revisao = a.text_input("Revisão", key="revisao")
    data_rev = b.date_input("Data da revisão", value=None, format="DD/MM/YYYY", key="data_rev")

    if st.button("Salvar contrato", type="primary", disabled=not modo_planilha):
        erro = ""
        if not (nr and fornecedor and servico and responsavel):
            erro = "Preencha os campos obrigatórios (*)."
        elif fim < inicio:
            erro = "A data final é anterior à data de início."
        elif saldo > va:
            erro = "O saldo não pode ser maior que o valor atual."
        if erro:
            st.error(erro)
            return
        if aditivos == 0:
            aditivos = va - vl_ini
        meses = max(0, round((fim - inicio).days / 30.44))
        dig = re.sub(r"\D", "", cnpj or "")
        if len(dig) == 14:  # mesmo formato da planilha: 00.000.000/0000-00
            cnpj = f"{dig[:2]}.{dig[2:5]}.{dig[5:8]}/{dig[8:12]}-{dig[12:]}"
        linha = [nr, especie, fornecedor, cnpj, regime, inicio.isoformat(), fim.isoformat(), meses,
                 revisao, vl_ini, va, saldo, aditivos,
                 data_rev.isoformat() if data_rev else "", servico, responsavel, fase]
        st.session_state["auditoria_falha"] = None
        try:
            resposta = grava_novo(linha)
        except Exception as e:  # noqa: BLE001
            st.error(f"Não consegui gravar na planilha: {e}")
            return
        st.cache_data.clear()
        # Auditoria só depois da gravação do contrato. Montagem e gravação da auditoria ficam no mesmo try:
        # qualquer falha dela cai no aviso de auditoria, sem estourar a tela. Se o número da linha não vier,
        # a auditoria não é gravada.
        exibe = []
        try:
            linha_gravada = linha_do_append(resposta)
            exibe = linhas_cadastro(nr, linha_gravada if linha_gravada is not None else "não identificada",
                                    COLUNAS, linha, agora_manaus())
            auditou = linha_gravada is not None and tenta_auditoria(exibe)
        except Exception:  # noqa: BLE001
            auditou = False
        if auditou:
            st.session_state["msg_cadastro"] = True
            st.session_state["msg_cadastro_txt"] = f"Contrato {nr} gravado na planilha."
        else:
            st.session_state["auditoria_falha"] = {
                "origem": "cadastro",
                "titulo": MSG_FALHA_AUDITORIA,
                "linhas": resumo_falha(exibe),
            }
        # Formulário limpo nos dois caminhos: o contrato já está na planilha.
        st.session_state["limpar_cadastro"] = True
        st.session_state.pop("consulta_info", None)
        st.rerun()


# ---------------------------------------------------------------- manutenção de saldos
def grava_saldos(alteracoes):
    """alteracoes: lista de dicts com linha, nr, visto (valores que a tela mostrava) e novo.

    Relê da planilha as linhas afetadas antes de gravar. Se Nº contrato ou algum valor não bater,
    levanta ConflitoPlanilha e não grava nada. Grava só as células que mudaram (vazio grava vazio, nunca 0).
    Retorna as linhas de auditoria, uma por célula gravada (não grava a auditoria).
    """
    if not alteracoes:
        return []
    ws = abre_planilha()
    lidos = extrai_lidos(ws.batch_get(faixas_leitura(alteracoes), value_render_option="UNFORMATTED_VALUE"))
    confere_lidos(alteracoes, lidos)
    dados, linhas = monta_gravacao_saldos(alteracoes, lidos, agora_manaus())
    if dados:
        ws.batch_update(dados, value_input_option="USER_ENTERED")
    return linhas


def aba_saldos(base, modo_planilha):
    import pandas as pd

    st.subheader("Manutenção de saldos")
    st.caption("Edite Valor atual, Saldo e Valor aditivo. Ao salvar, só as linhas alteradas são gravadas na planilha.")
    mostra_falha_auditoria("saldos")
    if st.session_state.pop("msg_saldos", None):
        st.success(st.session_state.pop("msg_saldos_txt", "Alterações gravadas na planilha."))
    if not modo_planilha:
        st.warning("Edição desabilitada: sem credenciais da planilha.")
        return
    if not base:
        st.info("A planilha não tem contratos.")
        return

    colunas = ["_linha", "nr", "fornecedor", "servico", "responsavel", "valor_atual", "saldo", "aditivos", "fase"]
    df = pd.DataFrame([{c: r.get(c) for c in colunas} for r in base])
    df = df.rename(columns={"_linha": "Linha", "nr": "Nº contrato", "fornecedor": "Fornecedor",
                            "servico": "Tipo de serviço", "responsavel": "Responsável",
                            "valor_atual": "Valor atual", "saldo": "Saldo", "aditivos": "Valor aditivo",
                            "fase": "Fase"})
    # Chave com versão: depois de salvar, o editor volta limpo em vez de reaplicar edições antigas.
    versao = st.session_state.get("versao_editor", 0)
    editado = st.data_editor(
        df,
        key=f"editor_saldos_{versao}",
        hide_index=True,
        use_container_width=True,
        disabled=["Linha", "Nº contrato", "Fornecedor", "Tipo de serviço", "Responsável"],
        column_config={
            "Valor atual": st.column_config.NumberColumn(format="R$ %.2f", min_value=0.0, step=0.01),
            "Saldo": st.column_config.NumberColumn(format="R$ %.2f", min_value=0.0, step=0.01),
            "Valor aditivo": st.column_config.NumberColumn(format="R$ %.2f", step=0.01),
            "Fase": st.column_config.SelectboxColumn(options=FASES),
        },
    )

    def texto(v):
        v = valor_da_tela(v)
        return "" if v is None else str(v)

    mudancas, erros = [], []
    for (_, orig), (_, novo) in zip(df.iterrows(), editado.iterrows()):
        # Vazio continua vazio (None): a tela não transforma célula vazia em zero.
        visto = {"Valor Atual": valor_da_tela(orig["Valor atual"]), "Saldo": valor_da_tela(orig["Saldo"]),
                 "Valor Aditv": valor_da_tela(orig["Valor aditivo"]), "Fase": texto(orig["Fase"])}
        tela = {"Valor Atual": valor_da_tela(novo["Valor atual"]), "Saldo": valor_da_tela(novo["Saldo"]),
                "Valor Aditv": valor_da_tela(novo["Valor aditivo"]), "Fase": texto(novo["Fase"])}
        if campos_alterados(visto, tela):
            va, sd = tela["Valor Atual"] or 0.0, tela["Saldo"] or 0.0
            if sd > va + 0.005:
                erros.append(f"Contrato {novo['Nº contrato']}: saldo maior que o valor atual.")
            mudancas.append({"linha": int(novo["Linha"]), "nr": str(novo["Nº contrato"]),
                             "visto": visto, "novo": tela})

    st.write(f"{len(mudancas)} linha(s) alterada(s).")
    for e in erros:
        st.error(e)
    if st.button("Salvar alterações na planilha", type="primary", disabled=not mudancas or bool(erros)):
        st.session_state["auditoria_falha"] = None
        try:
            linhas_aud = grava_saldos(mudancas)
        except ConflitoPlanilha as e:  # nada foi gravado
            st.error(str(e))
            return
        except Exception as e:  # noqa: BLE001
            st.error(f"Não consegui gravar na planilha: {e}")
            return
        st.cache_data.clear()
        # Dados gravados: a auditoria é tentada depois, em separado. Falha não desfaz nada.
        if not tenta_auditoria(linhas_aud):
            st.session_state["auditoria_falha"] = {
                "origem": "saldos",
                "titulo": MSG_FALHA_AUDITORIA,
                "linhas": resumo_falha(linhas_aud),
            }
        st.session_state["msg_saldos"] = True
        st.session_state["msg_saldos_txt"] = f"{len(mudancas)} linha(s) gravada(s) na planilha."
        # Rerun: a próxima alteração é comparada com o valor já gravado, não com o antigo.
        st.session_state["versao_editor"] = versao + 1
        st.rerun()


# ---------------------------------------------------------------- página
modo_planilha = tem_credenciais()

with st.sidebar:
    st.caption("Fonte: planilha Google Sheets (Página1)" if modo_planilha else "Fonte: contratos.json local (somente leitura)")
    if st.button("Atualizar dados"):
        st.cache_data.clear()
        st.rerun()

try:
    base = carrega_planilha() if modo_planilha else carrega_local()
except Exception as e:  # noqa: BLE001
    st.error(f"Não consegui ler a planilha: {e}")
    st.stop()

aba_painel, aba_saldos_tab, aba_cadastro = st.tabs(["Painel", "Manutenção de saldos", "Cadastrar contrato"])

with aba_painel:
    payload = monta_payload(base, date.today())
    components.html(html_painel(payload), height=1900, scrolling=True)

with aba_saldos_tab:
    aba_saldos(base, modo_planilha)

with aba_cadastro:
    form_cadastro(modo_planilha)
