import io
import json
from datetime import datetime

import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

# ==============================================================================
# CONFIGURAÇÃO DA PÁGINA E MODO CLARO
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
# UTILITÁRIOS NUMÉRICOS SEGUROS
# ==============================================================================
def to_float_safe(val, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("R$", "").replace("%", "").replace(" ", "")
    if not s:
        return default
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return default


def is_truthy(val) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "sim", "yes", "s")


# ==============================================================================
# INICIALIZAÇÃO SEGURA DO SESSION STATE
# ==============================================================================
DEFAULTS = {
    "prod_nome": "",
    "prod_sku": "",
    "custo_base": 0.0,
    "custo_embalagem": 0.0,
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
    "editing_id": "",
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
# PROTEÇÃO POR SENHA VIA ST.FORM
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
    "id", "data_hora", "produto", "sku", "custo_base", "custo_embalagem",
    "imposto_pct", "adicional_imposto_pct", "margem_objetivo_pct",
    "peso_fisico", "comprimento", "largura", "altura",
    "ml_full_ativo", "ml_full_transporte", "ml_full_mensal",
    "preco_ml_premium", "margem_ml_premium",
    "preco_ml_classico", "margem_ml_classico",
    "preco_shopee", "margem_shopee",
    "preco_tiktok", "margem_tiktok",
    "preco_amazon", "margem_amazon",
    "config_json",
]

NUMERIC_COLUMNS = {
    "custo_base", "custo_embalagem", "imposto_pct", "adicional_imposto_pct",
    "margem_objetivo_pct", "peso_fisico", "comprimento", "largura", "altura",
    "ml_full_transporte", "ml_full_mensal",
    "preco_ml_premium", "margem_ml_premium",
    "preco_ml_classico", "margem_ml_classico",
    "preco_shopee", "margem_shopee",
    "preco_tiktok", "margem_tiktok",
    "preco_amazon", "margem_amazon",
}


def _prepare_row_values(row_dict: dict, columns: list[str]) -> list:
    prepared = []
    for col in columns:
        val = row_dict.get(col, "")
        if col in NUMERIC_COLUMNS:
            prepared.append(round(to_float_safe(val, 0.0), 4))
        else:
            prepared.append(str(val) if val is not None else "")
    return prepared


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
            ws.append_row(SHEET_COLUMNS, value_input_option="USER_ENTERED")

        if not ws.row_values(1):
            ws.append_row(SHEET_COLUMNS, value_input_option="USER_ENTERED")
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


def save_or_update_simulation_in_cloud(row_dict, replace_id: str = "") -> tuple[bool, str | None]:
    ws, err = get_gsheet_worksheet()
    local_hist = list(st.session_state.get("local_history", []))
    if replace_id:
        local_hist = [r for r in local_hist if str(r.get("id")) != str(replace_id)]
    local_hist.append(row_dict)
    st.session_state["local_history"] = local_hist

    if ws is not None:
        try:
            header = ws.row_values(1)
            if not header:
                header = list(SHEET_COLUMNS)
                ws.append_row(header, value_input_option="USER_ENTERED")
            else:
                updated_header = False
                for col in SHEET_COLUMNS:
                    if col not in header:
                        header.append(col)
                        updated_header = True
                if updated_header:
                    ws.update("A1", [header], value_input_option="USER_ENTERED")

            row_values = _prepare_row_values(row_dict, header)
            if replace_id:
                id_col_idx = header.index("id") + 1 if "id" in header else 1
                all_rows = ws.get_all_values()
                target_row_num = None
                for row_idx in range(2, len(all_rows) + 1):
                    current_vals = all_rows[row_idx - 1]
                    cell_id = current_vals[id_col_idx - 1] if len(current_vals) >= id_col_idx else ""
                    if str(cell_id).strip() == str(replace_id).strip():
                        target_row_num = row_idx
                        break
                if target_row_num is not None:
                    ws.update(f"A{target_row_num}", [row_values], value_input_option="USER_ENTERED")
                    return True, None

            ws.append_row(row_values, value_input_option="USER_ENTERED")
            return True, None
        except Exception as e:
            return False, str(e)
    return False, err or "Secrets do Google Sheets não configurados."


