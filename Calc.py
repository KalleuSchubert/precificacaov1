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
# UTILITÁRIOS NUMÉRICOS SEGUROS (EVITA 6,7 VIRAR 67)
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

    # Preço mínimo de equilíbrio (lucro zero)
    div_be = 1.0 - soma_pct_variavel
    if div_be > 0.02 and custo_unitario_total > 0:
        if is_tiktok:
            be_est = (custo_unitario_total + 4.0) / max(0.05, 1.0 - ((imposto_efetivo_pct + 16.0 + ads_pct + afiliados_pct) / 100.0))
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
            div_tt = 1.0 - ((imposto_efetivo_pct + c_pct * 100 + f_pct * 100 + ads_pct + afiliados_pct + margem_alvo_pct) / 100.0)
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
        minimo_comissao=minimo_comissao,
        is_tiktok=is_tiktok,
    )


def generate_excel_bytes(history_records: list) -> bytes:
    output = io.BytesIO()
    if not history_records:
        df = pd.DataFrame(columns=["Produto", "SKU", "Custo Base", "Embalagem", "Full ML (R$)", "ML Premium", "ML Clássico", "Shopee", "TikTok", "Amazon"])
    else:
        rows = []
        for r in history_records:
            full_total = to_float_safe(r.get("ml_full_transporte")) + to_float_safe(r.get("ml_full_mensal"))
            rows.append(
                {
                    "Data/Hora": r.get("data_hora", ""),
                    "Produto": r.get("produto", ""),
                    "SKU": r.get("sku", ""),
                    "Custo Base (R$)": to_float_safe(r.get("custo_base")),
                    "Embalagem (R$)": to_float_safe(r.get("custo_embalagem")),
                    "Imposto (%)": to_float_safe(r.get("imposto_pct")),
                    "Margem Alvo (%)": to_float_safe(r.get("margem_objetivo_pct")),
                    "Full Ativo": "Sim" if is_truthy(r.get("ml_full_ativo")) else "Não",
                    "Full Transporte (R$)": to_float_safe(r.get("ml_full_transporte")),
                    "Full Mensal/Armaz. (R$)": to_float_safe(r.get("ml_full_mensal")),
                    "Full Total/Unid (R$)": full_total,
                    "ML Premium (R$)": to_float_safe(r.get("preco_ml_premium")),
                    "Margem ML Prem (%)": to_float_safe(r.get("margem_ml_premium")),
                    "ML Clássico (R$)": to_float_safe(r.get("preco_ml_classico")),
                    "Margem ML Clás (%)": to_float_safe(r.get("margem_ml_classico")),
                    "Shopee (R$)": to_float_safe(r.get("preco_shopee")),
                    "Margem Shopee (%)": to_float_safe(r.get("margem_shopee")),
                    "TikTok Shop (R$)": to_float_safe(r.get("preco_tiktok")),
                    "Margem TikTok (%)": to_float_safe(r.get("margem_tiktok")),
                    "Amazon (R$)": to_float_safe(r.get("preco_amazon")),
                    "Margem Amazon (%)": to_float_safe(r.get("margem_amazon")),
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
            <p>Calcule lucro unitário, break-even e margem real no Mercado Livre (com FULL), Shopee, TikTok Shop e Amazon.</p>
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
    if st.session_state.get("editing_id"):
        st.info(
            f"✏️ Editando simulação salva (`ID: {st.session_state['editing_id']}`). "
            "Ao clicar em **Salvar Simulação**, ela será atualizada na planilha."
        )

    col_n1, col_n2 = st.columns([3, 1])
    with col_n1:
        prod_nome = st.text_input("Nome do Produto *", placeholder="Ex: Camiseta Básica Algodão", key="prod_nome")
    with col_n2:
        prod_sku = st.text_input("SKU / Ref.", placeholder="Ex: CAM-AL-01", key="prod_sku")

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        custo_base = st.number_input("Custo Produto (R$) *", min_value=0.0, step=0.50, format="%.2f", key="custo_base")
    with c2:
        custo_embalagem = st.number_input(
            "Embalagem / Unid. (R$)",
            min_value=0.0, step=0.10, format="%.2f", key="custo_embalagem",
            help="Caixa, etiqueta, plástico bolha ou insumo por unidade vendida.",
        )
    with c3:
        imposto_pct = st.number_input("Imposto (%)", min_value=0.0, max_value=100.0, step=0.5, format="%.2f", key="imposto_pct")
    with c4:
        adicional_imp_pct = st.number_input(
            "Adicional base imposto (%)",
            min_value=0.0, max_value=100.0, step=0.5, format="%.2f", key="adicional_imp_pct",
            help="Frete e juros tributáveis, como percentual do preço do produto. Use 0 para manter o cálculo atual.",
        )
    with c5:
        margem_obj = st.number_input("Margem Objetivo (%)", min_value=0.0, max_value=95.0, step=1.0, format="%.1f", key="margem_obj")

    custo_total_item = custo_base + custo_embalagem
    imposto_efetivo = imposto_pct * (1.0 + adicional_imp_pct / 100.0)
    st.caption(
        f"Custo unitário (produto + embalagem): **R$ {custo_total_item:,.2f}** &nbsp;|&nbsp; "
        f"Imposto efetivo: **{imposto_efetivo:.2f}%** "
        f"({imposto_pct:.1f}% × (1 + {adicional_imp_pct:.1f}% de base adicional))."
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
# REGRAS DOS MARKETPLACES
# ==============================================================================
with st.expander("🔽 Regras dos marketplaces", expanded=False):
    m1, m2 = st.columns(2)

    with m1:
        with st.container(border=True):
            st.markdown("#### 🤝 Regras Mercado Livre")
            ml_c1, ml_c2 = st.columns(2)
            with ml_c1:
                ml_comissao_prem = st.number_input("COMISSÃO PREMIUM %", value=17.0, min_value=0.0, max_value=50.0, step=0.5)
            with ml_c2:
                ml_comissao_clas = st.number_input("COMISSÃO CLÁSSICO %", value=12.0, min_value=0.0, max_value=50.0, step=0.5)

            est_ml = custo_total_item * 2.2 if custo_total_item > 0 else 40.0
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
                        min_value=0.0, step=0.10, format="%.2f", key="ml_full_transporte",
                    )
                with full_c2:
                    ml_full_mensal = st.number_input(
                        "Custos Mensais / Armaz. Full (R$/unid.)",
                        min_value=0.0, step=0.10, format="%.2f", key="ml_full_mensal",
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

            sh_taxa_std, sh_teto = get_shopee_fees(custo_total_item * 2.0 if custo_total_item > 0 else 40.0, sh_devolucao)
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

            amz_frete_std = get_amazon_shipping(custo_total_item * 2.0 if custo_total_item > 0 else 40.0, peso_amazon, amz_mod, amz_regiao)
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

for mk in MANUAL_KEYS:
    st.session_state.setdefault(mk, 0.0)

# ==============================================================================
# CÁLCULOS DOS CANAIS
# ==============================================================================
res_ml_prem = solve_channel_pricing(
    custo_base, custo_embalagem, imposto_efetivo, margem_obj, ml_comissao_prem, ml_ads, ml_desc, ml_afil, 0.0,
    ml_taxa_fixa, ml_frete,
    custos_extras_fixos=custo_total_full,
    preco_manual=st.session_state.get("manual_ml_prem", 0.0) if st.session_state.get("manual_ml_prem", 0.0) > 0 else None,
)
res_ml_clas = solve_channel_pricing(
    custo_base, custo_embalagem, imposto_efetivo, margem_obj, ml_comissao_clas, ml_ads, ml_desc, ml_afil, 0.0,
    ml_taxa_fixa, ml_frete,
    custos_extras_fix
