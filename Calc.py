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
    "manual_ml_prem": 0.0,
    "manual_ml_clas": 0.0,
    "manual_shopee": 0.0,
    "manual_tiktok": 0.0,
    "manual_shein": 0.0,
    "manual_amazon": 0.0,
}

MANUAL_KEYS = [
    "manual_ml_prem",
    "manual_ml_clas",
    "manual_shopee",
    "manual_tiktok",
    "manual_shein",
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
    "preco_ml_premium", "margem_ml_premium",
    "preco_ml_classico", "margem_ml_classico",
    "preco_shopee", "margem_shopee",
    "preco_tiktok", "margem_tiktok",
    "preco_shein", "margem_shein",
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
            ws.append_row([row_dict.get(col, "") for col in SHEET_COLUMNS])
            return True, None
        except Exception as e:
            st.session_state.setdefault("local_history", []).insert(0, row_dict)
            return False, str(e)
    st.session_state.setdefault("local_history", []).insert(0, row_dict)
    return False, err or "Secrets do Google Sheets não configurados."


def overwrite_all_history_in_cloud(records):
    ws, err = get_gsheet