def overwrite_all_history_in_cloud(records):
    ws, err = get_gsheet_worksheet()
    st.session_state["local_history"] = records
    if ws is not None:
        try:
            ws.clear()
            ws.append_row(SHEET_COLUMNS, value_input_option="USER_ENTERED")
            if records:
                rows = [_prepare_row_values(r, SHEET_COLUMNS) for r in records]
                ws.append_rows(rows, value_input_option="USER_ENTERED")
        except Exception as e:
            st.error(f"Erro ao atualizar planilha no Google Sheets: {e}")
    elif err:
        st.warning(f"Alteração salva apenas na sessão local: {err}")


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
    custo_embalagem_unid: float,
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
    custo_unitario_total = custo_produto + custo_embalagem_unid
    soma_pct_variavel = (
        imposto_efetivo_pct + comissao_pct + ads_pct + afiliados_pct + outras_taxas_pct
    ) / 100.0

    div_be = 1.0 - soma_pct_variavel
    if div_be > 0.02 and custo_unitario_total > 0:
        if is_tiktok:
            be_est = (custo_unitario_total + 4.0) / max(
                0.05, 1.0 - ((imposto_efetivo_pct + 16.0 + ads_pct + afiliados_pct) / 100.0)
            )
            _, t_fix_be, _ = get_tiktok_fees(be_est)
            be_val = (custo_unitario_total + t_fix_be) / div_be
        else:
            be_val = (custo_unitario_total + taxa_fixa_reais + frete_reais + custos_extras_fixos) / div_be
        break_even = round(be_val / max(0.1, 1.0 - (desconto_pct / 100.0)), 2)
    else:
        break_even = 0.0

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
            custo_produto + custo_embalagem_unid + imposto_val + comissao_val
            + ads_val + afiliados_val + outras_val + taxa_fixa_val + frete_val + custos_extras_fixos
        )
        lucro = preco_liquido_cliente - total_deducoes
        margem_real = (lucro / preco_liquido_cliente * 100.0) if preco_liquido_cliente > 0 else 0.0

        return {
            "preco_venda": round(preco_venda, 2),
            "preco_cliente": round(preco_liquido_cliente, 2),
            "lucro": round(lucro, 2),
            "margem": round(margem_real, 1),
            "break_even": break_even,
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

    if custo_unitario_total <= 0 and custos_extras_fixos <= 0:
        return {
            "preco_venda": 0.0, "preco_cliente": 0.0, "lucro": 0.0, "margem": 0.0,
            "break_even": 0.0, "imposto": 0.0, "comissao": 0.0, "ads": 0.0,
            "afiliados": 0.0, "outras_taxas": 0.0, "taxa_fixa": 0.0, "frete": 0.0,
            "extras_fixos": 0.0, "inviavel": False,
        }

    divisor = 1.0 - (soma_pct_variavel + (margem_alvo_pct / 100.0))
    if divisor <= 0.02:
        return {
            "preco_venda": 0.0, "preco_cliente": 0.0, "lucro": 0.0, "margem": 0.0,
            "break_even": break_even, "imposto": 0.0, "comissao": 0.0, "ads": 0.0,
            "afiliados": 0.0, "outras_taxas": 0.0, "taxa_fixa": 0.0, "frete": 0.0,
            "extras_fixos": 0.0, "inviavel": True,
        }

    custos_fixos_totais = custo_unitario_total + taxa_fixa_reais + frete_reais + custos_extras_fixos
    preco_estimado = custos_fixos_totais / divisor
    for _ in range(4):
        if is_tiktok:
            c_pct, t_fixa, f_pct = get_tiktok_fees(preco_estimado)
            div_tt = 1.0 - (
                (imposto_efetivo_pct + c_pct * 100 + f_pct * 100 + ads_pct + afiliados_pct + margem_alvo_pct) / 100.0
            )
            if div_tt <= 0.02:
                break
            preco_estimado = (custo_unitario_total + t_fixa + custos_extras_fixos) / div_tt
        else:
            preco_estimado = custos_fixos_totais / divisor

    fator_desconto = max(0.1, 1.0 - (desconto_pct / 100.0))
    preco_anunciado = preco_estimado / fator_desconto

    return solve_channel_pricing(
        custo_produto=custo_produto,
        custo_embalagem_unid=custo_embalagem_unid,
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
        minimo_comissao
