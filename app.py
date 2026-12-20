"""Painel de Controle de Contratos (SGC) — Streamlit ligado à planilha Google Sheets.

Fonte:
- Com credenciais em st.secrets (gcp_service_account): lê e grava na planilha.
- Sem credenciais: usa contratos.json local (somente leitura, para testes).
"""
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).parent
SHEET_ID_PADRAO = "1pCcstziOdMJ11-DNv2rUXAQIQfqs-oHQlG7bZW_Ao-U"
ABA = "Página1"
COLUNAS = ["Nr. Contrato", "Esp. Contr", "Descrição", "CNPJ", "Regime Tributário", "Data Início",
           "Data Final", "Vigência", "Revisão", "Vl. Inicial", "Valor Atual", "Saldo", "Valor Aditv",
           "Data Revisão", "Tipo de Serviço", "Responsável"]
CHAVES = ["nr", "especie", "fornecedor", "cnpj", "regime", "inicio", "fim", "vigencia_meses", "revisao",
          "vl_inicial", "valor_atual", "saldo", "aditivos", "data_revisao", "servico", "responsavel"]
SIT_ORDEM = ["Vencido", "Vence em 30 dias", "Vence em 90 dias", "Vigente", "Sem data"]

st.set_page_config(page_title="Painel de Controle de Contratos", layout="wide")

