import io
import json
from datetime import datetime

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

# ==============================================================================
# CONFIGURAÇÃO DA PÁGINA E MODO CLARO FORÇADO
# ==============================================================================
st.set_page_config(
    page_title="Calculadora de Preços — Multi-Marketplace",
    page_icon="🏷️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

LIGHT_MODE_CSS = """
<style>
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
        background-color: #FAF8F5 !important;
        color: #1E1E1E !important;
        color-scheme: light !important;
    }

    [data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        color: #1E1E1E !important;
    }

    input, textarea, select, [data-baseweb="select"] > div, [data-baseweb="input"] > div {
        background-color: #FFFFFF !important;
        color: #1E1E1E !important;
        border-color: #DCD6CE !important;
    }

    .top-banner {
        background-color: #141414;
        color: #FFFFFF;
        padding: 22px 28px;
        border-radius: 16px;
        margin-bottom: 22px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        border-bottom: 4px solid #E8531E;
    }
    .top-banner h1 {
        color: #FFFFFF !important;
        font-size: 26px !important;
        margin: 0 !important;
        font-weight: 800 !important;
    }
    .top-banner p {
        color: #C9C9C9 !important;
        font-size: 14px !important;
        margin: 4px 0 0 0 !important;
    }
    .banner-badge {
        background-color: #242424;
        border: 1px solid #3B3B3B;
        padding: 9px 16px;
        border-radius: 12px;
        color: #FFFFFF !important;
        font-size: 13px;
        font-weight: 600;
    }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF !important;
        border-radius: 14px !important;
        border: 1px solid #EAE6DF !important;
        padding: 12px !important;
        box-shadow: 0 2px 8px rgba(0,0,0,0.03);
    }

    .badge-roas {
        background-color: #E3F9EC;
        color: #0F7B3E !important;
        padding: 3px 10px;
        border-radius: 20px;
        font-size: 12px;
        font-weight: 700;
        display: inline-block;
    }
    .badge-lucro-pos {
        background-color: #E3F9EC;
        color: #0F7B3E !important;
        padding: 5px 12px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        display: inline-block;
    }
    .badge-lucro-neg {
        background-color: #FDE8E8;
        color: #C81E1E !important;
        padding: 5px 12px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        display: inline-block;
    }
    .badge-margem {
        background-color: #EFE5DC;
        color: #8A4B2A !important;
        padding: 5px 12px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        display: inline-block;
    }
    .mkt-pill {
        background-color: #9A4D2E;
        color: #FFFFFF !important;
        padding: 4px 12px;
        border-radius: 20px;
        font-size: 12px;
        font-weight: 700;
        display: inline-block;
        margin-bottom: 10px;
    }
    .weight-tag {
        background-color: #FDECE4;
        color: #D94E1F !important;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 12px;
        font-weight: 600;
    }

    .stButton > button[kind="primary"] {
        background-color: #E8531E !important;
        border-color: #E8531E !important;
        color: #FFFFFF !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
        padding: 0.55rem 1.1rem !important;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #CF4312 !important;
        border-color: #CF4312 !important;
    }
</style>
"""
st.markdown(LIGHT_MODE_CSS, unsafe_allow_html=True)

# ==============================================================================
# INICIALIZAÇÃO SEGURA DO SESSION STATE
# ==============================================================================
DEFAULTS = {
    "prod_nome": "",
    "prod_sku": "",
    "custo_base": 0.0,
    "imposto_pct": 4.0,
    "adicional_imp_pct": 5.0,
    "margem_obj": 20.0,
    "peso_fisico": 0.10,
    "comp": 20.0,
    "larg": 14.0,
    "alt": 6.0,
    "ml_full_ativo": False,
    "ml_full_transporte": 0.0,
    "ml_full_mensal": 0.0,
    "manual_ml_prem": 0.0,
    "manual_ml_clas": 0.0,
    "manual_shopee": 0.0,
    "manual_tiktok": 0.0,
    "manual_amazon": 0.0,
}

MANUAL_KEYS = [
    "manual_ml_prem",
    "manual_ml_clas",
    "manual_shopee",
    "manual_tiktok",
    "manual_amazon",
]


def ensure_state_keys():
    for key, val in DEFAULTS.items():
        st.session_state.setdefault(key, val)


def reset_form():
    for key, val in DEFAULTS.items():
        st.session_state[key] = val


ensure_state_keys()

# ==============================================================================
# PROTEÇÃO POR SENHA SIMPLES
# ==============================================================================
def check_password() -> bool:
    configured_password = st.secrets.get("app_password", "")
    if not configured_password:
        return True

    if st.session_state.get("authenticated", False):
        return True

    st.markdown(
        """
        <div class="top-banner">
            <div>
                <h1>🔐 Acesso Restrito — Calculadora de Preços</h1>
                <p>Digite a senha de acesso para visualizar e salvar simulações.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        st.markdown("### Entrar no painel")
        with st.form("login_form", clear_on_submit=False):
            senha_digitada = st.text_input(
                "Senha de acesso",
                type="password",
                placeholder="Digite sua senha",
                key="login_password_input",
            )
            submitted = st.form_submit_button("Entrar", type="primary")

        if submitted:
            if senha_digitada == str(configured_password):
                st.session_state["authenticated"] = True
                ensure_state_keys()
                st.rerun()
            else:
                st.error("Senha incorreta. Tente novamente.")
    return False


if not check_password():
    st.stop()

ensure_state_keys()

# ==============================================================================
# CONEXÃO COM GOOGLE SHEETS
# ==============================================================================
SHEET_COLUMNS = [
    "id", "data_hora", "produto", "sku", "custo_base", "imposto_pct",
    "adicional_imposto_pct", "margem_objetivo_pct", "peso_fisico",
    "comprimento", "largura", "altura",
    "ml_full_ativo", "ml_full_transporte", "ml_full_mensal",
    "preco_ml_premium", "margem_ml_premium",
    "preco_ml_classico", "margem_ml_classico",
    "preco_shopee", "margem_shopee",
    "preco_tiktok", "margem_tiktok",
    "preco_amazon", "margem_amazon",
    "config_json",
]


@st.cache_resource(ttl=300)
def get_gsheet_worksheet():
    if "gcp_service_account" not in st.secrets or "sheet_url" not in st.secrets:
        return None, None
    try:
        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds = Credentials.from_service_account_info(
            dict(st.secrets["gcp_service_account"]), scopes=scopes
        )
        client = gspread.authorize(creds)
        sh = client.open_by_url(st.secrets["sheet_url"])
        try:
            ws = sh.worksheet("Simulacoes")
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title="Simulacoes", rows="1000", cols=str(len(SHEET_COLUMNS)))
            ws.append_row(SHEET_COLUMNS)

        if not ws.row_values(1):
            ws.append_row(SHEET_COLUMNS)
        return ws, None
    except Exception as e:
        return None, str(e)


def load_history():
    ws, err = get_gsheet_worksheet()
    if ws is not None:
        try:
            return ws.get_all_records()
        except Exception as e:
            st.error(f"Erro ao ler histórico do Google Sheets: {e}")
    elif err:
        st.warning(f"Google Sheets indisponível ({err}). Usando histórico local da sessão.")
    return st.session_state.get("local_history", [])


def save_simulation_to_cloud(row_dict) -> tuple[bool, str | None]:
    ws, err = get_gsheet_worksheet()
    if ws is not None:
        try:
            header = ws.row_values(1)
            if header != SHEET_COLUMNS:
                # Garante que novas colunas existam caso a planilha seja antiga
                for col in SHEET_COLUMNS:
                    if col not in header:
                        header.append(col)
                ws.update("A1", [header])
            ws.append_row([row_dict.get(col, "") for col in header])
            return True, None
        except Exception as e:
            st.session_state.setdefault("local_history", []).insert(0, row_dict)
            return False, str(e)
    st.session_state.setdefault("local_history", []).insert(0, row_dict)
    return False, err or "Secrets do Google Sheets não configurados."


def overwrite_all_history_in_cloud(records):
    ws, err = get_gsheet_worksheet()
    if ws is not None:
        try:
            ws.clear()
            ws.append_row(SHEET_COLUMNS)
            if records:
                ws.append_rows([[r.get(col, "") for col in SHEET_COLUMNS] for r in records])
        except Exception as e:
            st.error(f"Erro ao atualizar planilha no Google Sheets: {e}")
    elif err:
        st.warning(f"Alteração salva apenas na sessão local: {err}")
    st.session_state["local_history"] = records


# ==============================================================================
# TABELAS DE FRETE, TAXAS E MOTOR DE PRECIFICAÇÃO
# ==============================================================================
def get_ml_shipping_and_fixed(price_estimate: float, peso_computado: float) -> tuple[float, float]:
    if price_estimate < 79.0:
        if price_estimate < 29.0:
            taxa_fixa = 6.25
        elif price_estimate < 50.0:
            taxa_fixa = 6.50
        else:
            taxa_fixa = 6.75
        return taxa_fixa, 0.0
    if peso_computado <= 0.3:
        frete = 19.95
    elif peso_computado <= 0.5:
        frete = 21.45
    elif peso_computado <= 1.0:
        frete = 22.45
    elif peso_computado <= 2.0:
        frete = 23.45
    elif peso_computado <= 5.0:
        frete = 25.45
    elif peso_computado <= 9.0:
        frete = 38.95
    else:
        frete = 54.90
    return 0.0, frete


def get_shopee_fees(price_estimate: float, devolucao_facil: bool) -> tuple[float, float]:
    taxa_fixa = 4.00 if price_estimate >= 10.0 else (price_estimate * 0.40)
    if devolucao_facil:
        taxa_fixa += 0.49
    return taxa_fixa, 100.0


def get_tiktok_fees(price_estimate: float) -> tuple[float, float, float]:
    if price_estimate < 50.0:
        return 0.10, 4.00, 0.06
    return 0.06, 6.00, 0.06


def get_amazon_shipping(price_estimate: float, peso_amazon: float, modalidade: str, regiao: str) -> float:
    if modalidade == "FBM — Envio Próprio":
        return 0.0
    if price_estimate < 79.0:
        if peso_amazon <= 0.25:
            frete = 6.95
        elif peso_amazon <= 0.50:
            frete = 7.95
        elif peso_amazon <= 1.00:
            frete = 8.95
        elif peso_amazon <= 2.00:
            frete = 10.95
        else:
            frete = 14.95
    else:
        if peso_amazon <= 0.25:
            frete = 14.95
        elif peso_amazon <= 0.50:
            frete = 16.95
        elif peso_amazon <= 1.00:
            frete = 18.95
        elif peso_amazon <= 2.00:
            frete = 21.95
        elif peso_amazon <= 5.00:
            frete = 26.95
        else:
            frete = 34.95
    if price_estimate >= 200.0 and regiao == "Demais Regiões (N/NE/CO)":
        frete += 5.00
    return frete


def solve_channel_pricing(
    custo_produto: float,
    imposto_efetivo_pct: float,
    margem_alvo_pct: float,
    comissao_pct: float,
    ads_pct: float,
    desconto_pct: float,
    afiliados_pct: float,
    outras_taxas_pct: float,
    taxa_fixa_reais: float,
    frete_reais: float,
    custos_extras_fixos: float = 0.0,
    preco_manual: float | None = None,
    teto_comissao: float | None = None,
    minimo_comissao: float = 0.0,
    is_tiktok: bool = False,
) -> dict:
    soma_pct_variavel = (
        imposto_efetivo_pct + comissao_pct + ads_pct + afiliados_pct + outras_taxas_pct
    ) / 100.0

    if preco_manual is not None and preco_manual > 0:
        preco_venda = preco_manual
        preco_liquido_cliente = preco_venda * (1.0 - desconto_pct / 100.0)

        if is_tiktok:
            c_pct, t_fixa, f_pct = get_tiktok_fees(preco_liquido_cliente)
            comissao_val = preco_liquido_cliente * c_pct
            frete_val = preco_liquido_cliente * f_pct
            taxa_fixa_val = t_fixa
        else:
            comissao_val = preco_liquido_cliente * (comissao_pct / 100.0)
            if teto_comissao is not None:
                comissao_val = min(comissao_val, teto_comissao)
            if minimo_comissao > 0:
                comissao_val = max(comissao_val, minimo_comissao)
            frete_val = frete_reais
            taxa_fixa_val = taxa_fixa_reais

        imposto_val = preco_liquido_cliente * (imposto_efetivo_pct / 100.0)
        ads_val = preco_liquido_cliente * (ads_pct / 100.0)
        afiliados_val = preco_liquido_cliente * (afiliados_pct / 100.0)
        outras_val = preco_liquido_cliente * (outras_taxas_pct / 100.0)

        total_deducoes = (
            custo_produto + imposto_val + comissao_val + ads_val
            + afiliados_val + outras_val + taxa_fixa_val + frete_val + custos_extras_fixos
        )
        lucro = preco_liquido_cliente - total_deducoes
        margem_real = (lucro / preco_liquido_cliente * 100.0) if preco_liquido_cliente > 0 else 0.0

        return {
            "preco_venda": round(preco_venda, 2),
            "preco_cliente": round(preco_liquido_cliente, 2),
            "lucro": round(lucro, 2),
            "margem": round(margem_real, 1),
            "imposto": round(imposto_val, 2),
            "comissao": round(comissao_val, 2),
            "ads": round(ads_val, 2),
            "afiliados": round(afiliados_val, 2),
            "outras_taxas": round(outras_val, 2),
            "taxa_fixa": round(taxa_fixa_val, 2),
            "frete": round(frete_val, 2),
            "extras_fixos": round(custos_extras_fixos, 2),
            "inviavel": False,
        }

    if custo_produto <= 0:
        return {
            "preco_venda": 0.0, "preco_cliente": 0.0, "lucro": 0.0, "margem": 0.0,
            "imposto": 0.0, "comissao": 0.0, "ads": 0.0, "afiliados": 0.0,
            "outras_taxas": 0.0, "taxa_fixa": 0.0, "frete": 0.0, "extras_fixos": 0.0,
            "inviavel": False,
        }

    divisor = 1.0 - (soma_pct_variavel + (margem_alvo_pct / 100.0))
    if divisor <= 0.02:
        return {
            "preco_venda": 0.0, "preco_cliente": 0.0, "lucro": 0.0, "margem": 0.0,
            "imposto": 0.0, "comissao": 0.0, "ads": 0.0, "afiliados": 0.0,
            "outras_taxas": 0.0, "taxa_fixa": 0.0, "frete": 0.0, "extras_fixos": 0.0,
            "inviavel": True,
        }

    custos_fixos_totais = custo_produto + taxa_fixa_reais + frete_reais + custos_extras_fixos
    preco_estimado = custos_fixos_totais / divisor
    for _ in range(4):
        if is_tiktok:
            c_pct, t_fixa, f_pct = get_tiktok_fees(preco_estimado)
            div_tt = 1.0 - ((imposto_efetivo_pct + c_pct * 100 + f_pct * 100 + ads_pct + afiliados_pct + margem_alvo_pct) / 100.0)
            if div_tt <= 0.02:
                break
            preco_estimado = (custo_produto + t_fixa + custos_extras_fixos) / div_tt
        else:
            preco_estimado = custos_fixos_totais / divisor

    fator_desconto = max(0.1, 1.0 - (desconto_pct / 100.0))
    preco_anunciado = preco_estimado / fator_desconto

    return solve_channel_pricing(
        custo_produto=custo_produto,
        imposto_efetivo_pct=imposto_efetivo_pct,
        margem_alvo_pct=margem_alvo_pct,
        comissao_pct=comissao_pct,
        ads_pct=ads_pct,
        desconto_pct=desconto_pct,
        afiliados_pct=afiliados_pct,
        outras_taxas_pct=outras_taxas_pct,
        taxa_fixa_reais=taxa_fixa_reais,
        frete_reais=frete_reais,
        custos_extras_fixos=custos_extras_fixos,
        preco_manual=round(preco_anunciado, 2),
        teto_comissao=teto_comissao,
        minimo_comissao=minimo_comissao,
        is_tiktok=is_tiktok,
    )


def generate_excel_bytes(history_records: list) -> bytes:
    output = io.BytesIO()
    if not history_records:
        df = pd.DataFrame(columns=["Produto", "SKU", "Custo Base", "Full ML (R$)", "ML Premium", "ML Clássico", "Shopee", "TikTok", "Amazon"])
    else:
        rows = []
        for r in history_records:
            full_total = float(r.get("ml_full_transporte", 0) or 0) + float(r.get("ml_full_mensal", 0) or 0)
            rows.append(
                {
                    "Data/Hora": r.get("data_hora", ""),
                    "Produto": r.get("produto", ""),
                    "SKU": r.get("sku", ""),
                    "Custo Base (R$)": float(r.get("custo_base", 0) or 0),
                    "Imposto (%)": float(r.get("imposto_pct", 0) or 0),
                    "Margem Alvo (%)": float(r.get("margem_objetivo_pct", 0) or 0),
                    "Full Ativo": "Sim" if str(r.get("ml_full_ativo", "")).lower() in ("true", "1", "sim") else "Não",
                    "Full Transporte (R$)": float(r.get("ml_full_transporte", 0) or 0),
                    "Full Mensal/Armaz. (R$)": float(r.get("ml_full_mensal", 0) or 0),
                    "Full Total/Unid (R$)": full_total,
                    "ML Premium (R$)": float(r.get("preco_ml_premium", 0) or 0),
                    "Margem ML Prem (%)": float(r.get("margem_ml_premium", 0) or 0),
                    "ML Clássico (R$)": float(r.get("preco_ml_classico", 0) or 0),
                    "Margem ML Clás (%)": float(r.get("margem_ml_classico", 0) or 0),
                    "Shopee (R$)": float(r.get("preco_shopee", 0) or 0),
                    "Margem Shopee (%)": float(r.get("margem_shopee", 0) or 0),
                    "TikTok Shop (R$)": float(r.get("preco_tiktok", 0) or 0),
                    "Margem TikTok (%)": float(r.get("margem_tiktok", 0) or 0),
                    "Amazon (R$)": float(r.get("preco_amazon", 0) or 0),
                    "Margem Amazon (%)": float(r.get("margem_amazon", 0) or 0),
                }
            )
        df = pd.DataFrame(rows)

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Precificacao")
        ws = writer.sheets["Precificacao"]
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col) + 4
            ws.column_dimensions[col[0].column_letter].width = min(max_len, 35)
    return output.getvalue()


# ==============================================================================
# CABEÇALHO SUPERIOR + BOTÃO SAIR
# ==============================================================================
ws_active, _ = get_gsheet_worksheet()
ws_status = "🟢 Google Sheets Conectado" if ws_active is not None else "🟡 Modo Local"
st.markdown(
    f"""
    <div class="top-banner">
        <div>
            <h1>Calculadora de Preços</h1>
            <p>Calcule sua margem real no Mercado Livre (com custos Full), Shopee, TikTok Shop e Amazon.</p>
        </div>
        <div class="banner-badge">
            📊 Comparar taxas e frete &nbsp;|&nbsp; {ws_status}
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if st.secrets.get("app_password"):
    _, sair_col = st.columns([9, 1])
    with sair_col:
        if st.button("Sair"):
            st.session_state["authenticated"] = False
            st.rerun()

# ==============================================================================
# IDENTIFICAÇÃO E CUSTOS GLOBAIS
# ==============================================================================
with st.container(border=True):
    st.markdown("### 🏷️ Identificação e Custos Globais")
    col_n1, col_n2 = st.columns([3, 1])
    with col_n1:
        prod_nome = st.text_input("Nome do Produto *", placeholder="Ex: Camiseta Básica Algodão", key="prod_nome")
    with col_n2:
        prod_sku = st.text_input("SKU / Ref.", placeholder="Ex: CAM-AL-01", key="prod_sku")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        custo_base = st.number_input("Custo Base do Produto (R$) *", min_value=0.0, step=0.50, format="%.2f", key="custo_base")
    with c2:
        imposto_pct = st.number_input("Imposto (%)", min_value=0.0, max_value=100.0, step=0.5, format="%.2f", key="imposto_pct")
    with c3:
        adicional_imp_pct = st.number_input(
            "Adicional na base do imposto (%)",
            min_value=0.0, max_value=100.0, step=0.5, format="%.2f", key="adicional_imp_pct",
            help="Frete e juros tributáveis, como percentual do preço do produto. Use 0 para manter o cálculo atual.",
        )
    with c4:
        margem_obj = st.number_input("Margem Objetivo (%)", min_value=0.0, max_value=95.0, step=1.0, format="%.1f", key="margem_obj")

    imposto_efetivo = imposto_pct * (1.0 + adicional_imp_pct / 100.0)
    st.caption(
        f"Imposto efetivo na simulação: **{imposto_efetivo:.2f}%**. "
        f"{imposto_pct:.1f}% × (1 + {adicional_imp_pct:.1f}% de base adicional). "
        "O adicional não é somado diretamente ao custo do produto."
    )

# ==============================================================================
# PESO E DIMENSÕES
# ==============================================================================
with st.container(border=True):
    st.markdown("### 🛍️ Peso e Dimensões")
    st.caption("Usado pelo Mercado Livre e Amazon — cada um com a sua tabela. Shopee e TikTok não usam peso.")

    p1, p2, p3, p4 = st.columns(4)
    with p1:
        peso_fisico = st.number_input("Peso Físico (Kg)", min_value=0.001, step=0.05, format="%.3f", key="peso_fisico")
    with p2:
        comp = st.number_input("Comprimento (cm)", min_value=1.0, step=1.0, format="%.1f", key="comp")
    with p3:
        larg = st.number_input("Largura (cm)", min_value=1.0, step=1.0, format="%.1f", key="larg")
    with p4:
        alt = st.number_input("Altura (cm)", min_value=1.0, step=1.0, format="%.1f", key="alt")

    peso_cubico = (comp * larg * alt) / 6000.0
    peso_computado = max(peso_fisico, peso_cubico)
    tipo_peso = "Volumétrico" if peso_cubico > peso_fisico else "Físico"
    peso_amazon = peso_computado + 0.020

    st.markdown(
        f"Peso cúbico (C × L × A ÷ 6.000): **{peso_cubico:.3f} kg** &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Peso computado (ML): <span class='weight-tag'>{tipo_peso}</span> **{peso_computado:.3f} kg** &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Peso cobrado pela Amazon (+20 g): <span style='color:#0066CC; font-weight:700;'>{peso_amazon:.3f} kg</span>",
        unsafe_allow_html=True,
    )

# ==============================================================================
# REGRAS DOS MARKETPLACES (4 CANAIS: MERCADO LIVRE + FULL, SHOPEE, TIKTOK, AMAZON)
# ==============================================================================
with st.expander("🔽 Regras dos marketplaces", expanded=True):
    m1, m2 = st.columns(2)

    # --- MERCADO LIVRE (COM OPÇÃO FULL) ---
    with m1:
        with st.container(border=True):
            st.markdown("#### 🤝 Regras Mercado Livre")
            ml_c1, ml_c2 = st.columns(2)
            with ml_c1:
                ml_comissao_prem = st.number_input("COMISSÃO PREMIUM %", value=17.0, min_value=0.0, max_value=50.0, step=0.5)
            with ml_c2:
                ml_comissao_clas = st.number_input("COMISSÃO CLÁSSICO %", value=12.0, min_value=0.0, max_value=50.0, step=0.5)

            est_ml = custo_base * 2.2 if custo_base > 0 else 40.0
            ml_taxa_std, ml_frete_std = get_ml_shipping_and_fixed(est_ml, peso_computado)

            ml_f1, ml_f2 = st.columns(2)
            with ml_f1:
                ml_taxa_fixa = st.number_input("Taxa Fixa (< R$79)", value=float(ml_taxa_std), min_value=0.0, step=0.25, format="%.2f")
            with ml_f2:
                ml_frete = st.number_input("Frete Vendedor (R$)", value=float(ml_frete_std), min_value=0.0, step=0.50, format="%.2f")

            st.divider()
            st.markdown("**⚡ Operação Mercado Envios FULL**")
            ml_full_ativo = st.checkbox(
                "Incluir custos do FULL (Transporte + Custos Mensais)",
                key="ml_full_ativo",
                help="Soma o envio até o centro de distribuição Full e o rateio mensal de armazenagem/operação por unidade.",
            )
            if ml_full_ativo:
                full_c1, full_c2 = st.columns(2)
                with full_c1:
                    ml_full_transporte = st.number_input(
                        "Transporte / Envio p/ Full (R$/unid.)",
                        min_value=0.0,
                        step=0.10,
                        format="%.2f",
                        key="ml_full_transporte",
                        help="Custo unitário de envio/coleta da mercadoria até o CD do Mercado Livre Full.",
                    )
                with full_c2:
                    ml_full_mensal = st.number_input(
                        "Custos Mensais / Armaz. Full (R$/unid.)",
                        min_value=0.0,
                        step=0.10,
                        format="%.2f",
                        key="ml_full_mensal",
                        help="Rateio mensal por unidade (armazenagem, estoque antigo, embalagem/insumos Full).",
                    )
                custo_total_full = ml_full_transporte + ml_full_mensal
                st.caption(f"Custo total do FULL considerado por unidade: **R$ {custo_total_full:,.2f}**")
            else:
                ml_full_transporte = 0.0
                ml_full_mensal = 0.0
                custo_total_full = 0.0

            st.divider()
            ml_ads = st.slider("Custo Marketing / Ads (%) — ML", 0.0, 40.0, 10.7, 0.1)
            if ml_ads > 0:
                st.markdown(f"<span class='badge-roas'>🔥 ROAS {100/ml_ads:.1f}</span>", unsafe_allow_html=True)

            ml_d1, ml_d2 = st.columns(2)
            with ml_d1:
                ml_desc = st.number_input("Desconto (%) ML", value=0.0, min_value=0.0, max_value=90.0, step=1.0)
            with ml_d2:
                ml_afil = st.number_input("Afiliados (%) ML", value=0.0, min_value=0.0, max_value=50.0, step=0.5)

    # --- SHOPEE ---
    with m2:
        with st.container(border=True):
            st.markdown("#### 🛍️ Regras Shopee")
            sh_c1, sh_c2 = st.columns(2)
            with sh_c1:
                sh_comissao = st.number_input("Comissão Shopee (%)", value=20.0, min_value=0.0, max_value=50.0, step=0.5)
            with sh_c2:
                sh_antecipa = st.number_input("Shopee Antecipa (%)", value=0.0, min_value=0.0, max_value=20.0, step=0.5)

            sh_devolucao = st.checkbox("Devolução Fácil (R$ 0,49)", value=True)
            sh_eventos = st.checkbox("Eventos Oficiais (+2.5%)", value=False)

            sh_taxa_std, sh_teto = get_shopee_fees(custo_base * 2.0 if custo_base > 0 else 40.0, sh_devolucao)
            sh_taxa_fixa = st.number_input("Taxa Fixa por Item (R$) — Shopee", value=float(sh_taxa_std), min_value=0.0, step=0.10, format="%.2f")

            st.divider()
            sh_ads = st.slider("Custo Marketing / Ads (%) — Shopee", 0.0, 40.0, 6.8, 0.1)
            if sh_ads > 0:
                st.markdown(f"<span class='badge-roas'>🔥 ROAS {100/sh_ads:.1f}</span>", unsafe_allow_html=True)

            sh_d1, sh_d2 = st.columns(2)
            with sh_d1:
                sh_desc = st.number_input("Desconto (%) Shopee", value=0.0, min_value=0.0, max_value=90.0, step=1.0)
            with sh_d2:
                sh_afil = st.number_input("Afiliados (%) Shopee", value=0.0, min_value=0.0, max_value=50.0, step=0.5)

    m3, m4 = st.columns(2)

    # --- TIKTOK SHOP ---
    with m3:
        with st.container(border=True):
            st.markdown("#### 🎵 Regras TikTok Shop")
            st.info(
                "**Taxas automáticas por preço:**\n"
                "- `< R$ 50`: comissão **10%** + item **R$ 4,00**\n"
                "- `≥ R$ 50`: comissão **6%** + item **R$ 6,00**\n"
                "- Frete (envio): **6%** sobre o preço"
            )
            tt_usar_manual = st.checkbox("Sobrescrever taxas TikTok manualmente", value=False)
            if tt_usar_manual:
                tt_c1, tt_c2 = st.columns(2)
                with tt_c1:
                    tt_com_man = st.number_input("Comissão + Frete (%) TT", value=12.0, min_value=0.0, step=0.5)
                with tt_c2:
                    tt_fix_man = st.number_input("Taxa Fixa (R$) TT", value=6.0, min_value=0.0, step=0.5)
            else:
                tt_com_man, tt_fix_man = 0.0, 0.0

            st.divider()
            tt_ads = st.slider("Custo Marketing / Ads (%) — TikTok", 0.0, 40.0, 0.0, 0.1)
            if tt_ads > 0:
                st.markdown(f"<span class='badge-roas'>🔥 ROAS {100/tt_ads:.1f}</span>", unsafe_allow_html=True)

            tt_d1, tt_d2 = st.columns(2)
            with tt_d1:
                tt_desc = st.number_input("Desconto (%) TikTok", value=0.0, min_value=0.0, max_value=90.0, step=1.0)
            with tt_d2:
                tt_afil = st.number_input("Afiliados (%) TikTok", value=0.0, min_value=0.0, max_value=50.0, step=0.5)

    # --- AMAZON ---
    with m4:
        with st.container(border=True):
            st.markdown("#### 📦 Regras Amazon")
            AMZ_CATEGORIAS = {
                "Saúde e cuidados pessoais — 12%": 12.0,
                "Beleza e Cosméticos — 13%": 13.0,
                "Casa e Cozinha — 15%": 15.0,
                "Eletrônicos e Acessórios — 10%": 10.0,
                "Roupas e Calçados — 15%": 15.0,
                "Ferramentas e Construção — 12%": 12.0,
                "Outras Categorias — 15%": 15.0,
            }
            amz_cat = st.selectbox("Categoria", list(AMZ_CATEGORIAS.keys()), index=0)
            amz_comissao_base = AMZ_CATEGORIAS[amz_cat]
            st.caption(f"Comissão {amz_comissao_base:.0f}% · mínimo R$ 1,00 por item")

            amz_mod = st.selectbox("Modalidade logística", ["DBA — Delivery by Amazon", "FBA — Logística da Amazon", "FBM — Envio Próprio"], index=0)
            amz_regiao = st.selectbox("Região de origem do envio", ["SP - Capital", "Sul / Sudeste (exceto SP Capital)", "Demais Regiões (N/NE/CO)"], index=1)

            amz_frete_std = get_amazon_shipping(custo_base * 2.0 if custo_base > 0 else 40.0, peso_amazon, amz_mod, amz_regiao)
            amz_frete = st.number_input("Tarifa de Envio Amazon (R$)", value=float(amz_frete_std), min_value=0.0, step=0.50, format="%.2f")

            st.markdown("**Parcelamento sem juros**")
            amz_mais_vantagens = st.checkbox("Amazon Mais Vantagens (2,5%)", value=True)
            amz_vantagens = st.checkbox("Amazon Vantagens — parcelamento ou Pix (1,5%)", value=False)

            st.divider()
            amz_ads = st.slider("Custo Marketing / Ads (%) — Amazon", 0.0, 40.0, 6.8, 0.1)
            if amz_ads > 0:
                st.markdown(f"<span class='badge-roas'>🔥 ROAS {100/amz_ads:.1f}</span>", unsafe_allow_html=True)

            amz_d1, amz_d2 = st.columns(2)
            with amz_d1:
                amz_desc = st.number_input("Desconto (%) Amazon", value=0.0, min_value=0.0, max_value=90.0, step=1.0)
            with amz_d2:
                st.text_input("Afiliados (%) Amazon", value="Pago pela Amazon", disabled=True)

# Garante todas as chaves manuais antes de calcular
for mk in MANUAL_KEYS:
    st.session_state.setdefault(mk, 0.0)

# ==============================================================================
# CÁLCULOS DOS CANAIS
# ==============================================================================
res_ml_prem = solve_channel_pricing(
    custo_base, imposto_efetivo, margem_obj, ml_comissao_prem, ml_ads, ml_desc, ml_afil, 0.0,
    ml_taxa_fixa, ml_frete,
    custos_extras_fixos=custo_total_full,
    preco_manual=st.session_state.get("manual_ml_prem", 0.0) if st.session_state.get("manual_ml_prem", 0.0) > 0 else None,
)
res_ml_clas = solve_channel_pricing(
    custo_base, imposto_efetivo, margem_obj, ml_comissao_clas, ml_ads, ml_desc, ml_afil, 0.0,
    ml_taxa_fixa, ml_frete,
    custos_extras_fixos=custo_total_full,
    preco_manual=st.session_state.get("manual_ml_clas", 0.0) if st.session_state.get("manual_ml_clas", 0.0) > 0 else None,
)
res_shopee = solve_channel_pricing(
    custo_base, imposto_efetivo, margem_obj, sh_comissao, sh_ads, sh_desc, sh_afil,
    sh_antecipa + (2.5 if sh_eventos else 0.0), sh_taxa_fixa, 0.0,
    preco_manual=st.session_state.get("manual_shopee", 0.0) if st.session_state.get("manual_shopee", 0.0) > 0 else None,
    teto_comissao=sh_teto,
)
res_tiktok = solve_channel_pricing(
    custo_base, imposto_efetivo, margem_obj, tt_com_man if tt_usar_manual else 6.0,
    tt_ads, tt_desc, tt_afil, 0.0, tt_fix_man if tt_usar_manual else 6.0, 0.0,
    preco_manual=st.session_state.get("manual_tiktok", 0.0) if st.session_state.get("manual_tiktok", 0.0) > 0 else None,
    is_tiktok=not tt_usar_manual,
)
res_amazon = solve_channel_pricing(
    custo_base, imposto_efetivo, margem_obj, amz_comissao_base, amz_ads, amz_desc, 0.0,
    (2.5 if amz_mais_vantagens else 0.0) + (1.5 if amz_vantagens else 0.0), 0.0, amz_frete,
    preco_manual=st.session_state.get("manual_amazon", 0.0) if st.session_state.get("manual_amazon", 0.0) > 0 else None,
    minimo_comissao=1.00,
)

# ==============================================================================
# RESULTADOS FINAIS
# ==============================================================================
st.markdown("### 📊 Resultados Finais")
st.caption("Compare os ganhos reais em cada plataforma ou digite em **Editar Preço Final** para simular um preço manual.")

canais_visiveis = st.multiselect(
    "COMPARAR CANAIS:",
    ["ML Premium", "ML Clássico", "Shopee", "TikTok Shop", "Amazon"],
    default=["ML Premium", "ML Clássico", "Shopee", "TikTok Shop", "Amazon"],
)

cards_config = [
    ("ML Premium", "⚡ ML Premium" + (" (FULL)" if ml_full_ativo else ""), res_ml_prem, "manual_ml_prem", True),
    ("ML Clássico", "📦 ML Clássico" + (" (FULL)" if ml_full_ativo else ""), res_ml_clas, "manual_ml_clas", True),
    ("Shopee", "🛍️ Shopee", res_shopee, "manual_shopee", False),
    ("TikTok Shop", "🎵 TikTok Shop", res_tiktok, "manual_tiktok", False),
    ("Amazon", "📦 Amazon", res_amazon, "manual_amazon", False),
]
active_cards = [c for c in cards_config if c[0] in canais_visiveis]


def render_result_card(col, badge_title, res, manual_key, is_ml_card: bool):
    with col:
        with st.container(border=True):
            st.markdown(f"<span class='mkt-pill'>{badge_title}</span>", unsafe_allow_html=True)
            if res["inviavel"]:
                st.error("⚠️ Soma das taxas + margem ultrapassa 100%.")
                return

            manual_val = st.session_state.get(manual_key, 0.0)
            modo_texto = "✏️ Preço Manual Ativo" if manual_val > 0 else "🎯 Preço Calculado pela Margem"
            st.markdown(f"<div style='font-size:12px; color:#555;'>{modo_texto}</div>", unsafe_allow_html=True)
            st.markdown(f"<div style='font-size:30px; font-weight:800; color:#111; margin: 2px 0 8px 0;'>R$ {res['preco_venda']:,.2f}</div>", unsafe_allow_html=True)

            st.number_input("✏️ Editar Preço Final (0 = auto)", min_value=0.0, step=0.50, format="%.2f", key=manual_key)

            lucro_class = "badge-lucro-pos" if res["lucro"] >= 0 else "badge-lucro-neg"
            st.markdown(
                f"<span class='{lucro_class}'>📈 Lucro: R$ {res['lucro']:,.2f}</span> &nbsp; "
                f"<span class='badge-margem'>% Margem: {res['margem']:.1f}%</span>",
                unsafe_allow_html=True,
            )
            st.divider()

            detalhes = [
                ("Custo do Produto", f"R$ {custo_base:,.2f}"),
                (f"Imposto ({imposto_efetivo:.1f}%)", f"-R$ {res['imposto']:,.2f}"),
                ("Comissão Marketplace", f"-R$ {res['comissao']:,.2f}"),
            ]
            if res["taxa_fixa"] > 0:
                detalhes.append(("Taxa Fixa por Item", f"-R$ {res['taxa_fixa']:,.2f}"))
            if res["frete"] > 0:
                detalhes.append(("Frete / Logística", f"-R$ {res['frete']:,.2f}"))
            if is_ml_card and ml_full_ativo:
                if ml_full_transporte > 0:
                    detalhes.append(("Full — Transporte Envio", f"-R$ {ml_full_transporte:,.2f}"))
                if ml_full_mensal > 0:
                    detalhes.append(("Full — Custos Mensais/Armaz.", f"-R$ {ml_full_mensal:,.2f}"))
            if res["ads"] > 0:
                detalhes.append(("Marketing / Ads", f"-R$ {res['ads']:,.2f}"))
            if res["afiliados"] > 0:
                detalhes.append(("Afiliados", f"-R$ {res['afiliados']:,.2f}"))
            if res["outras_taxas"] > 0:
                detalhes.append(("Outras Taxas / Parcel.", f"-R$ {res['outras_taxas']:,.2f}"))

            for label, val in detalhes:
                r_c1, r_c2 = st.columns([2, 1])
                r_c1.markdown(f"<span style='font-size:13px; color:#444;'>{label}</span>", unsafe_allow_html=True)
                r_c2.markdown(f"<div style='text-align:right; font-size:13px; font-weight:600; color:#111;'>{val}</div>", unsafe_allow_html=True)


for i in range(0, len(active_cards), 3):
    cols = st.columns(3)
    for j, card in enumerate(active_cards[i:i + 3]):
        render_result_card(cols[j], card[1], card[2], card[3], card[4])

# ==============================================================================
# SALVAR E NOVA SIMULAÇÃO
# ==============================================================================
st.write("")
b_col1, b_col2, b_col3, b_col4 = st.columns([1.5, 1.5, 1.2, 1.5])
with b_col2:
    if st.button("💾 Salvar Simulação", type="primary", use_container_width=True):
        if custo_base <= 0:
            st.warning("Informe o Custo Base do Produto antes de salvar.")
        else:
            historico_atual = load_history()
            nome_final = prod_nome.strip() if prod_nome.strip() else f"PRODUTO {len(historico_atual) + 1}"
            sim_id = datetime.now().strftime("%Y%m%d%H%M%S")
            config_snapshot = {
                "prod_nome": nome_final,
                "prod_sku": prod_sku,
                "custo_base": custo_base,
                "imposto_pct": imposto_pct,
                "adicional_imp_pct": adicional_imp_pct,
                "margem_obj": margem_obj,
                "peso_fisico": peso_fisico,
                "comp": comp,
                "larg": larg,
                "alt": alt,
                "ml_full_ativo": ml_full_ativo,
                "ml_full_transporte": ml_full_transporte,
                "ml_full_mensal": ml_full_mensal,
            }
            nova_linha = {
                "id": sim_id,
                "data_hora": datetime.now().strftime("%d/%m/%Y %H:%M"),
                "produto": nome_final,
                "sku": prod_sku or "-",
                "custo_base": round(custo_base, 2),
                "imposto_pct": round(imposto_pct, 2),
                "adicional_imposto_pct": round(adicional_imp_pct, 2),
                "margem_objetivo_pct": round(margem_obj, 1),
                "peso_fisico": peso_fisico,
                "comprimento": comp,
                "largura": larg,
                "altura": alt,
                "ml_full_ativo": "Sim" if ml_full_ativo else "Não",
                "ml_full_transporte": round(ml_full_transporte, 2),
                "ml_full_mensal": round(ml_full_mensal, 2),
                "preco_ml_premium": res_ml_prem["preco_venda"],
                "margem_ml_premium": res_ml_prem["margem"],
                "preco_ml_classico": res_ml_clas["preco_venda"],
                "margem_ml_classico": res_ml_clas["margem"],
                "preco_shopee": res_shopee["preco_venda"],
                "margem_shopee": res_shopee["margem"],
                "preco_tiktok": res_tiktok["preco_venda"],
                "margem_tiktok": res_tiktok["margem"],
                "preco_amazon": res_amazon["preco_venda"],
                "margem_amazon": res_amazon["margem"],
                "config_json": json.dumps(config_snapshot, ensure_ascii=False),
            }
            salvou_nuvem, erro_nuvem = save_simulation_to_cloud(nova_linha)
            if salvou_nuvem:
                st.success(f"Simulação **{nome_final}** salva no Google Sheets!")
            else:
                st.warning(f"Simulação salva apenas localmente. Detalhe do Google Sheets: {erro_nuvem}")
            st.rerun()

with b_col3:
    if st.button("➕ Nova simulação", use_container_width=True):
        reset_form()
        st.rerun()

# ==============================================================================
# HISTÓRICO, BACKUP E EXCEL
# ==============================================================================
st.write("")
history = load_history()

with st.container(border=True):
    h_top1, h_top2, h_top3 = st.columns([2, 1.5, 1])
    with h_top1:
        st.markdown(f"### 🕒 Histórico ({len(history)})")
    with h_top2:
        busca_hist = st.text_input("Pesquisar", placeholder="🔍 Pesquisar produto ou SKU...", label_visibility="collapsed")
    with h_top3:
        ordem_hist = st.selectbox("Ordenar", ["Mais recentes", "Mais antigos", "Maior custo", "Menor custo"], label_visibility="collapsed")

    tb1, tb2, tb3, tb4, tb5 = st.columns(5)
    with tb1:
        st.download_button(
            "📤 Exportar Backup",
            data=json.dumps(history, indent=2, ensure_ascii=False),
            file_name=f"backup_precificacao_{datetime.now().strftime('%Y%m%d')}.json",
            mime="application/json",
            use_container_width=True,
        )
    with tb2:
        uploaded_backup = st.file_uploader("📥 Importar Backup", type=["json"], label_visibility="collapsed")
        if uploaded_backup is not None:
            try:
                imported = json.load(uploaded_backup)
                if isinstance(imported, list):
                    overwrite_all_history_in_cloud(imported)
                    st.success("Backup restaurado com sucesso!")
                    st.rerun()
            except Exception as e:
                st.error(f"Arquivo inválido: {e}")
    with tb3:
        with st.popover("🟠 Atualizar imposto em massa", use_container_width=True):
            novo_imp_massa = st.number_input("Novo Imposto (%)", value=4.0, min_value=0.0, max_value=100.0, step=0.5)
            if st.button("Aplicar em todos", key="btn_imp_massa"):
                for item in history:
                    item["imposto_pct"] = novo_imp_massa
                overwrite_all_history_in_cloud(history)
                st.success("Imposto atualizado!")
                st.rerun()
    with tb4:
        with st.popover("🟣 Atualizar margem em massa", use_container_width=True):
            nova_margem_massa = st.number_input("Nova Margem (%)", value=20.0, min_value=0.0, max_value=95.0, step=1.0)
            if st.button("Aplicar em todos", key="btn_mrg_massa"):
                for item in history:
                    item["margem_objetivo_pct"] = nova_margem_massa
                overwrite_all_history_in_cloud(history)
                st.success("Margem atualizada!")
                st.rerun()
    with tb5:
        st.download_button(
            "📗 Exportar para Excel",
            data=generate_excel_bytes(history),
            file_name=f"simulacoes_precos_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    st.divider()

    filtered = list(history)
    if busca_hist:
        q = busca_hist.lower()
        filtered = [r for r in filtered if q in str(r.get("produto", "")).lower() or q in str(r.get("sku", "")).lower()]

    if ordem_hist == "Mais recentes":
        filtered = list(reversed(filtered))
    elif ordem_hist == "Maior custo":
        filtered = sorted(filtered, key=lambda x: float(x.get("custo_base", 0) or 0), reverse=True)
    elif ordem_hist == "Menor custo":
        filtered = sorted(filtered, key=lambda x: float(x.get("custo_base", 0) or 0))

    if not filtered:
        st.info("Nenhuma simulação salva ainda.")
    else:
        h_cols = st.columns([2.3, 1.1, 1.3, 1.3, 1.3, 1.3, 1.3, 1.0])
        headers = ["PRODUTO", "CUSTO", "PREMIUM", "CLÁSSICO", "SHOPEE", "TIKTOK", "AMAZON", "AÇÕES"]
        for col, h_text in zip(h_cols, headers):
            col.markdown(f"<span style='font-size:11px; font-weight:700; color:#666;'>{h_text}</span>", unsafe_allow_html=True)

        for idx, item in enumerate(filtered):
            r_cols = st.columns([2.3, 1.1, 1.3, 1.3, 1.3, 1.3, 1.3, 1.0])
            full_flag = str(item.get("ml_full_ativo", "")).lower() in ("true", "1", "sim")
            full_tag = " <span class='weight-tag'>FULL</span>" if full_flag else ""
            with r_cols[0]:
                st.markdown(
                    f"**{item.get('produto', '')}**{full_tag}<br>"
                    f"<span style='font-size:12px; color:#666;'>SKU: {item.get('sku', '-')}</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[1]:
                st.markdown(f"R$ {float(item.get('custo_base', 0) or 0):,.2f}")
            with r_cols[2]:
                st.markdown(
                    f"<span style='color:#0F7B3E; font-weight:700;'>🏆 R$ {float(item.get('preco_ml_premium', 0) or 0):,.2f}</span><br>"
                    f"<span style='font-size:11px; color:#666;'>Margem {item.get('margem_ml_premium', 0)}%</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[3]:
                st.markdown(
                    f"<span style='color:#B45309; font-weight:700;'>R$ {float(item.get('preco_ml_classico', 0) or 0):,.2f}</span><br>"
                    f"<span style='font-size:11px; color:#666;'>Margem {item.get('margem_ml_classico', 0)}%</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[4]:
                st.markdown(
                    f"<span style='color:#EA580C; font-weight:700;'>R$ {float(item.get('preco_shopee', 0) or 0):,.2f}</span><br>"
                    f"<span style='font-size:11px; color:#666;'>Margem {item.get('margem_shopee', 0)}%</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[5]:
                st.markdown(
                    f"<span style='color:#E11D48; font-weight:700;'>R$ {float(item.get('preco_tiktok', 0) or 0):,.2f}</span><br>"
                    f"<span style='font-size:11px; color:#666;'>Margem {item.get('margem_tiktok', 0)}%</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[6]:
                st.markdown(
                    f"<span style='color:#0284C7; font-weight:700;'>R$ {float(item.get('preco_amazon', 0) or 0):,.2f}</span><br>"
                    f"<span style='font-size:11px; color:#666;'>Margem {item.get('margem_amazon', 0)}%</span>",
                    unsafe_allow_html=True,
                )
            with r_cols[7]:
                ac1, ac2 = st.columns(2)
                if ac1.button("✏️", key=f"edit_{item.get('id')}_{idx}", help="Carregar no formulário"):
                    try:
                        cfg = json.loads(item.get("config_json", "{}") or "{}")
                        for k, v in cfg.items():
                            if k in DEFAULTS:
                                st.session_state[k] = v
                        for mk in MANUAL_KEYS:
                            st.session_state[mk] = 0.0
                        st.rerun()
                    except Exception:
                        st.warning("Configuração antiga sem snapshot detalhado.")
                if ac2.button("🗑️", key=f"del_{item.get('id')}_{idx}", help="Excluir registro"):
                    new_hist = [r for r in history if str(r.get("id")) != str(item.get("id"))]
                    overwrite_all_history_in_cloud(new_hist)
                    st.rerun()
            st.markdown("<hr style='margin:6px 0; border-color:#F0ECE6;'>", unsafe_allow_html=True)
