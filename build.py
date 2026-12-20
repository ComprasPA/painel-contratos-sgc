"""Gera index.html (protótipo do Painel de Controle de Contratos) a partir de contratos.json."""
import json, re, datetime as dt, pathlib

HERE = pathlib.Path(__file__).parent
raw = json.loads((HERE / "contratos.json").read_text(encoding="utf-8"))
contratos = raw["contratos"]
HOJE = dt.date(2026, 12, 20)  # data de referência do protótipo

def d(s):
    return dt.date.fromisoformat(s) if s else None

# Qualidade dos dados (calculada aqui para ficar rastreável)
qual = []
text_dates = sorted({c["nr"] + "|" + c["fornecedor"] for c in contratos
                     if any(i[0] == c["nr"] and i[1] == c["fornecedor"] for i in raw["issues_parse"])})
for c in contratos:
    if any(i[0] == c["nr"] and i[1] == c["fornecedor"] for i in raw["issues_parse"]):
        qual.append({"tipo": "Data em texto (convertida)", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": "Início/final gravados como DD/MM/AAAA texto; convertidos na importação."})
    digitos = re.sub(r"\D", "", c["cnpj"])
    if len(digitos) not in (11, 14):
        qual.append({"tipo": "CNPJ/CPF inválido", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Valor '{c['cnpj']}' não tem 11 nem 14 dígitos."})
    if len(digitos) == 14 and not re.fullmatch(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", c["cnpj"].strip()):
        qual.append({"tipo": "CNPJ/CPF inválido", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Formato fora do padrão: '{c['cnpj']}'."})
    if not c["regime"]:
        qual.append({"tipo": "Regime tributário em branco", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": "Campo vazio na planilha."})
    if (c["aditivos"] or 0) < 0:
        qual.append({"tipo": "Aditivo negativo", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Valor aditivo = {c['aditivos']:,.2f}. Confirmar se é redução de escopo."})
    if (c["valor_atual"] or 0) < (c["vl_inicial"] or 0):
        qual.append({"tipo": "Valor atual menor que o inicial", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Inicial {c['vl_inicial']:,.2f} > atual {c['valor_atual']:,.2f}."})
    if c["servico"] == "" or c["responsavel"] == "":
        qual.append({"tipo": "Campo obrigatório vazio", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": "Tipo de serviço ou responsável em branco."})
from collections import Counter
dup = Counter(c["nr"] for c in contratos)
for c in contratos:
    if dup[c["nr"]] > 1:
        qual.append({"tipo": "Nº de contrato repetido", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Aparece {dup[c['nr']]} vezes com fornecedores/filiais diferentes."})
for c in contratos:
    if c["data_revisao"] is None and c["revisao"] not in (None, 0, "0"):
        qual.append({"tipo": "Revisão sem data", "nr": c["nr"], "fornecedor": c["fornecedor"],
                     "detalhe": f"Revisão {c['revisao']} sem data de revisão."})

payload = {"hoje": HOJE.isoformat(), "fonte": "PLANILHA DE GESTÃO DE CONTRATOS DE TERCEIROS - 02.12.2026 REV.xlsx",
           "contratos": contratos, "qualidade": qual}
html = (HERE / "template.html").read_text(encoding="utf-8")
html = html.replace("/*__DATA__*/null", json.dumps(payload, ensure_ascii=False))
(HERE / "index.html").write_text(html, encoding="utf-8")
print("index.html gerado;", len(contratos), "contratos;", len(qual), "apontamentos de qualidade")
print(Counter(q["tipo"] for q in qual))