# Assinatura fixa no canto inferior esquerdo (regra do projeto). Sem forçar tema: segue o do sistema.
st.markdown(
    """<style>
    :root{--accent:#1f4e8c;--accent-soft:#e6eef9;--card:#ffffff;--line:#e2e6ec;--muted:#66707f;--bad:#c0392b;--warn:#b7791f;--ok:#2e7d4f;}
    @media (prefers-color-scheme: dark){
      :root{--accent:#7fb0ea;--accent-soft:#213249;--card:#1d222d;--line:#2c3341;--muted:#97a0b1;--bad:#ef7b6e;--warn:#e6b35a;--ok:#5fc08a;}
    }
    .sgc-titulo h1{font-size:22px;margin:0;padding-top:0.5rem}
    .sgc-sub{color:var(--muted);font-size:12px;margin-top:2px}
    .sgc-tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:10px;background:var(--accent-soft);color:var(--accent);margin-left:8px;vertical-align:middle}
    /* abas no estilo do protótipo: texto discreto, sublinhado no ativo */
    button[data-baseweb="tab"]{color:var(--muted);font-weight:400}
    button[data-baseweb="tab"][aria-selected="true"]{color:var(--accent);font-weight:600}
    div[data-baseweb="tab-highlight"]{background-color:var(--accent)!important}
    div[data-baseweb="tab-border"]{background-color:var(--line)!important}
    /* KPIs como cartões */
    div[data-testid="stMetric"]{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
    div[data-testid="stMetric"] label{color:var(--muted);font-size:12px}
    /* cartões de conteúdo (st.container(border=True)) */
    div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:10px}
    /* Created by SS. fixo no canto inferior esquerdo */
.assinatura {position: fixed; left: 12px; bottom: 6px; font-size: 12px; opacity: .7; z-index: 999;}
</style>
<div class="assinatura">Created by SS.</div>""",
    unsafe_allow_html=True,
)
st.markdown(
    """<div class="sgc-titulo"><h1>Painel de Controle de Contratos <span class="sgc-tag">SGC</span></h1>
    <div class="sgc-sub">Contratos de terceiros · fonte: planilha Google Sheets</div></div>""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------- conversões
def to_num(v):
    if v is None:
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
    if isinstance(v, (int, float)):  # número serial do Sheets (UNFORMATTED_VALUE)
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1]))
    return None


def registros_da_planilha(linhas):
    """Converte as linhas do Sheets (primeira = cabeçalho) em lista de dicts normalizados."""
    if not linhas:
        return []
    cab = [str(h).strip() for h in linhas[0]]
    pos = {h: i for i, h in enumerate(cab)}
    out = []
    for row in linhas[1:]:
        if not row or not str(row[0] if row else "").strip():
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
                n = to_num(v)
                d[chave] = int(n) if n is not None else None
            else:
                d[chave] = str(v).strip()
        out.append(d)
    return out


# ---------------------------------------------------------------- fontes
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
def abre_planilha():
    import gspread
    from google.oauth2.service_account import Credentials

    cred = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]),
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    return gspread.authorize(cred).open_by_key(sheet_id()).worksheet(ABA)


@st.cache_data(ttl=300, show_spinner="Lendo a planilha…")
def carrega_planilha():
    ws = abre_planilha()
    linhas = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    return registros_da_planilha(linhas)


@st.cache_data(show_spinner=False)
def carrega_local():
    arquivo = HERE / "contratos.json"
    if not arquivo.exists():
        raise FileNotFoundError(
            "sem credenciais da planilha e sem contratos.json local. "
            "Configure os Secrets (gcp_service_account e sheet_id)."
        )
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    regs = []
    for c in dados["contratos"]:
        d = dict(c)
        d["inicio"] = to_date(c.get("inicio"))
        d["fim"] = to_date(c.get("fim"))
        d["data_revisao"] = to_date(c.get("data_revisao"))
        d["vigencia_meses"] = c.get("vigencia_meses")
        regs.append(d)
    return regs


# ---------------------------------------------------------------- cálculos
def enriquece(regs, hoje):
    linhas = []
    for r in regs:
        d = dict(r)
        d["dias"] = float((d["fim"] - hoje).days) if d.get("fim") else float("nan")
        if pd.isna(d["dias"]):
            d["sit"] = "Sem data"
        elif d["dias"] < 0:
            d["sit"] = "Vencido"
        elif d["dias"] <= 30:
            d["sit"] = "Vence em 30 dias"
        elif d["dias"] <= 90:
            d["sit"] = "Vence em 90 dias"
        else:
            d["sit"] = "Vigente"
        va = d.get("valor_atual") or 0
        sd = d.get("saldo") or 0
        d["valor_atual"] = va
        d["saldo"] = sd
        d["exec"] = max(0.0, min(1.0, (va - sd) / va)) if va > 0 else 0.0
        if d.get("inicio") and d.get("fim") and d["fim"] > d["inicio"]:
            tot = (d["fim"] - d["inicio"]).days
            d["prog"] = max(0.0, min(1.0, (hoje - d["inicio"]).days / tot))
        else:
            d["prog"] = 0.0
        linhas.append(d)
    return linhas


def qualidade(regs):
    out = []
    conta = Counter(r["nr"] for r in regs)
    for r in regs:
        dig = re.sub(r"\D", "", r.get("cnpj") or "")
        if r.get("cnpj") and len(dig) not in (11, 14):
            out.append(("CNPJ/CPF inválido", r, f"'{r['cnpj']}' não tem 11 nem 14 dígitos"))
        if not r.get("regime"):
            out.append(("Regime tributário em branco", r, ""))
        if r.get("aditivos") is not None and r["aditivos"] < 0:
            out.append(("Aditivo negativo", r, f"valor aditivo {r['aditivos']:,.2f}; confirmar se é redução"))
        if r.get("vl_inicial") is not None and r["valor_atual"] < r["vl_inicial"]:
            out.append(("Valor atual menor que o inicial", r, f"inicial {r['vl_inicial']:,.2f} > atual {r['valor_atual']:,.2f}"))
        if r["saldo"] > r["valor_atual"] + 0.01:
            out.append(("Saldo maior que o valor atual", r, ""))
        if not r.get("inicio") or not r.get("fim"):
            out.append(("Data de início ou final ausente", r, ""))
        if conta[r["nr"]] > 1:
            out.append(("Nº de contrato repetido", r, f"aparece {conta[r['nr']]} vezes"))
    return out


def vazio(v):
    return v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT


def brl(v):
    return "—" if vazio(v) else f"R$ {v:,.2f}"


def mi(v):
    return f"R$ {v / 1e6:,.1f} mi"


# ---------------------------------------------------------------- cadastro
def grava_novo(valores):
    ws = abre_planilha()
    ws.append_row(valores, value_input_option="USER_ENTERED")


# ---------------------------------------------------------------- interface
modo_planilha = tem_credenciais()
with st.sidebar:
    st.header("Painel de contratos")
    if modo_planilha:
        st.caption("Fonte: planilha Google Sheets (Página1)")
    else:
        st.caption("Fonte: contratos.json local (somente leitura). Configure as credenciais para usar a planilha.")
    if st.button("Atualizar dados"):
        st.cache_data.clear()
        st.rerun()
    hoje = st.date_input("Data de referência", value=date.today(), format="DD/MM/YYYY")

try:
    base = carrega_planilha() if modo_planilha else carrega_local()
except Exception as e:  # noqa: BLE001 - mostra erro de conexão na tela
    st.error(f"Não consegui ler a planilha: {e}")
    st.stop()

ENR = enriquece(base, hoje)
C = pd.DataFrame(ENR)
if C.empty:
    st.info("A planilha não tem contratos ainda.")
    C = pd.DataFrame(columns=["nr", "fornecedor", "servico", "responsavel", "regime", "sit", "fim", "dias",
                              "valor_atual", "saldo", "exec", "prog", "cnpj", "inicio", "vigencia_meses",
                              "revisao", "data_revisao", "vl_inicial", "aditivos", "especie"])

with st.sidebar:
    resp = st.multiselect("Responsável", sorted(C["responsavel"].dropna().unique()) if len(C) else [])
    serv = st.multiselect("Tipo de serviço", sorted(C["servico"].dropna().unique()) if len(C) else [])
    sits = st.multiselect("Situação", SIT_ORDEM)
    regs_f = st.multiselect("Regime", sorted(C["regime"].replace("", "(em branco)").dropna().unique()) if len(C) else [])
    busca = st.text_input("Buscar (nº, fornecedor, CNPJ)")

F = C.copy()
if resp:
    F = F[F["responsavel"].isin(resp)]
if serv:
    F = F[F["servico"].isin(serv)]
if sits:
    F = F[F["sit"].isin(sits)]
if regs_f:
    F = F[F["regime"].replace("", "(em branco)").isin(regs_f)]
if busca:
    b = busca.lower()
    mascara = [b in f"{r['nr']} {r['fornecedor']} {r['cnpj']}".lower() for _, r in F.iterrows()]
    F = F[pd.Series(mascara, index=F.index, dtype=bool)]

aba_vis, aba_con, aba_venc, aba_novo, aba_qual = st.tabs(
    ["Visão geral", "Contratos", "Vencimentos", "Novo contrato", "Qualidade dos dados"])

# ---- Visão geral
with aba_vis:
    tot = C["valor_atual"].sum()
    sal = C["saldo"].sum()
    venc = C[C["sit"] == "Vencido"]
    p30 = C[C["sit"] == "Vence em 30 dias"]
    p90 = C[C["sit"] == "Vence em 90 dias"]
    k = st.columns(6)
    k[0].metric("Contratos", len(C))
    k[1].metric("Valor atual total", mi(tot))
    k[2].metric("Saldo a executar", mi(sal), f"{(1 - sal / tot) * 100:.1f}% executado" if tot else None, delta_color="off")
    k[3].metric("Vencidos", len(venc), mi(venc["valor_atual"].sum()), delta_color="off")
    k[4].metric("Vencem em 30 dias", len(p30), mi(p30["valor_atual"].sum()), delta_color="off")
    k[5].metric("Vencem em 31–90 dias", len(p90), mi(p90["valor_atual"].sum()), delta_color="off")

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Valor atual por responsável")
        por_resp = C.groupby(C["responsavel"].replace("", "(vazio)"))["valor_atual"].sum().sort_values(ascending=False)
        st.bar_chart(por_resp)
    with c2:
        st.subheader("Top 10 tipos de serviço")
        por_serv = C.groupby(C["servico"].replace("", "(vazio)"))["valor_atual"].sum().sort_values(ascending=False).head(10)
        st.bar_chart(por_serv)

    st.subheader("Situação de vigência")
    sit_tab = C.groupby("sit").agg(contratos=("nr", "count"), valor_atual=("valor_atual", "sum")).reindex(SIT_ORDEM).dropna(how="all")
    st.dataframe(sit_tab, use_container_width=True, column_config={
        "valor_atual": st.column_config.NumberColumn("Valor atual", format="R$ %.2f")})

# ---- Contratos
with aba_con:
    st.caption(f"{len(F)} de {len(C)} contratos · {mi(F['valor_atual'].sum())}")
    colunas = ["nr", "fornecedor", "servico", "responsavel", "fim", "dias", "sit", "valor_atual", "saldo", "exec", "regime"]
    st.dataframe(
        F[colunas].sort_values("fim", na_position="last"),
        use_container_width=True, hide_index=True,
        column_config={
            "nr": "Nº contrato", "fornecedor": "Fornecedor", "servico": "Tipo de serviço",
            "responsavel": "Responsável", "fim": st.column_config.DateColumn("Fim", format="DD/MM/YYYY"),
            "dias": st.column_config.NumberColumn("Dias p/ fim"), "sit": "Situação",
            "valor_atual": st.column_config.NumberColumn("Valor atual", format="R$ %.2f"),
            "saldo": st.column_config.NumberColumn("Saldo", format="R$ %.2f"),
            "exec": st.column_config.ProgressColumn("% executado", min_value=0, max_value=1, format="percent"),
            "regime": "Regime",
        },
    )
    if len(F):
        escolha = st.selectbox("Detalhe do contrato", F.index, format_func=lambda i: f"{F.loc[i, 'nr']} · {F.loc[i, 'fornecedor']}")
        c = F.loc[escolha]
        st.markdown(f"### {c['fornecedor']}")
        st.caption(f"{c['nr']} · {c['especie']} · situação: {c['sit']}")
        d1, d2, d3 = st.columns(3)
        d1.write(f"**CNPJ / CPF:** {c['cnpj'] or '—'}")
        d1.write(f"**Regime:** {c['regime'] or '—'}")
        d1.write(f"**Tipo de serviço:** {c['servico']}")
        d2.write(f"**Responsável:** {c['responsavel']}")
        d2.write(f"**Início:** {'—' if vazio(c['inicio']) else c['inicio']}")
        d2.write(f"**Final:** {'—' if vazio(c['fim']) else c['fim']}")
        d2.write(f"**Vigência (meses):** {'—' if vazio(c['vigencia_meses']) else int(c['vigencia_meses'])}")
        d3.write(f"**Valor inicial:** {brl(c['vl_inicial'])}")
        d3.write(f"**Valor atual:** {brl(c['valor_atual'])}")
        d3.write(f"**Saldo:** {brl(c['saldo'])}")
        d3.write(f"**Valor aditivo:** {brl(c['aditivos'])}")
        st.write("Prazo decorrido")
        st.progress(float(c["prog"]))
        st.write("Executado (valor atual − saldo) / valor atual")
        st.progress(float(c["exec"]))
        st.caption("Vigência e % executado são premissas do protótipo; validar com o financeiro.")

# ---- Vencimentos
with aba_venc:
    v = C[C["fim"].notna() & (C["dias"] >= 0)].copy()
    v["mes"] = v["fim"].apply(lambda d: d.strftime("%Y-%m"))
    por_mes = v.groupby("mes")["valor_atual"].sum().sort_index().head(18)
    st.subheader("Valor atual que termina por mês (data final)")
    st.bar_chart(por_mes)
    st.subheader("Vencidos e vencendo em até 90 dias")
    lista = C[C["fim"].notna() & (C["dias"] <= 90)].sort_values("dias")
    st.dataframe(lista[["nr", "fornecedor", "responsavel", "fim", "dias", "sit", "saldo"]], hide_index=True,
                 use_container_width=True, column_config={
                     "fim": st.column_config.DateColumn("Fim", format="DD/MM/YYYY"),
                     "saldo": st.column_config.NumberColumn("Saldo", format="R$ %.2f")})

# ---- Novo contrato
with aba_novo:
    st.subheader("Cadastrar novo contrato")
    if not modo_planilha:
        st.warning("Cadastro desabilitado: sem credenciais da planilha. Configure st.secrets para gravar.")
    with st.form("novo_contrato", clear_on_submit=True):
        a, b = st.columns(2)
        nr = a.text_input("Nº do contrato *")
        especie = b.text_input("Espécie", value="Compra")
        fornecedor = st.text_input("Fornecedor *")
        cnpj = a.text_input("CNPJ / CPF")
        regime = b.selectbox("Regime tributário", ["", "SIMPLES NACIONAL", "LUCRO PRESUMIDO", "LUCRO REAL",
                                                   "NÃO optante pelo Simples Nacional", "CPF"])
        servico = a.text_input("Tipo de serviço *")
        responsavel = b.text_input("Responsável *")
        inicio = a.date_input("Data de início *", value=date.today(), format="DD/MM/YYYY")
        fim = b.date_input("Data final *", value=date.today(), format="DD/MM/YYYY")
        vl_ini = a.number_input("Valor inicial *", min_value=0.0, step=0.01, format="%.2f")
        va = b.number_input("Valor atual *", min_value=0.0, step=0.01, format="%.2f")
        saldo = a.number_input("Saldo *", min_value=0.0, step=0.01, format="%.2f")
        aditivos = b.number_input("Valor aditivo (0 = atual − inicial)", step=0.01, format="%.2f")
        revisao = a.text_input("Revisão")
        data_rev = b.date_input("Data da revisão", value=None, format="DD/MM/YYYY")
        enviado = st.form_submit_button("Salvar contrato", disabled=not modo_planilha)

    if enviado:
        erro = ""
        if not (nr and fornecedor and servico and responsavel):
            erro = "Preencha os campos obrigatórios (*)."
        elif fim < inicio:
            erro = "A data final é anterior à data de início."
        elif saldo > va:
            erro = "O saldo não pode ser maior que o valor atual."
        if erro:
            st.error(erro)
        else:
            if aditivos == 0:
                aditivos = va - vl_ini
            meses = max(0, round((fim - inicio).days / 30.44))
            linha = [nr, especie, fornecedor, cnpj, regime, inicio.isoformat(), fim.isoformat(), meses,
                     revisao, vl_ini, va, saldo, aditivos,
                     data_rev.isoformat() if data_rev else "", servico, responsavel]
            try:
                grava_novo(linha)
                st.cache_data.clear()
                st.success(f"Contrato {nr} gravado na planilha.")
            except Exception as e:  # noqa: BLE001
                st.error(f"Não consegui gravar na planilha: {e}")

# ---- Qualidade
with aba_qual:
    itens = qualidade(ENR)
    st.caption(f"{len(itens)} pontos para corrigir ou confirmar na planilha.")
    if itens:
        tipos = Counter(t for t, _, _ in itens)
        filtro = st.selectbox("Tipo", ["(todos)"] + sorted(tipos))
        mostra = [(t, r, d) for t, r, d in itens if filtro == "(todos)" or t == filtro]
        st.dataframe(pd.DataFrame([{"Tipo": t, "Nº contrato": r["nr"], "Fornecedor": r["fornecedor"],
                                    "Detalhe": d} for t, r, d in mostra]), hide_index=True, use_container_width=True)
    else:
        st.success("Nenhum ponto de qualidade encontrado.")
