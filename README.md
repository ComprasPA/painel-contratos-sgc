# Painel de Controle de Contratos (SGC)

App Streamlit que lê e grava contratos na planilha Google Sheets
"Base dados gestão de contratos" (aba `Página1`).

## Rodar localmente

```
pip install -r requirements.txt
streamlit run app.py
```

Sem credenciais, o app lê `contratos.json` (arquivo local, não versionado) em modo somente leitura.
Se o arquivo não existir, a tela mostra a mensagem de configuração.

## Configurar a planilha

1. No Google Cloud, crie uma conta de serviço e ative a Google Sheets API.
2. Gere uma chave JSON para essa conta.
3. Compartilhe a planilha com o e-mail da conta de serviço, como **Editor**.
4. Preencha os secrets seguindo `.streamlit/secrets.toml.example`:
   - Localmente: copie para `.streamlit/secrets.toml` (esse arquivo está no `.gitignore`).
   - No Streamlit Community Cloud: **App settings > Secrets**.

Nunca versionar credenciais.

## Deploy no Streamlit Community Cloud

1. Em share.streamlit.io, clique em **Create app** e escolha este repositório, branch `main`, arquivo `app.py`.
2. Cole os secrets em **Advanced settings > Secrets**.
3. Atenção: no plano gratuito, cada workspace tem só um app privado. Para o app ficar aberto, o repositório precisa estar público; nesse caso, qualquer pessoa com o link vê os dados que o app mostra.

## Arquivos

- `app.py`: o app.
- `requirements.txt`: dependências.
- `build.py` e `template.html`: gerador do protótipo HTML (não usado pelo app).
