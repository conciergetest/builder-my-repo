"""Concierge Master — Streamlit + Supabase.

Instalación:
    pip install -r requirements_streamlit.txt
Ejecución:
    streamlit run concierge_master_app.py

Secrets requeridos en .streamlit/secrets.toml:
    SUPABASE_URL = "..."
    SUPABASE_KEY = "..."
    DELETE_PASSWORD = "..."  # opcional, pero recomendado
"""

from __future__ import annotations

import base64
import json
import math
import re
import html
import os
from datetime import datetime, timedelta, date, timezone
from datetime import time as time_cls
from io import BytesIO
from urllib.parse import urlencode

import pandas as pd
import streamlit as st
from supabase import Client, create_client

try:
    from st_aggrid import AgGrid, GridOptionsBuilder, GridUpdateMode, JsCode
except ImportError:
    st.error(
        "Falta la dependencia `streamlit-aggrid`. Ejecuta: "
        "`pip install streamlit-aggrid`"
    )
    st.stop()


# -----------------------------------------------------------------------------
# Configuración
# -----------------------------------------------------------------------------

st.set_page_config(
    page_title="Concierge Master",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Scrollbar personalizado: delgado, track negro, thumb cian neón (página y tablas)
st.markdown(
    """
    <style>
    * { scrollbar-width: thin; scrollbar-color: #22d3ee #000000; }
    *::-webkit-scrollbar { width: 8px; height: 8px; }
    *::-webkit-scrollbar-track { background: #000000; border-radius: 8px; }
    *::-webkit-scrollbar-thumb {
        background: linear-gradient(180deg, #22d3ee, #0e7490);
        border-radius: 8px;
        box-shadow: 0 0 6px rgba(34, 211, 238, 0.6);
    }
    *::-webkit-scrollbar-thumb:hover {
        background: linear-gradient(180deg, #67e8f9, #22d3ee);
        box-shadow: 0 0 12px rgba(103, 232, 249, 0.9);
    }
    *::-webkit-scrollbar-corner { background: #000000; }
    .dvn-scroller, [data-testid="stDataFrame"] * { scrollbar-width: auto !important; scrollbar-color: auto !important; }
    .dvn-scroller::-webkit-scrollbar { width: 8px; height: 8px; }
    .dvn-scroller::-webkit-scrollbar-track { background: #000000; border-radius: 8px; }
    .dvn-scroller::-webkit-scrollbar-thumb { background: linear-gradient(180deg, #22d3ee, #0e7490); border-radius: 8px; box-shadow: 0 0 6px rgba(34, 211, 238, 0.6); }
    .dvn-scroller::-webkit-scrollbar-thumb:hover { background: linear-gradient(180deg, #67e8f9, #22d3ee); box-shadow: 0 0 12px rgba(103, 232, 249, 0.9); }
    .dvn-scroller::-webkit-scrollbar-corner { background: #000000; }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Login por contraseña (va antes del splash)
# -----------------------------------------------------------------------------
def _firma_auth(secret: str, ts: str) -> str:
    import hmac
    import hashlib
    return hmac.new(secret.encode("utf-8"), ts.encode("utf-8"), hashlib.sha256).hexdigest()


def _leer_token_auth(secret: str):
    """Devuelve el timestamp de actividad del token ?k= de la URL, o None si no es válido.
    No usa cookies ni iframes: el token viaja en la URL, así que F5 y los botones internos no piden clave.
    Al cerrar el navegador y abrir la app de nuevo (URL sin token) sí se pide la clave."""
    import hmac
    raw = str(st.query_params.get("k", "") or "")
    if "." not in raw:
        return None
    ts_txt, firma = raw.split(".", 1)
    if not hmac.compare_digest(firma, _firma_auth(secret, ts_txt)):
        return None
    try:
        return int(ts_txt)
    except ValueError:
        return None


def _guardar_token_auth(secret: str) -> None:
    """Escribe en la URL el token firmado con la hora de última actividad."""
    import time as _time
    ts = str(int(_time.time()))
    st.query_params["k"] = f"{ts}.{_firma_auth(secret, ts)}"


def _quitar_token_auth() -> None:
    if "k" in st.query_params:
        del st.query_params["k"]


GLASS_BG_URL = "data:image/avif;base64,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"

@st.cache_data(show_spinner=False)
def _fire_gif_b64() -> str | None:
    """GIF de fuego (base64) para el texto 'Concierge Master' del header."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fire.gif")
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            return base64.b64encode(fh.read()).decode("utf-8")
    return None


LOGIN_EVENTS_TABLE = "login_events"
LOGIN_USER_NAME = "Fred Wayne"
LOGIN_TZ = timezone(timedelta(hours=-6))
LOGIN_ICON_NAME = "Login Verified.webp"


def _login_icon_uri() -> str:
    _pth = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOGIN_ICON_NAME)
    if not os.path.isfile(_pth):
        return ""
    with open(_pth, "rb") as _fh:
        return "data:image/webp;base64," + base64.b64encode(_fh.read()).decode("utf-8")


def _login_db():
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


def _login_registrar(evento: str) -> None:
    """Guarda un intento de login ('success' o 'failed'). Nunca bloquea el login si falla."""
    try:
        hd = {str(k).lower(): str(v) for k, v in dict(st.context.headers).items()}
        ip = hd.get("x-forwarded-for", "").split(",")[0].strip() or hd.get("x-real-ip", "") or "desconocida"
        _login_db().table(LOGIN_EVENTS_TABLE).insert({
            "evento": evento,
            "usuario": LOGIN_USER_NAME,
            "ip": ip[:64],
            "dispositivo": hd.get("user-agent", "")[:200],
        }).execute()
    except Exception:
        pass


def _login_datos():
    """Devuelve (contadores, eventos recientes) o None si la tabla no responde."""
    try:
        def _cuenta(evento=None):
            q = _login_db().table(LOGIN_EVENTS_TABLE).select("id", count="exact")
            if evento:
                q = q.eq("evento", evento)
            return q.execute().count or 0

        ult = (_login_db().table(LOGIN_EVENTS_TABLE).select("created_at")
               .eq("evento", "success").order("created_at", desc=True).limit(1).execute().data or [])
        recientes = (_login_db().table(LOGIN_EVENTS_TABLE).select("evento,ip,created_at")
                     .order("created_at", desc=True).limit(8).execute().data or [])
        cont = {
            "total": _cuenta(),
            "ok": _cuenta("success"),
            "fail": _cuenta("failed"),
            "last": ult[0]["created_at"] if ult else None,
        }
        return cont, recientes
    except Exception:
        return None


def _li_hora(ts, con_fecha: bool = False) -> str:
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        fmt = "%b %d, %I:%M %p" if con_fecha else "%I:%M:%S %p"
        return d.astimezone(LOGIN_TZ).strftime(fmt).replace(" 0", " ").lstrip("0")
    except Exception:
        return "--:--"


def _li_card(label: str, value: str, color: str) -> str:
    return ('<div class="li-card" style="--c:' + color + '"><div class="li-lbl">' + label
            + '</div><div class="li-val">' + value + '</div></div>')


LOGIN_INFO_CSS = """<style>
.st-key-login_info_panel { position:fixed !important; top:calc(7vh + 128px); left:calc(50% + 272px); width:340px; z-index:60; }
.st-key-login_info_panel > div { width:100%; }
.li-root { box-sizing:border-box; min-height:430px; font-family:'Cinzel',Georgia,serif; background:radial-gradient(ellipse at 50% 30%, #1d2630 0%, #0d1219 70%);
  border:1px solid rgba(0,229,255,.55); border-radius:10px; box-shadow:0 0 24px rgba(0,229,255,.22), inset 0 0 30px rgba(0,0,0,.6);
  padding:14px 14px 16px 14px; color:#e8dcc0; }
.li-title { color:#00e5ff; font-size:15px; letter-spacing:1px; text-shadow:0 0 6px rgba(0,229,255,.5);
  border-bottom:1px solid rgba(0,229,255,.3); padding-bottom:8px; margin-bottom:12px; }
.li-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.li-card { border:1px solid rgba(255,255,255,.12); border-left:3px solid var(--c); border-radius:6px; padding:8px 10px; background:rgba(0,0,0,.35); }
.li-lbl { font-size:11px; color:#c9c2ad; letter-spacing:.4px; }
.li-val { font-size:20px; font-weight:700; color:var(--c); text-shadow:0 0 8px var(--c); font-family:'Segoe UI',sans-serif; margin-top:2px; }
.li-sub { color:#ffd84a; font-size:12px; letter-spacing:.8px; margin:14px 0 6px 0; }
.li-list { display:flex; flex-direction:column; gap:6px; max-height:260px; overflow:auto; }
.li-ev { display:grid; grid-template-columns:22px 92px 1fr; align-items:center; gap:6px; font-family:'Segoe UI',sans-serif;
  font-size:12px; background:rgba(0,0,0,.3); border-radius:5px; padding:6px 8px; }
.li-ico { width:18px; height:18px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; font-size:11px; color:#fff; }
.li-ico.ok { background:#1f9d55; box-shadow:0 0 6px #3ddc84; }
.li-ico.bad { background:#c0202e; box-shadow:0 0 6px #ff5a66; }
.li-time { color:#7ff6ff; font-family:'Courier New',monospace; font-size:11px; }
.li-txt { color:#e8dcc0; line-height:1.3; }
.li-txt small { color:#9fb3c8; }
.li-empty { color:#9fb3c8; font-family:'Segoe UI',sans-serif; font-size:12px; padding:8px; }
@media (max-width:1100px) { .st-key-login_info_panel { position:static !important; width:min(520px,92vw) !important; margin:14px auto 0 auto !important; } }
</style>"""


def _login_info_panel() -> None:
    """Pantallita junto al login: intentos, exitosos, fallidos y eventos recientes."""
    datos = _login_datos()
    if datos is None:
        st.markdown('<div class="li-root"><div class="li-empty">No se pudo leer la tabla login_events en Supabase.</div></div>'
                    + LOGIN_INFO_CSS, unsafe_allow_html=True)
        return
    cont, recientes = datos
    cards = (
        _li_card("Login Attempts", str(cont["total"]), "#00e5ff")
        + _li_card("Successful Logins", str(cont["ok"]), "#3ddc84")
        + _li_card("Failed Attempts", str(cont["fail"]), "#ff5a66")
        + _li_card("Last Login", _li_hora(cont["last"], con_fecha=True) if cont["last"] else "—", "#ffd84a")
    )
    filas = ""
    for ev in recientes:
        ok = ev.get("evento") == "success"
        ip = html.escape(str(ev.get("ip") or "desconocida"))
        txt = ("User '" + html.escape(LOGIN_USER_NAME) + "' logged in") if ok else "Failed login attempt"
        filas += ('<div class="li-ev"><span class="li-ico ' + ("ok" if ok else "bad") + '">'
                  + ("&#10003;" if ok else "&#10005;") + '</span><span class="li-time">'
                  + _li_hora(ev.get("created_at")) + '</span><span class="li-txt">' + txt
                  + '<br><small>from ' + ip + '</small></span></div>')
    if not filas:
        filas = '<div class="li-empty">Sin eventos todavía.</div>'
    st.markdown(
        '<div class="li-root"><div class="li-title">Security Monitor</div>'
        '<div class="li-grid">' + cards + '</div>'
        '<div class="li-sub">Recent Security Events</div>'
        '<div class="li-list">' + filas + '</div></div>',
        unsafe_allow_html=True,
    )
    st.markdown(LOGIN_INFO_CSS, unsafe_allow_html=True)


def _login_info_toggle() -> None:
    st.session_state.login_info_open = not st.session_state.get("login_info_open", False)


GLOW_NAV_ITEMS = [
    ("vip", "#ffc107", "🌟", "POSIBLES VIP"),
    ("guests", "#ffa117", "👥", "HUÉSPEDES"),
    ("pending", "#0fc70f", "📌", "PENDING"),
    ("tools", "#1e9bff", "🛠", "TOOLS"),
    ("occ", "#b145e9", "📊", "REP. OCC"),
]


def _glow_icon_uri(path: str, color: str) -> str:
    return ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' "
            "stroke='" + color + "' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E"
            "%3Cpath d='" + path + "'/%3E%3C/svg%3E")


_GLOW_NAV_FLAG = {"vip": "open_vip_candidates", "guests": "open_guests", "pending": "open_pending"}


def _glow_nav_select(i: int) -> None:
    key = GLOW_NAV_ITEMS[i][0]
    st.session_state.glow_nav_active = i
    if key in _GLOW_NAV_FLAG:
        st.session_state[_GLOW_NAV_FLAG[key]] = True
    else:
        st.session_state.glow_nav_open = key


ARCO_ICON_PATHS = {
    "guest": "%3Ccircle cx='9' cy='8' r='3.5'/%3E%3Cpath d='M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6'/%3E%3Ccircle cx='17' cy='9' r='2.6'/%3E%3Cpath d='M16 14.2c3 .1 5.5 1.9 5.5 5.3'/%3E",
    "tools": "%3Cpath d='M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.5 2.5-2.5-.5-.5-2.5z'/%3E",
    "qa": "%3Cpath d='M13 2L3 14h9l-1 8 10-12h-9l1-8z'/%3E",
    "analytics": "%3Cpath d='M4 20V10M10 20V4M16 20v-8M22 20H2'/%3E",
}
ARCO_SVG_OPEN = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23ffffff' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E"
ARCO_SVG_CLOSE = "%3C/svg%3E"

# (key, label, color, offset px). Offsets draw the arc (more to the right going down).
ARCO_FUNC_ROWS = [
    ("guest", "GUEST SERVICES", "#22d3ee", 0),
    ("tools", "HERRAMIENTAS", "#1e9bff", 12),
    ("qa", "QUICK ACCESS", "#a3e635", 24),
    ("analytics", "ANALYTICS", "#7c3aed", 36),
]


def _toggle_menu_arco() -> None:
    st.session_state.menu_arco_open = not st.session_state.get("menu_arco_open", False)
    st.session_state["arco_sub"] = None


def _arco_toggle(key: str) -> None:
    st.session_state["arco_sub"] = None if st.session_state.get("arco_sub") == key else key


def _arco_close() -> None:
    st.session_state["menu_arco_open"] = False
    st.session_state["arco_sub"] = None


def _top_bonus() -> None:
    st.query_params["skip_splash"] = "1"
    st.query_params["action"] = "bonus"


def _arco_bonus() -> None:
    _arco_close()
    st.query_params["skip_splash"] = "1"
    st.query_params["action"] = "bonus"


def _arco_wayne() -> None:
    _arco_close()
    st.session_state["wa_info_open"] = True


def _arco_analytics() -> None:
    _arco_close()
    st.session_state["analytics_open"] = True


def _menu_arco_css() -> str:
    css = [
        ".st-key-menu_front { position:relative !important; overflow:visible !important; z-index:2000 !important; }",
        'div[data-testid="stColumn"]:has(.st-key-menu_front), div[data-testid="stHorizontalBlock"]:has(.st-key-menu_front), div[data-testid="stElementContainer"]:has(.st-key-menu_front) { position:relative !important; z-index:2000 !important; overflow:visible !important; }',
        ".st-key-menu_front .st-key-arco_overlay { position:absolute !important; top:100%; left:50%; transform:translateX(-50%); z-index:1000 !important; width:400px !important; max-width:400px !important; box-sizing:border-box !important; margin:6px 0 0 0 !important; padding:16px 14px 14px 14px !important; border-radius:18px !important; background:url('__ARCO_BG__') center / cover no-repeat !important; border:1px solid rgba(255,215,0,.45) !important; box-shadow:0 0 22px rgba(255,215,0,.18) !important; }",
        'div[class*="st-key-arco_btn_"] button { min-height:46px !important; border-radius:999px !important; border:1.5px solid rgba(255,255,255,.45) !important; color:#ffffff !important; background:color-mix(in srgb, var(--arco-c) 38%, #0a0e16) !important; box-shadow:0 0 5px color-mix(in srgb, var(--arco-c) 28%, transparent) !important; padding:6px 16px !important; }',
        'div[class*="st-key-arco_btn_"] button > div { justify-content:flex-start !important; width:100% !important; }',
        "div[class*=\"st-key-arco_btn_\"] button p { margin:0 !important; font:800 13px 'Segoe UI',Arial,sans-serif !important; letter-spacing:.6px !important; color:#ffffff !important; text-shadow:0 1px 3px #000 !important; text-align:left !important; }",
        'div[class*="st-key-arco_btn_"] button:hover { filter:brightness(1.08); }',
        'div[class*="st-key-arco_btn_"] button:focus, div[class*="st-key-arco_btn_"] button:active { box-shadow:0 0 5px color-mix(in srgb, var(--arco-c) 28%, transparent) !important; }',
    ]
    for key, _label, color, off in ARCO_FUNC_ROWS:
        css.append('div[class*="st-key-arco_btn_' + key + '"] { --arco-c:' + color + '; margin-left:' + str(off) + 'px !important; width:calc(100% - ' + str(off) + 'px) !important; }')
        css.append(
            'div[class*="st-key-arco_btn_' + key + '"] button::before { content:""; display:inline-block; width:20px; height:20px; flex:0 0 20px; margin-right:12px; '
            'background:url("' + ARCO_SVG_OPEN + ARCO_ICON_PATHS[key] + ARCO_SVG_CLOSE + '") center / contain no-repeat; }'
        )
    css += [
        'div[class*="st-key-arco_sub_"] { margin-left:40px !important; width:calc(100% - 40px) !important; }',
        'div[class*="st-key-arco_sub_"] button { min-height:38px !important; border-radius:999px !important; background:rgba(10,14,22,.92) !important; border:1px solid rgba(255,255,255,.35) !important; box-shadow:none !important; padding:4px 14px !important; }',
        "div[class*=\"st-key-arco_sub_\"] button > div { justify-content:flex-start !important; width:100% !important; }",
        "div[class*=\"st-key-arco_sub_\"] button p { margin:0 !important; font:700 12px 'Segoe UI',Arial,sans-serif !important; letter-spacing:.4px !important; color:#e9f3ff !important; text-align:left !important; }",
        'div[class*="st-key-arco_sub_"] button:hover { background:rgba(255,255,255,.14) !important; }',
        'div[class*="st-key-arco_btn_close"] { margin-left:318px !important; width:50px !important; }',
        'div[class*="st-key-arco_btn_close"] button { width:50px !important; min-height:50px !important; height:50px !important; padding:0 !important; border-radius:50% !important; background:#d4af37 !important; border:2px solid #f3e3a1 !important; box-shadow:0 0 10px rgba(212,175,55,.45) !important; }',
        'div[class*="st-key-arco_btn_close"] button > div { justify-content:center !important; }',
        "div[class*=\"st-key-arco_btn_close\"] button p { font:900 24px 'Segoe UI',Arial,sans-serif !important; color:#1a1405 !important; text-align:center !important; text-shadow:none !important; }",
    ]
    css = [c.replace("__ARCO_BG__", GLASS_BG_URL) for c in css]
    return "<style>" + "\n".join(css) + "</style>"


def _arco_sub_items(key: str) -> None:
    if key == "guest":
        for _gk, _glabel, _gflag, _gpath in GLASS_ACTIONS:
            if st.button(_glabel, key="arco_sub_act_" + _gk, use_container_width=True):
                _arco_close()
                st.query_params["skip_splash"] = "1"
                _menu_go(**{_gflag: True})
    elif key == "tools":
        st.button("FRED WAYNE", key="arco_sub_wayne", use_container_width=True, on_click=_arco_wayne)
    elif key == "qa":
        st.markdown('<div style="margin-left:30px;">' + GLASS_QA_LINKS_HTML + '</div>', unsafe_allow_html=True)


def _menu_arco_panel() -> None:
    st.markdown(_menu_arco_css(), unsafe_allow_html=True)
    sub = st.session_state.get("arco_sub")
    with st.container(key="arco_overlay"):
        for key, label, _color, _off in ARCO_FUNC_ROWS:
            if key == "analytics":
                st.button(label, key="arco_btn_analytics", use_container_width=True, on_click=_arco_analytics)
                continue
            arrow = "▾" if sub == key else "▸"
            st.button(label + "  " + arrow, key="arco_btn_" + key, use_container_width=True, on_click=_arco_toggle, args=(key,))
            if sub == key:
                _arco_sub_items(key)
        st.button("✕", key="arco_btn_close", on_click=_toggle_menu_arco)


def _glow_nav_bar() -> None:
    """Barra brillante de 5 iconos, en línea dentro de la fila de filtros."""
    activo = int(st.session_state.get("glow_nav_active", 0))
    css = ["<style>",
           ".st-key-glow_nav { position:relative !important; width:100% !important; height:44px;"
           "  background:linear-gradient(120deg,#1c0a57 0%,#2e006e 45%,#14006b 75%,#08022c 100%); border:1px solid rgba(160,120,255,.28); border-radius:14px;"
           " box-shadow:0 12px 34px rgba(0,0,0,.55), 0 0 0 1px rgba(255,255,255,.08); }",
           'html body div[data-testid="stHorizontalBlock"]:has(.st-key-glow_nav) > div[data-testid="stColumn"]:has(.st-key-glow_nav):not(:has(.st-key-category_chart_panel)) { flex:0 0 290px !important; width:290px !important; max-width:290px !important; min-width:0 !important; }',
           ".st-key-glow_nav > div { width:100% !important; height:100%; }",
           ".st-key-glow_nav [data-testid='stHorizontalBlock'] { gap:0 !important; height:100%; align-items:center; }",
           ".st-key-glow_nav [data-testid='stColumn'] { padding:0 !important; min-width:0 !important; }",
           ".st-key-glow_nav [data-testid='stButton'] { width:100% !important; }",
           ".st-key-glow_nav [data-testid='stButton'] button { position:relative; width:100% !important; height:44px !important;"
           " min-height:0 !important; background:transparent !important; border:none !important; box-shadow:none !important;"
           " padding:0 !important; font-size:0 !important; color:transparent !important; overflow:visible !important; }",
           ".st-key-glow_nav [data-testid='stButton'] button p { display:none !important; }",
           ".st-key-glow_nav [data-testid='stButton'] button::before { content:''; position:absolute; left:50%; top:50%;"
           " width:36px; height:36px; margin:-18px 0 0 -18px; border-radius:50%; background:transparent;"
           " transition:transform .45s cubic-bezier(.3,1.4,.5,1), background .3s, box-shadow .3s; }",
           ".st-key-glow_nav [data-testid='stButton'] button::after { content:''; position:absolute; left:50%; top:50%;"
           " width:18px; height:18px; margin:-9px 0 0 -9px; background-size:contain; background-repeat:no-repeat;"
           " background-position:center; transition:transform .45s cubic-bezier(.3,1.4,.5,1); }",
           ".st-key-glow_nav [data-testid='stButton'] button:hover::after { transform:scale(1.35); }",
           ]
    for idx, (key, clr, path, _lbl) in enumerate(GLOW_NAV_ITEMS):
        sel = ".st-key-glow_nav .st-key-glow_nav_" + key + " button"
        emo = path.replace("'", "")
        css.append(sel + "::after { content:'" + emo + "'; background-image:none; font-size:22px; line-height:24px;"
                   " text-align:center; color:#ffffff; width:24px; height:24px; margin:-12px 0 0 -12px; }")
        if idx == activo:
            css.append(sel + "::before { background:" + clr + ";"
                       " box-shadow:0 0 5px " + clr + ", 0 0 16px " + clr + ", 0 0 28px " + clr + "66; }")
        else:
            css.append(sel + ":hover::before { background:rgba(255,200,60,.22);"
                       " box-shadow:0 0 6px #ffd54a, 0 0 16px #f5b82e, 0 0 28px #d4a01766; }")
    css.append("</style>")
    st.markdown("".join(css), unsafe_allow_html=True)
    with st.container(key="glow_nav"):
        cols = st.columns(len(GLOW_NAV_ITEMS), gap="small")
        for idx, (key, clr, path, lbl) in enumerate(GLOW_NAV_ITEMS):
            with cols[idx]:
                with st.container(key="glow_nav_" + key):
                    st.button(" ", key="glow_nav_btn_" + key, on_click=_glow_nav_select, args=(idx,),
                              use_container_width=True, help=lbl)


OTP_LOGIN_HTML = r"""
<!doctype html>
<html>
<head>
<style>
  body { margin:0; background:transparent; }
  .otp { display:flex; justify-content:center; gap:7px; padding:6px 0; }
  .otp input { width:40px; height:50px; box-sizing:border-box; text-align:center; font-size:22px; font-weight:700; color:#ffd84a; -webkit-text-fill-color:#ffd84a; text-shadow:0 0 8px rgba(255,216,74,.9); background:#0b0d1a; border:2px solid #2a2f55; border-radius:12px; outline:none; transition:all .3s ease; caret-color:transparent; }
  .otp input:focus { background:#171d3d; border-color:#a5a6ff; box-shadow:0 0 18px #6366f1, 0 0 6px #a5a6ff; transform:scale(1.07); }
  .otp input.filled { border-color:#4f46e5; }
</style>
</head>
<body>
<div class="otp">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
  <input type="password" maxlength="1" autocomplete="off">
</div>
<script>
  const boxes = Array.from(document.querySelectorAll('.otp input'));
  function parentPwd() {
    try { return window.parent.document.querySelector('.st-key-login_pwd input'); } catch (e) { return null; }
  }
  function sync() {
    const v = boxes.map(b => b.value).join('');
    const p = parentPwd();
    boxes.forEach(b => b.classList.toggle('filled', !!b.value));
    if (!p) return;
    const setter = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, 'value').set;
    setter.call(p, v);
    p.dispatchEvent(new Event('input', { bubbles: true }));
  }
  function submitLogin() {
    try {
      const btn = Array.from(window.parent.document.querySelectorAll('[data-testid="stForm"] button'))
        .find(b => b.textContent.trim() === 'SIGN IN');
      if (btn) btn.click();
    } catch (e) {}
  }
  boxes.forEach((b, i) => {
    b.addEventListener('keydown', e => {
      if (e.key === 'Backspace' && !b.value && i > 0) {
        e.preventDefault();
        boxes[i - 1].value = '';
        boxes[i - 1].focus();
        sync();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        submitLogin();
      } else if (e.key.length === 1 && /\s/.test(e.key)) {
        e.preventDefault();
      }
    });
    b.addEventListener('input', () => {
      if (b.value.length > 1) b.value = b.value.slice(-1);
      if (b.value && i < boxes.length - 1) boxes[i + 1].focus();
      sync();
    });
    b.addEventListener('paste', e => {
      e.preventDefault();
      const txt = (e.clipboardData || window.clipboardData).getData('text').replace(/\s/g, '');
      Array.from(txt).slice(0, boxes.length - i).forEach((ch, k) => { boxes[i + k].value = ch; });
      const next = Math.min(i + txt.length, boxes.length - 1);
      boxes[next].focus();
      sync();
    });
  });
  setTimeout(() => boxes[0].focus(), 300);
</script>
</body>
</html>
"""


def check_password() -> bool:
    """Muestra el login y devuelve True solo si la clave APP_PASSWORD es correcta."""
    import hmac
    import time as _time

    expected = st.secrets.get("APP_PASSWORD", "")
    if not expected:
        st.error("Falta APP_PASSWORD en los Secrets de la app.")
        return False

    limite = INACTIVITY_MINUTES * 60
    if st.session_state.get("auth_ok"):
        if _time.time() - st.session_state.get("last_activity", 0) <= limite:
            st.session_state.last_activity = _time.time()
            _guardar_token_auth(expected)
            return True
        st.session_state.auth_ok = False
        st.session_state.login_expired = True
        _quitar_token_auth()
    else:
        # Sin sesión en memoria (F5 o clic en botón/enlace interno): usar el token firmado de la URL
        ts = _leer_token_auth(expected)
        if ts is not None and _time.time() - ts <= limite:
            st.session_state.auth_ok = True
            st.session_state.last_activity = _time.time()
            st.session_state.login_expired = False
            _guardar_token_auth(expected)
            return True

    _mini_b64 = None
    for _nm in ("Waldorf Logo Mini.png", "Waldorf_Logo_Mini.png", "waldorf logo mini.png", "WaldorfLogoMini.png"):
        _pth = os.path.join(os.path.dirname(os.path.abspath(__file__)), _nm)
        if os.path.isfile(_pth):
            with open(_pth, "rb") as _fh:
                _mini_b64 = base64.b64encode(_fh.read()).decode("utf-8")
            break
    if _mini_b64:
        _src = "data:image/png;base64," + _mini_b64
        st.markdown(
            """
<style>
.lside, .ldot { aspect-ratio:584/427; background:url("__SRC__") center/contain no-repeat; }
.lside { position:fixed; top:50%; transform:translateY(-50%); width:clamp(160px,18vw,260px);
  z-index:0; pointer-events:none; filter:drop-shadow(0 0 14px rgba(212,175,55,.35)); opacity:.95; }
.lside-l { left:3vw; }
.lside-r { right:3vw; }
@media (min-width:769px) and (max-width:1100px) {
  .lside { width:clamp(110px,14vw,150px); }
  .lside-l { left:1.5vw; }
  .lside-r { right:1.5vw; }
}
.login-orbit { position:fixed; inset:0; pointer-events:none; z-index:0; overflow:hidden; }
.login-orbit .orb { position:absolute; left:50%; top:50%; width:0; height:0; }
.login-orbit .ldot { position:absolute; left:0; top:0; height:auto;
  filter:drop-shadow(0 0 10px rgba(212,175,55,.4)); transform:translate(-50%,-50%) translateX(var(--r)); }
.login-orbit .o1 { --r:min(34vw,38vh); animation:orbitSpin 70s linear 0s infinite; }
.login-orbit .o1 .ldot { width:clamp(70px,8vw,100px); opacity:0.55; }
.login-orbit .o2 { --r:min(44vw,48vh); animation:orbitSpin 95s linear 0s infinite reverse; }
.login-orbit .o2 .ldot { width:clamp(50px,5.5vw,70px); opacity:0.4; }
.login-orbit .o3 { --r:min(30vw,34vh); animation:orbitSpin 80s linear -20s infinite; }
.login-orbit .o3 .ldot { width:clamp(40px,4.5vw,60px); opacity:0.35; }
.login-orbit .o4 { --r:min(40vw,44vh); animation:orbitSpin 110s linear -40s infinite reverse; }
.login-orbit .o4 .ldot { width:clamp(60px,6.5vw,85px); opacity:0.5; }
.login-orbit .o5 { --r:min(37vw,41vh); animation:orbitSpin 65s linear -10s infinite; }
.login-orbit .o5 .ldot { width:clamp(35px,4vw,52px); opacity:0.3; }
.login-orbit .o6 { --r:min(47vw,51vh); animation:orbitSpin 120s linear -60s infinite; }
.login-orbit .o6 .ldot { width:clamp(55px,6vw,78px); opacity:0.45; }
.login-orbit .o7 { --r:min(32vw,36vh); animation:orbitSpin 88s linear -35s infinite reverse; }
.login-orbit .o7 .ldot { width:clamp(45px,5vw,66px); opacity:0.38; }
.login-orbit .o8 { --r:min(42vw,46vh); animation:orbitSpin 75s linear -50s infinite; }
.login-orbit .o8 .ldot { width:clamp(30px,3.5vw,46px); opacity:0.28; }
@keyframes orbitSpin { from { transform:rotate(0deg); } to { transform:rotate(360deg); } }
@media (max-width:768px) { .lside, .login-orbit { display:none !important; } }
</style>
<div class="lside lside-l"></div>
<div class="lside lside-r"></div>
<div class="login-orbit">
  <div class="orb o1"><div class="ldot"></div></div>
  <div class="orb o2"><div class="ldot"></div></div>
  <div class="orb o3"><div class="ldot"></div></div>
  <div class="orb o4"><div class="ldot"></div></div>
  <div class="orb o5"><div class="ldot"></div></div>
  <div class="orb o6"><div class="ldot"></div></div>
  <div class="orb o7"><div class="ldot"></div></div>
  <div class="orb o8"><div class="ldot"></div></div>
</div>
""".replace("__SRC__", _src),
            unsafe_allow_html=True,
        )

    with st.container(key="login_card"):
        st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cinzel:wght@400;600;700&display=swap');
        [data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stToolbar"] { display:none !important; }
        .stApp {
            background:
              radial-gradient(ellipse at 50% 35%, rgba(212,175,55,.10) 0%, rgba(0,0,0,0) 55%),
              #0b0a08 !important;
        }
        .st-key-login_card {
            max-width:520px !important; margin:7vh auto 0 auto !important; padding:0 0 34px 0 !important;
            border:1px solid rgba(212,175,55,.55) !important; border-radius:10px !important;
            background:
              linear-gradient(rgba(8,7,5,.55), rgba(8,7,5,.72)),
              url(""" + GLASS_BG_URL + """) center / cover no-repeat,
              #161512 !important;
            box-shadow: 0 0 28px rgba(212,175,55,.22), inset 0 0 40px rgba(0,0,0,.55) !important;
            overflow:hidden; position:relative;
        }
        @property --scan-ang { syntax:'<angle>'; inherits:false; initial-value:0deg; }
        @keyframes scan-spin { to { --scan-ang:360deg; } }
        @keyframes scan-spin-rev { to { --scan-ang:-360deg; } }
        .st-key-login_card::before, .st-key-login_card::after {
            content:""; position:absolute; inset:0; border-radius:10px; padding:2px; pointer-events:none; z-index:2;
            -webkit-mask:linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
            -webkit-mask-composite:xor; mask-composite:exclude;
            animation:scan-spin 4s linear infinite;
        }
        .st-key-login_card::before {
            background:conic-gradient(from var(--scan-ang), transparent 0deg, transparent 290deg, rgba(0,229,255,.35) 320deg, #00e5ff 344deg, #e6fdff 360deg);
            filter:drop-shadow(0 0 4px rgba(0,229,255,.9));
        }
        .st-key-login_card::after {
            background:conic-gradient(from calc(var(--scan-ang) + 180deg), transparent 0deg, transparent 290deg, rgba(26,255,200,.35) 320deg, #1affc8 344deg, #d8fff8 360deg);
            filter:drop-shadow(0 0 4px rgba(26,255,200,.9));
            animation:scan-spin-rev 4s linear infinite;
        }
        .login-head {
            font-family:'Cinzel',Georgia,serif; color:#ece3c8; font-size:46px; font-weight:700; letter-spacing:3px;
            text-align:center; padding:22px 0 16px 0; margin:0 0 26px 0;
            background:linear-gradient(180deg, rgba(35,33,28,.72) 0%, rgba(27,26,22,.72) 100%);
            border-bottom:1px solid rgba(243,227,161,.55); box-shadow:0 2px 12px rgba(212,175,55,.35);
        }
        .login-fire, .login-head .login-fire { display:inline-block; color:transparent; -webkit-text-fill-color:transparent; text-shadow:none;
            background:url("data:image/gif;base64,""" + (_fire_gif_b64() or "") + """") bottom center / 100% 300%; -webkit-background-clip:text; background-clip:text; }
        .login-head .login-fire { padding-bottom:4px; }
        .login-brand { display:flex; align-items:center; gap:22px; padding:0 34px; margin-bottom:26px; }
        .login-logo .login-fire-fw { font-size:40px; font-weight:700; line-height:1; padding-bottom:4px; }
        .login-logo {
            flex:0 0 auto; width:86px; height:86px; border-radius:50%; box-sizing:border-box;
            border:2px solid #b8962e; background:radial-gradient(circle at 50% 40%, #2a2822 0%, #0d0c0a 80%);
            box-shadow:0 0 12px rgba(212,175,55,.3), inset 0 0 10px rgba(0,0,0,.8);
            display:flex; align-items:center; justify-content:center;
            color:#d9c27a; font-family:'Cinzel',Georgia,serif; font-size:28px; font-weight:600; letter-spacing:1px;
        }
        .login-name { font-family:'Cinzel',Georgia,serif; color:#00e5ff; font-size:34px; text-shadow:0 0 8px rgba(0,229,255,.55); letter-spacing:2px; line-height:1.1; margin:0; }
        .login-sub { font-family:'Cinzel',Georgia,serif; color:#ffd84a; text-shadow:0 0 6px rgba(255,216,74,.45); font-size:11.5px; letter-spacing:.6px; margin:6px 0 0 0; white-space:nowrap; }
        @media (max-width:480px) { .login-sub { white-space:normal !important; font-size:10px !important; letter-spacing:.2px !important; line-height:1.35; } }
        .st-key-login_card [data-testid="stForm"] { border:none !important; padding:0 34px !important; }
        .st-key-login_card [data-testid="stTextInput"] label p { color:#e8dcc0 !important; font-size:15px !important; font-family:'Cinzel',Georgia,serif; letter-spacing:.5px; }
        .st-key-login_card [data-testid="stTextInput"] [data-baseweb="input"],
        .st-key-login_card [data-testid="stTextInput"] [data-baseweb="base-input"] {
            background:#15140f !important; border:1px solid #b89a5a !important; border-radius:4px !important;
            box-shadow:inset 0 0 8px rgba(0,0,0,.6);
        }
        .st-key-login_card [data-testid="stTextInput"] > div > div > div { background:#15140f !important; border-color:#b89a5a !important; }
        .st-key-login_card [data-testid="stTextInput"] > div > div { background:#15140f !important; border:1px solid #b89a5a !important; border-radius:4px !important; }
        .st-key-login_card [data-testid="stTextInput"] input { background:transparent !important; color:#00e5ff !important; -webkit-text-fill-color:#00e5ff !important; font-size:24px !important; letter-spacing:3px; }
        .st-key-login_card [data-testid="stTextInput"] div[data-baseweb="input"] button { color:#d4af37 !important; background:transparent !important; }
        .st-key-login_card [data-testid="stTextInput"] div[data-baseweb="input"] button svg { fill:#d4af37 !important; color:#d4af37 !important; }
        [data-testid="stFormSubmitButton"] button {
            background:linear-gradient(90deg, #c9a84c 0%, #f3e3a1 50%, #c9a84c 100%) !important;
            color:#111 !important; border:none !important; border-radius:4px !important; height:46px;
            font-family:'Cinzel',Georgia,serif !important; font-weight:700 !important; font-size:16px !important; letter-spacing:2px;
            width:100%; margin-top:16px; box-shadow:0 0 16px rgba(243,227,161,.45);
        }
        [data-testid="stFormSubmitButton"] button:hover, [data-testid="stFormSubmitButton"] button:focus {
            background:linear-gradient(90deg, #d9b95c 0%, #fff0b8 50%, #d9b95c 100%) !important; color:#111 !important;
        }
        [data-testid="stFormSubmitButton"] button p { color:#111 !important; }
        .login-err { font-family:'Cinzel',Georgia,serif; color:#ff7b7b; font-size:13px; text-align:center; margin-top:12px; letter-spacing:.5px; }
        </style>
        <div class="login-head"><span class="login-fire">WELCOME BACK</span></div>
        <div class="login-brand">
          <div class="login-logo"><span class="login-fire login-fire-fw">FW</span></div>
          <div>
            <p class="login-name">FRED WAYNE</p>
            <p class="login-sub">CONCIERGE MASTER SOFTWARE</p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
        )
        _uri_icono = _login_icon_uri()
        if _uri_icono:
            st.markdown(
                '<style>.st-key-login_info_btn { position:absolute !important; top:152px !important; right:18px !important; width:auto !important; z-index:5; }'
                '.st-key-login_info_btn button { width:52px !important; height:52px !important; min-height:0 !important; padding:0 !important; '
                'border:none !important; border-radius:8px !important; box-shadow:none !important; font-size:0 !important; color:transparent !important; '
                'background:url("' + _uri_icono + '") center/contain no-repeat !important; }'
                '.st-key-login_info_btn button:hover, .st-key-login_info_btn button:focus { background-color:transparent !important; box-shadow:none !important; '
                'filter:drop-shadow(0 0 8px rgba(212,175,55,.95)) !important; }'
                '.st-key-login_info_btn button p { display:none !important; }</style>',
                unsafe_allow_html=True,
            )
        st.button("Login info", key="login_info_btn", on_click=_login_info_toggle)
        with st.form("login_form_inner", clear_on_submit=False, border=False):
            st.markdown("<style>.st-key-login_pwd { display:none !important; }</style>", unsafe_allow_html=True)
            import streamlit.components.v1 as _otp_components
            _otp_components.html(OTP_LOGIN_HTML, height=76)
            pwd = st.text_input("Password", type="password", key="login_pwd")
            submitted = st.form_submit_button("SIGN IN", use_container_width=True)

    if submitted:
        if hmac.compare_digest(str(pwd), str(expected)):
            _login_registrar("success")
            st.session_state.pop("login_info_open", None)
            st.session_state.auth_ok = True
            st.session_state.last_activity = _time.time()
            st.session_state.login_expired = False
            st.session_state.pop("login_pwd", None)
            st.rerun()
        else:
            _login_registrar("failed")
            st.markdown('<div class="login-err">Clave incorrecta</div>', unsafe_allow_html=True)
    elif st.session_state.get("login_expired"):
        st.markdown('<div class="login-err">Sesión cerrada por inactividad</div>', unsafe_allow_html=True)
    if st.session_state.get("login_info_open"):
        with st.container(key="login_info_panel"):
            _login_info_panel()
    import streamlit.components.v1 as components
    with st.container(key="login_clock"):
        components.html(
            """
<!doctype html>
<html>
<head>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
  body { margin:0; background:transparent; font-family:Segoe UI,sans-serif; text-align:center; }
  #digital-box { display:inline-block; padding:4px 14px 3px 14px; border-radius:10px; border:2px solid #00e5ff; background:linear-gradient(180deg,#041a24,#02101a); box-shadow:0 0 10px rgba(0,229,255,.55), inset 0 0 12px rgba(0,229,255,.25); }
  #local-clock { font-family:'Orbitron','Digital-7','Courier New',monospace; color:#7ff6ff; font-size:26px; font-weight:700; line-height:1.1; letter-spacing:2px; text-shadow:0 0 6px #00e5ff, 0 0 16px rgba(0,229,255,.8); white-space:nowrap; }
  #local-ampm { font-size:12px; margin-left:4px; color:#7ff6ff; text-shadow:0 0 6px #00e5ff; }
  #local-date { color:#00e5ff; font-size:14px; font-weight:700; margin-top:5px; text-transform:capitalize; }
</style>
</head>
<body>
  <div id="digital-box"><span id="local-clock">--:--:--</span><span id="local-ampm"></span></div>
  <div id="local-date">Loading date…</div>
<script>
  const clock = document.getElementById('local-clock');
  const date = document.getElementById('local-date');
  const ampmEl = document.getElementById('local-ampm');
  const timeFormatter = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true });
  const dateFormatter = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
  function updateLocalClock() {
    const now = new Date();
    const partes = timeFormatter.formatToParts(now);
    clock.textContent = partes.filter(p => p.type !== 'dayPeriod').map(p => p.value).join('').trim();
    ampmEl.textContent = (partes.find(p => p.type === 'dayPeriod') || {}).value || '';
    date.textContent = dateFormatter.format(now);
  }
  updateLocalClock();
  setInterval(updateLocalClock, 1000);
</script>
</body>
</html>
            """,
            height=100,
            scrolling=False,
        )
    return False


INACTIVITY_MINUTES = 20


def _sesion_restante() -> int:
    import time as _time
    ts = st.session_state.get("last_activity", _time.time())
    return max(0, int(INACTIVITY_MINUTES * 60 - (_time.time() - ts)))


@st.fragment(run_every=60)
def _vigilar_inactividad():
    # Solo revisa; no renueva last_activity, así un tab abierto sin uso sí expira.
    import time as _time
    if st.session_state.get("auth_ok"):
        if _time.time() - st.session_state.get("last_activity", 0) > INACTIVITY_MINUTES * 60:
            st.session_state.auth_ok = False
            st.session_state.login_expired = True
            st.rerun()


if not check_password():
    st.stop()
_vigilar_inactividad()


# -----------------------------------------------------------------------------
# Splash Screen
# -----------------------------------------------------------------------------
if "splash_shown" not in st.session_state:
    st.session_state.splash_shown = False

# No mostrar splash si el usuario ya interactuo o viene de regresar a tabla
has_action_params = any(k in st.query_params for k in ["action", "sel_id", "checkout_filtro", "fecha_date"])
if st.query_params.get("skip_splash"):
    st.session_state.splash_shown = True

@st.cache_data(show_spinner=False)
def _splash_backdrop_b64(path: str) -> str:
    # Version liviana (JPEG reducido) solo para el fondo desenfocado en celulares
    import io
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((1000, 1000))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


if not st.session_state.splash_shown and not has_action_params:
    splash_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "splash.png")
    import time
    st.session_state.setdefault("splash_started_at", time.monotonic())

    # CSS de la pantalla de bienvenida: todo animado con CSS puro (sin JS ni imagenes externas)
    st.markdown(
        """
        <style>
        header, [data-testid="stHeader"], #MainMenu, footer, [data-testid="stToolbar"],
        [data-testid="stStatusWidget"] { display: none !important; }
        .stApp, [data-testid="stAppViewContainer"] { background: #000 !important; }
        .main .block-container { padding: 0 !important; max-width: 100% !important; }

        .splash-root {
            position: fixed; inset: 0; width: 100vw; height: 100vh; height: 100dvh;
            z-index: 9999; overflow: hidden; isolation: isolate;
            background: radial-gradient(ellipse at 50% 48%, #0d292b 0%, #061216 52%, #020407 100%);
        }
        .splash-root::before {
            content: ""; position: absolute; inset: -12%; z-index: 0; pointer-events: none;
            background:
                radial-gradient(ellipse at 50% 44%, rgba(212,175,55,.19) 0%, rgba(212,175,55,0) 38%),
                radial-gradient(ellipse at 18% 72%, rgba(0,229,255,.13) 0%, rgba(0,229,255,0) 43%),
                radial-gradient(ellipse at 84% 28%, rgba(20,149,145,.19) 0%, rgba(20,149,145,0) 44%);
            filter: blur(28px);
            animation: splashAtmosphere 7s ease-in-out infinite alternate;
        }
        .splash-backdrop { display: none; }
        .splash-root img.splash-photo {
            position: absolute; inset: 0; z-index: 1;
            display: block; width: 100%; height: 100%; object-fit: contain; object-position: center;
            transform-origin: 50% 50%;
            filter: drop-shadow(0 12px 34px rgba(0,0,0,.42));
            animation: splashKen 7s cubic-bezier(.2,.68,.28,1) both, splashIn 1.2s ease-out both;
        }
        .splash-veil {
            position: absolute; inset: 0; z-index: 2; pointer-events: none;
            background:
                radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 43%, rgba(0,0,0,.43) 100%),
                linear-gradient(180deg, rgba(0,0,0,.28) 0%, rgba(0,0,0,0) 25%,
                                rgba(0,0,0,0) 70%, rgba(0,0,0,.42) 100%);
            animation: splashIn 1.6s ease-out both;
        }
        .splash-sheen {
            position: absolute; top: -30%; left: -45%; width: 40%; height: 160%; z-index: 3;
            background: linear-gradient(90deg, rgba(212,175,55,0) 0%, rgba(255,240,190,.08) 38%,
                        rgba(255,248,214,.31) 50%, rgba(255,240,190,.08) 62%, rgba(212,175,55,0) 100%);
            pointer-events: none; filter: blur(2px); mix-blend-mode: screen;
            animation: splashSheen 4.2s cubic-bezier(.2,.7,.3,1) .8s 1 both;
        }
        .splash-frame {
            position: absolute; inset: clamp(13px, 2.2vw, 30px); z-index: 4;
            border: 1px solid rgba(247,233,174,.28); border-radius: 10px;
            box-shadow: inset 0 0 36px rgba(247,233,174,.045), 0 0 24px rgba(0,0,0,.24);
            pointer-events: none; opacity: 0;
            animation: splashFrameIn 1.4s ease-out .7s both;
        }
        .splash-loader {
            position: absolute; left: 0; right: 0; bottom: 0; height: 7px; z-index: 7;
            background: rgba(255,255,255,.2);
            box-shadow: 0 0 18px rgba(0,0,0,.9), 0 0 12px rgba(212,175,55,.32);
            animation: splashIn 1.4s ease-out 0.6s both;
        }
        .splash-loader-fill {
            position: relative; height: 100%; width: 0%;
            background: linear-gradient(90deg, #8a6f22 0%, #D4AF37 48%, #F7E9AE 78%, #D4AF37 100%);
            box-shadow: 0 0 10px rgba(212,175,55,0.85), 0 0 26px rgba(212,175,55,0.45);
            will-change: width;
            animation: splashFill 5.6s cubic-bezier(0.22, 0.61, 0.36, 1.0) forwards;
        }
        .splash-loader-fill::after {
            content: ""; position: absolute; right: 0; top: 50%;
            width: 8px; height: 8px; border-radius: 50%;
            transform: translate(50%, -50%);
            background: #FFF8DC;
            box-shadow: 0 0 10px 3px rgba(255,248,220,0.90), 0 0 24px 8px rgba(212,175,55,0.55);
        }
        .splash-loader-glowwrap { position: absolute; inset: 0; overflow: hidden; }
        .splash-loader-glow {
            position: absolute; top: 0; bottom: 0; left: 0; width: 30%;
            background: linear-gradient(90deg, rgba(255,248,214,0) 0%, rgba(255,248,214,0.55) 50%,
                        rgba(255,248,214,0) 100%);
            animation: splashGlow 1.4s ease-in-out 5.4s 1 both;
        }
        .splash-out {
            position: absolute; inset: 0; z-index: 6; background: #000;
            opacity: 0; pointer-events: none; animation: splashOut 7s ease-in forwards;
        }

        @keyframes splashIn     { from { opacity: 0; } to { opacity: 1; } }
        @keyframes splashAtmosphere {
            from { transform: translate3d(-1%, .7%, 0) scale(.98); opacity: .76; }
            to   { transform: translate3d(1%, -.7%, 0) scale(1.05); opacity: 1; }
        }
        @keyframes splashKen    { from { transform: scale(1); } to { transform: scale(1.035); } }
        @keyframes splashSheen  { 0%   { transform: translateX(0) skewX(-16deg); opacity: 0; }
                                  10%  { opacity: 0.9; }
                                  100% { transform: translateX(420%) skewX(-16deg); opacity: 0; } }
        @keyframes splashFrameIn { from { opacity: 0; transform: scale(.992); }
                                   to   { opacity: 1; transform: scale(1); } }
        @keyframes splashFill   { from { width: 0%; } to { width: 100%; } }
        @keyframes splashGlow   { 0%   { transform: translateX(-120%); opacity: 0; }
                                  30%  { opacity: 1; }
                                  100% { transform: translateX(430%); opacity: 0; } }
        @keyframes splashOut    { 0%, 80% { opacity: 0; } 100% { opacity: 1; } }
        /* Pantallas verticales (celular): la foto completa se ve sobre un fondo desenfocado a pantalla completa */
        @media (max-aspect-ratio: 1/1) {
            .splash-root img.splash-backdrop {
                display: block; position: absolute; inset: -6%; z-index: 0; pointer-events: none;
                width: 112%; height: 112%; object-fit: cover; object-position: center;
                filter: blur(26px) brightness(.55) saturate(1.1);
                animation: splashIn 1.2s ease-out both;
            }
            .splash-frame { inset: 9px; border-radius: 7px; }
            .splash-loader { height: 5px; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if os.path.exists(splash_path):
        st.markdown(
            '<div class="splash-root">'
            '<img class="splash-backdrop" alt="" src="data:image/jpeg;base64,'
            + _splash_backdrop_b64(splash_path)
            + '">'
            '<img class="splash-photo" src="data:image/png;base64,'
            + base64.b64encode(open(splash_path, "rb").read()).decode("utf-8")
            + '" alt="Concierge Master">'
            '<div class="splash-veil"></div>'
            '<div class="splash-sheen"></div>'
            '<div class="splash-frame"></div>'
            '<div class="splash-loader">'
            '<div class="splash-loader-fill">'
            '<div class="splash-loader-glowwrap"><div class="splash-loader-glow"></div></div>'
            '</div>'
            '</div>'
            '<div class="splash-out"></div>'
            '</div>',
            unsafe_allow_html=True,
        )
    else:
        st.warning("No se encontro `splash.png`. Subelo a tu repositorio junto a este archivo.")

    @st.fragment(run_every=0.1)
    def _finish_splash_after_animation() -> None:
        if time.monotonic() - st.session_state["splash_started_at"] >= 7:
            st.session_state.splash_shown = True
            st.session_state.splash_fade_in = True
            st.rerun(scope="app")

    _finish_splash_after_animation()
    st.stop()

# Transicion suave: el tablero entra desde negro (solo en la primera carga)
if st.session_state.pop("splash_fade_in", False):
    st.markdown(
        """
        <style>
        @keyframes appFadeIn { from { opacity: 1; } to { opacity: 0; } }
        .app-fade {
            position: fixed; inset: 0; background: #000; z-index: 9998;
            pointer-events: none; animation: appFadeIn 0.9s ease-out forwards;
        }
        </style>
        <div class="app-fade"></div>
        """,
        unsafe_allow_html=True,
    )

def ahora_cr() -> datetime:
    """Hora local de Costa Rica (UTC-6, sin horario de verano), naive."""
    return datetime.now(timezone(timedelta(hours=-6))).replace(tzinfo=None)


TABLE_NAME = "huespedes"
RECOGNITION_COLUMN = "recognition"
COUNTER_TABLE = "concierge_counter"
COUNTER_ROW_ID = "shared"
DB_COLUMNS = [
    "id", "eta", "name", "qty", "room", "email", "check_in", "check_out",
    "res_number", "phone", "info", "ird", "hsk", "rate", "trans",
]
DISPLAY_COLUMNS = [
    "eta", "name", "qty", "room", "check_in", "check_out", "nights",
    "res_number", "phone", "email", "info", "ird", "hsk", "rate", "trans",
]
IMPORT_COLUMNS = [column for column in DB_COLUMNS if column != "id"]

CATEGORY_COLORS = {
    "BLUE": "#4D8DFF",
    "GOLD": "#D4AF37",
    "SILVER": "#B9C3CD",
    "DIAMOND": "#A6E7FF",
    "VIP": "#00E5FF",
    "BIRTHDAY": "#FF5252",
    "HONEYMOON": "#FF9800",
    "BABYMOON": "#A78BFA",
    "ANNIVERSARY": "#4ADE80",
    "RELAXURY": "#F472B6",
    "TEAM MEMBER": "#FACC15",
    "LEISURE": "#22D3EE",
    "EXPEDIA": "#D946EF",
}
BOX_FOLDER_URL = "https://app.box.com/folder/416990015860"

# Enlaces operativos proporcionados por el usuario; navegan en la pestaña actual.
QUICK_LINKS = [
    (
        "ACT. CALEND",
        "https://hilton-my.sharepoint.com/shared?listurl=https%3A%2F%2Fhilton%2Dmy%2Esharepoint%2Ecom%2Fpersonal%2Fdaniela%5Frojas%5Fwaldorfastoria%5Fcom%2FDocuments&CT=1761512662870&OR=OWA%2DNT%2DMail&e=5%3A15d1fd28f8234839a764af20385bbe03&sharingv2=true&fromShare=true&at=9&clickParams=eyJYLUFwcE5hbWUiOiJNaWNyb3NvZnQgT3V0bG9vayBXZWIgQXBwIiwiWC1BcHBWZXJzaW9uIjoiMjAyNTEwMTcwMDIuMTYiLCJPUyI6IldpbmRvd3MgMTEifQ%3D%3D&cidOR=Client&id=%2Fpersonal%2Fdaniela%5Frojas%5Fwaldorfastoria%5Fcom%2FDocuments%2FCALENDARIO%20ACTIVIDADES%20A%20Y%20B&FolderCTID=0x012000D256DD7AE71A594B8E3E3E9677541131",
        "#D97706",
    ),
    (
        "ALICE",
        "https://auth.aliceapp.com/login-staff?__hstc=85647430.18528c557a8d4857356bbdc77be22153.1745273864718.1745273864718.1745273864718.1&__hssc=85647430.2.1745273864718&__hsfp=92250610",
        "#6C5CE7",
    ),
    (
        "ARRIVALS",
        "https://hilton-my.sharepoint.com/shared?listurl=https%3A%2F%2Fhilton%2Dmy%2Esharepoint%2Ecom%2Fpersonal%2Fefrem%5Fcatellani%5Fwaldorfastoria%5Fcom%2FDocuments&e=5%3A5760d5a1b59d4b69adb09d888a758bb4&sharingv2=true&fromShare=true&at=9&CT=1782844742090&OR=OWA%2DNT%2DMail&SI=NonSentItems&clickParams=eyJYLUFwcE5hbWUiOiJNaWNyb3NvZnQgT3V0bG9vayBXZWIgQXBwIiwiWC1BcHBWZXJzaW9uIjoiMjAyNjA2MTkwMTAuMTIiLCJPUyI6IldpbmRvd3MgMTEifQ%3D%3D&cidOR=Client&id=%2Fpersonal%2Fefrem%5Fcatellani%5Fwaldorfastoria%5Fcom%2FDocuments%2FARRIVAL%20DAYS%2F2026&FolderCTID=0x0120000A5710A5FF38F342BA540726A6B97804",
        "#0284C7",
    ),
    ("LA CERNIA", "https://lacerniaadventures.com/", "#059669"),
    ("NO LIMIT", "https://www.experiencecollectioncr.com/", "#EA580C"),
    ("OPEN TABLE", "https://guestcenter.opentable.com/login", "#DC2626"),
    (
        "OUTLOOK-FW",
        "https://outlook.office365.com/mail/inbox/id/AAQkAGMyMWEwZDZkLTk2NDQtNDZiMC1hMmE1LWIxYjFmZGJjYjBmOAAQAIbRdEConWFGtPTirYcPWFY%3D",
        "#2563EB",
    ),
    (
        "OUTLOOK-PC",
        "https://outlook.cloud.microsoft/mail/personalconcierge.costarica@waldorfastoria.com/",
        "#0078D4",
    ),
    (
        "OUTLOOK-RES",
        "https://outlook.cloud.microsoft/mail/LIRGU.ConciergeResidencias@waldorfastoria.com/",
        "#7C3AED",
    ),
    ("RELAXURY", "https://relaxury.agilesd.com/", "#DB2777"),
]


# -----------------------------------------------------------------------------
# Estilos
# -----------------------------------------------------------------------------

st.markdown(
    """
<style>
    :root { color-scheme: dark; }
    .stApp { background: #000000; color: #edf8ff; }
    /* AG Grid selected row handled via rowClassRules */
    header[data-testid="stHeader"] { display: none; }
    .block-container { max-width: 100%; padding: 0 1.1rem 1.4rem; }
    [data-testid="stMainBlockContainer"] { padding-top: 0 !important; }
    div[data-testid="stElementContainer"]:has(.wa-brand) { margin-top: -26px !important; }
    [data-testid="stVerticalBlock"] { gap: .45rem; }
    [data-testid="stTextInput"] input, [data-testid="stDateInput"] input {
        color: #effaff !important; background: #0d0d0d !important;
        border: 1px solid #222222 !important; border-radius: 8px !important;
    }
    [data-testid="stTextInput"] input:focus, [data-testid="stDateInput"] input:focus {
        border-color: #00e5ff !important; box-shadow: 0 0 0 1px #00e5ff !important;
    }
    div[data-testid="stMetric"] {
        border: 1px solid #1a1a1a; background: #0a0a0a; border-radius: 10px; padding: 10px;
    }
    div[data-testid="stMetric"] label { color: #8ca4ba !important; }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] { color: #00e5ff !important; }
    .quick-links { display: grid; grid-template-columns: repeat(9, minmax(88px, 1fr)); gap: 7px; }
    .quick-link, .action-link {
        display: flex; align-items: center; justify-content: center; min-height: 32px;
        padding: 6px 9px; border-radius: 7px; color: white !important; text-decoration: none !important;
        font: 800 11px/1.1 "Segoe UI", sans-serif; letter-spacing: .25px; text-align: center;
        box-shadow: inset 0 0 0 1px rgba(255,255,255,.15), 0 3px 9px rgba(0,0,0,.25);
        transition: transform .12s ease, filter .12s ease;
    }
    .quick-link:hover, .action-link:hover { filter: brightness(1.15); transform: translateY(-1px); }
    .action-links { display: grid; grid-template-columns: repeat(6, minmax(100px, 1fr)); gap: 8px; margin: 10px 0 3px; }
    .action-link { min-height: 36px; font-size: 11px; }
    .chip-day { position: relative; min-height: 32px; font-size: 12px !important; padding: 4px 24px !important; white-space: nowrap !important; gap: 0 !important; border-radius: 9px !important; background: linear-gradient(90deg, #0b3b46 0%, #0d2b3e 100%) !important; border: 1px solid #22d3ee !important; box-shadow: 0 0 8px rgba(34,211,238,.25), inset 0 0 10px rgba(0,0,0,.35) !important; }
    .chip-day.alt { background: linear-gradient(90deg, #0f2a4a 0%, #0a1c33 100%) !important; border-color: #3b82f6 !important; box-shadow: 0 0 8px rgba(59,130,246,.25), inset 0 0 10px rgba(0,0,0,.35) !important; }
    .chip-day .chip-ico { position: absolute; left: 10px; top: 50%; transform: translateY(-50%); }
    .chip-day .chip-arrow { position: absolute; right: 10px; top: 50%; transform: translateY(-50%); }
    .btn-ver-todas { background: linear-gradient(90deg, #1a1408 0%, #2a2110 50%, #1a1408 100%) !important; border: 1px solid #d4a94f !important; box-shadow: 0 0 10px rgba(212,169,79,.35), inset 0 0 12px rgba(212,169,79,.15) !important; color: #f5d78a !important; letter-spacing: 1.5px; font-size: 13px !important; min-height: 38px !important; }
    .bulk-head { display: flex; align-items: center; gap: 8px; margin: 6px 0 4px; color: #e8c170; font: 800 14px "Segoe UI", sans-serif; letter-spacing: .5px; }
    .bulk-head::after { content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, #d4a94f, rgba(212,169,79,0)); }
    .st-key-bulk_all button, .st-key-bulk_none button { background: linear-gradient(90deg, #0d1f3a, #14284a) !important; border: 1px solid #3b82f6 !important; color: #fff !important; font-weight: 800 !important; border-radius: 9px !important; min-height: 40px !important; padding: 6px 4px 6px 26px !important; font-size: 9.5px !important; letter-spacing: -.2px; white-space: nowrap !important; position: relative; }
    .st-key-bulk_all button::before, .st-key-bulk_none button::before { content: "✔"; position: absolute; left: 6px; top: 50%; transform: translateY(-50%); width: 18px; height: 18px; border-radius: 50%; background: #fff; color: #0d1f3a; font-size: 10px; line-height: 18px; text-align: center; }
    .st-key-bulk_none button::before { content: "✖"; }
    .page-title { display:flex; justify-content:space-between; gap:18px; align-items:center; margin-bottom:10px; }
    .brand { display:flex; align-items:center; gap:11px; }
    .brand-mark { color:#d4af37; font: 32px Georgia, serif; letter-spacing:5px; padding-right:11px; border-right:1px solid #766129; }
    .brand-name { color:#d4af37; font-size:11px; font-weight:800; letter-spacing:1.7px; }
    .brand-place { color:#6f879a; font-size:9px; letter-spacing:1px; margin-top:2px; }
    .brand-product { color:#00e5ff; font-size:14px; font-weight:800; margin-top:3px; }
    .clock { color:#00e5ff; font-size:16px; font-weight:800; text-align:right; text-shadow:0 0 12px rgba(0,229,255,.45); }
    .clock-date { color:#00e5ff; font-size:14px; font-weight:700; margin-top:4px; }
    .panel { background:#0a0a0a; border:1px solid #1a1a1a; border-radius:10px; padding:12px; }
    .panel-title { color:#00e5ff; font-size:11px; font-weight:800; letter-spacing:.7px; text-transform:uppercase; margin-bottom:8px; }
    .total-strip { border:1px solid #00e5ff; color:#dffcff; background:linear-gradient(90deg,#000000,#0a0a0a); border-radius:8px; padding:7px 12px; text-align:center; font-size:12px; }
    .total-strip strong { color:#00e5ff; font-size:17px; margin-left:6px; }
    .summary-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px; margin:8px 0; }
    .summary-card { min-height:57px; background:#080808; border:1px solid #1a1a1a; border-radius:8px; padding:8px 10px; }
    .summary-label { display:flex; align-items:center; justify-content:space-between; color:#71879a; font-size:9px; font-weight:800; letter-spacing:.7px; text-transform:uppercase; }
    .summary-value { margin-top:5px; color:#00e5ff; font-size:20px; line-height:1; font-weight:900; }
    .summary-card.gold .summary-value { color:#d4af37; }
    .summary-card.pink .summary-value { color:#f472b6; }
    .summary-card.purple .summary-value { color:#a78bfa; }
    .summary-grid-3 { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; margin:8px 0; }
    .total-badge { display:flex; align-items:center; gap:8px; background:#080808; border:1px solid #1a1a1a; border-radius:8px; padding:8px 14px; margin:4px 0 6px; }
    .total-badge .summary-label { font-size:10px; }
    .total-badge .summary-value { margin-top:0; font-size:18px; }
    .category-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:6px; }
    .category-card { min-height:60px; border-radius:12px; padding:11px 12px; box-shadow:0 0 14px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.04); }
    .category-card-head { display:flex; justify-content:space-between; gap:5px; color:var(--category-color); font-size:10px; font-weight:900; text-transform:uppercase; letter-spacing:.4px; }
    .category-card-track { height:4px; margin-top:7px; border-radius:3px; background:rgba(0,0,0,.25); overflow:hidden; }
    .category-card-fill { height:100%; border-radius:3px; background:var(--category-color); }
    .st-key-category_chart_panel { background:transparent !important; border:0 !important; padding:0 !important; }
    .st-key-category_chart_panel [data-testid="stVerticalBlock"] { gap:.22rem !important; }
    .category-chart-title { display:flex; align-items:center; gap:12px; color:#d4af37; font-family:Georgia,'Times New Roman',serif; font-size:20px; font-weight:400; letter-spacing:.3px; margin:0 0 8px 2px; }
    .category-chart-title::after { content:""; flex:1; height:1px; background:linear-gradient(90deg,#d4af37,rgba(212,175,55,0)); }
    .cc-row { display:flex; align-items:center; gap:11px; }
    .cc-icon { flex:0 0 38px; width:38px; height:38px; border-radius:10px; display:flex; align-items:center; justify-content:center; font-size:18px; line-height:1; }
    .cc-main { flex:1; min-width:0; padding-right:34px; }
    .cc-label { color:#f1f1f1; font-size:11px; font-weight:800; letter-spacing:.8px; text-transform:uppercase; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .cc-track { height:4px; margin-top:8px; border-radius:3px; background:rgba(255,255,255,.08); overflow:hidden; }
    .cc-fill { height:100%; border-radius:3px; }
    .cc-count { flex:0 0 auto; display:flex; align-items:center; gap:6px; color:#f5f5f5; font-size:24px; font-weight:500; font-family:Georgia,'Times New Roman',serif; line-height:1; padding-right:30px; }
    .cc-person { width:14px; height:14px; flex:0 0 14px; }
    .category-row { display:flex; align-items:center; gap:8px; margin:6px 0; }
    .category-label { color:#b9cad8; font-size:10px; width:92px; text-align:right; white-space:nowrap; }
    .category-track { flex:1; height:13px; background:#111111; border-radius:5px; overflow:hidden; }
    .category-fill { height:100%; border-radius:5px; }
    .category-value { color:#e8f8ff; font-size:11px; font-weight:700; width:22px; }
    @media (max-width: 980px) {
        .summary-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
        .summary-grid-3 { grid-template-columns:repeat(2,minmax(0,1fr)); }
        .category-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
    }
    .selection-banner { margin: 8px 0; padding:8px 11px; background:#001111; border:1px solid #00e5ff; color:#edfaff; border-radius:8px; font-size:12px; }
    .selection-banner b { color:#00e5ff; }
    .stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
        background:#1a1a1a !important; color:#eefaff !important; border:1px solid #333333 !important;
        border-radius:7px !important; font-weight:750 !important;
    }
    .stButton > button:hover, .stDownloadButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {
        border-color:#00e5ff !important; color:#00e5ff !important;
    }
    @media (max-width: 980px) {
        .quick-links { grid-template-columns: repeat(3, 1fr); }
        .action-links { grid-template-columns: repeat(2, 1fr); }
        .clock { display:none; }
    }
    /* Celular y tablet (hasta 1024 px): todo en una sola columna, sin cortes ni superposiciones (PC no cambia) */
    @media (max-width: 1024px) {
        .block-container { padding-left: .6rem !important; padding-right: .6rem !important; }
        [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: .5rem !important; }
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: 100% !important; flex: 1 1 100% !important; min-width: 0 !important; }
        .wa-brand { flex-wrap: wrap !important; justify-content: center !important; gap: 10px !important; }
        .wa-prod { white-space: normal !important; font-size: 19px !important; text-align: center; }
        .wa-div { height: 40px !important; }
        div.st-key-occ_outer { height: auto !important; min-height: 0 !important; }
        div.st-key-occ_wrap { position: relative !important; top: auto !important; right: auto !important; width: 100% !important;
            height: auto !important; min-height: 282px; margin: 10px 0 !important; }
        /* Lista del Reporte de Ocupación en celular: cada fila se queda en una línea (4 columnas) */
        div[data-testid="stDialog"]:has(.occ-detail-title) [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 4px !important; }
        div[data-testid="stDialog"]:has(.occ-detail-title) [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { width: auto !important; flex: 1 1 0 !important; min-width: 0 !important; }
        div[data-testid="stDialog"]:has(.occ-detail-title) [data-testid="stButton"] button { font-size: 12px !important; padding: 6px 4px !important; word-break: break-word !important; }
        div[data-testid="stDialog"]:has(.occ-detail-title) .occ-detail-head { font-size: 9px !important; padding: 6px 4px !important; white-space: nowrap !important; }
        div[data-testid="stDialog"]:has(.occ-detail-title) .occ-h-full { display: none !important; }
        div[data-testid="stDialog"]:has(.occ-detail-title) .occ-h-short { display: inline !important; }
        /* En celular el logo del Reporte de Ocupación estorbaba los números: se oculta */
        div.st-key-occ_wrap::before { display: none !important; }
        /* Reporte de Ocupación en tablet: cada fila (nombre + número) se queda en una línea */
        div.st-key-occ_wrap [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; }
        div.st-key-occ_wrap [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child { flex: 1 1 auto !important; width: auto !important; min-width: 0 !important; }
        div.st-key-occ_wrap [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child { flex: 0 0 58px !important; width: 58px !important; min-width: 58px !important; }
        div[data-testid="stDialog"] > div { width: 96vw !important; max-width: 96vw !important; }
        div[data-testid="stDialog"] > div:first-child { width: 96vw !important; max-width: 96vw !important; }
    }
    /* Borde cyan intenso alrededor de TODOS los popups (st.dialog) */
    div[data-testid="stDialog"] > div:first-child {
        border: 2px solid #00e5ff !important;
        border-radius: 14px !important;
        box-shadow: 0 0 8px rgba(0,229,255,.35), 0 0 20px rgba(0,229,255,.10) !important;
    }
    /* Botones de TODOS los popups con el estilo neón de los botones de la app (excepto el MENÚ y el Reporte, que ya tienen su estilo) */
    div[data-testid="stDialog"]:not(:has(.st-key-menu_pop)):not(:has(.occ-detail-title)):not(:has(.st-key-occ_wrap)):not(:has(.notas-root)):not(:has(.st-key-guest_mini_panel)) [data-testid="stButton"] button {
        display:flex !important; align-items:center !important; justify-content:center !important;
        min-height:42px !important; padding:0 20px !important; border-radius:999px !important;
        border:2px solid #00e5ff !important;
        background:linear-gradient(90deg, #02101f 0%, #061d38 55%, #02101f 100%) !important;
        color:#f0faff !important;
        font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:11px !important;
        letter-spacing:1px !important; text-transform:uppercase !important;
        text-shadow:0 0 3px rgba(0,229,255,.7) !important;
        box-shadow:0 0 3px #00e5ff, 0 0 9px rgba(0,229,255,.3), inset 0 0 8px rgba(0,229,255,.18) !important;
        transition:box-shadow .2s ease !important;
    }
    div[data-testid="stDialog"]:not(:has(.st-key-menu_pop)):not(:has(.occ-detail-title)):not(:has(.st-key-occ_wrap)):not(:has(.notas-root)):not(:has(.st-key-guest_mini_panel)) [data-testid="stButton"] button:hover {
        box-shadow:0 0 4px #00e5ff, 0 0 14px rgba(0,229,255,.4), inset 0 0 10px rgba(0,229,255,.25) !important;
        color:#ffffff !important;
    }
    /* Cortina en TODOS los popups: se abren desde el centro hacia arriba y abajo (1.2 s) */
    @keyframes menu_curtain { from { clip-path: inset(50% -60px 50% -60px); } to { clip-path: inset(-60px -60px -60px -60px); } }
    div[data-testid="stDialog"] > div {
        animation: menu_curtain 1.2s ease-out both;
    }
    /* Doble línea cyan + turquesa recorriendo el borde de TODOS los popups (en sentidos contrarios) */
    @property --pop-ang { syntax:'<angle>'; inherits:false; initial-value:0deg; }
    @keyframes pop-scan-fwd { to { --pop-ang:360deg; } }
    @keyframes pop-scan-rev { to { --pop-ang:-360deg; } }
    div[data-testid="stDialog"] > div:first-child::before,
    div[data-testid="stDialog"] > div:first-child::after {
        content:""; position:absolute; inset:0; border-radius:14px; padding:3px; pointer-events:none; z-index:50;
        -webkit-mask:linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
        -webkit-mask-composite:xor; mask-composite:exclude;
    }
    div[data-testid="stDialog"] > div:first-child::before {
        background:conic-gradient(from var(--pop-ang), transparent 0deg, transparent 290deg, rgba(255,196,0,.35) 320deg, #ffc400 344deg, #fff6c2 360deg);
        filter:drop-shadow(0 0 4px rgba(255,196,0,.95));
        animation:pop-scan-fwd 4s linear infinite;
    }
    div[data-testid="stDialog"] > div:first-child::after {
        background:conic-gradient(from calc(var(--pop-ang) + 180deg), transparent 0deg, transparent 290deg, rgba(255,215,90,.35) 320deg, #ffd75a 344deg, #fffbe0 360deg);
        filter:drop-shadow(0 0 4px rgba(255,215,90,.95));
        animation:pop-scan-rev 4s linear infinite;
    }
</style>
    """,
    unsafe_allow_html=True,
)


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def safe_text(value: object) -> str:
    """Escapa datos de base de datos antes de interpolarlos en HTML."""
    if value is None or pd.isna(value):
        return ""
    return html.escape(str(value))


# -----------------------------------------------------------------------------
# Exportar tablas a Excel / PDF (usado por el Directorio Telefónico, etc.)
# -----------------------------------------------------------------------------

def exportar_excel_bytes(df: pd.DataFrame, headers: dict[str, str] | None = None, sheet_name: str = "Datos") -> bytes:
    """Genera un .xlsx en memoria a partir de un DataFrame.

    `headers` (opcional) mapea nombre_de_columna -> encabezado bonito para
    mostrar en el Excel (ej: {"colaborador": "Colaborador"}).
    """
    export_df = df.copy()
    if headers:
        export_df = export_df.rename(columns=headers)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        export_df.to_excel(writer, index=False, sheet_name=sheet_name)
        worksheet = writer.sheets[sheet_name]
        for idx, column in enumerate(export_df.columns):
            max_len = max(
                [len(str(column))] + [len(str(v)) for v in export_df[column].astype(str).tolist()]
            )
            worksheet.column_dimensions[chr(65 + idx) if idx < 26 else "A"].width = min(max_len + 3, 45)
    return buffer.getvalue()


def exportar_pdf_bytes(df: pd.DataFrame, headers: dict[str, str] | None = None, title: str = "Reporte") -> bytes:
    """Genera un PDF en memoria con una tabla simple a partir de un DataFrame."""
    from fpdf import FPDF

    export_df = df.copy()
    if headers:
        export_df = export_df.rename(columns=headers)
    export_df = export_df.fillna("").astype(str)

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=10)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, title, ln=1)
    pdf.set_font("Helvetica", "", 8)
    pdf.cell(0, 5, f"Generado: {ahora_cr().strftime('%d/%m/%Y %H:%M')}  ·  {len(export_df)} registros", ln=1)
    pdf.ln(2)

    columns = list(export_df.columns)
    page_width = pdf.w - 20
    row_height = 6

    def _clip(text: str, width_mm: float, font_size: float) -> str:
        """Recorta `text` con '...' si no entra en `width_mm` al tamaño de fuente actual."""
        pdf.set_font("Helvetica", "", font_size)
        max_w = width_mm - 2
        if pdf.get_string_width(text) <= max_w:
            return text
        clipped = text
        while clipped and pdf.get_string_width(clipped + "...") > max_w:
            clipped = clipped[:-1]
        return (clipped + "...") if clipped else text[:1]

    # Anchos proporcionales al contenido más largo de cada columna (con topes
    # razonables) en vez de dividir el ancho de página en partes iguales —
    # así "Nombre / Puesto" (texto largo) no se encima con la columna vecina.
    raw_widths = []
    for col in columns:
        longest = max([len(str(col))] + [len(v) for v in export_df[col].tolist()] or [1])
        raw_widths.append(min(max(longest, 6), 45))
    total_raw = sum(raw_widths) or 1
    col_widths = [w / total_raw * page_width for w in raw_widths]

    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(20, 20, 20)
    pdf.set_text_color(255, 255, 255)
    for col, width_mm in zip(columns, col_widths):
        pdf.cell(width_mm, row_height, _clip(str(col), width_mm, 8), border=1, fill=True)
    pdf.ln(row_height)

    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(0, 0, 0)
    for _, row in export_df.iterrows():
        for col, width_mm in zip(columns, col_widths):
            pdf.cell(width_mm, row_height, _clip(str(row[col]), width_mm, 7.5), border=1)
        pdf.ln(row_height)

    return bytes(pdf.output())


def parse_fecha(value: object) -> datetime | None:
    """Convierte un valor de fecha (texto o fecha real) a datetime.

    CORRECCIÓN: cuando `pd.read_excel()` lee una celda de Excel formateada
    como fecha, entrega un objeto `Timestamp`/`datetime` real, NO un texto.
    Antes, esta función lo convertía directo a string con `str(value)`, lo
    que producía algo como "2026-09-07 00:00:00" (con hora incluida) — un
    texto que no calzaba con NINGÚN patrón de abajo (todos esperan solo
    fecha, sin hora). Eso hacía que `parse_fecha` devolviera `None` y que
    `normalizar_fecha` guardara el texto crudo sin formatear, en vez de
    "September 07, 2026" como el resto de la app.

    La solución: revisar PRIMERO si el valor ya es un objeto de fecha
    (Timestamp de pandas es subclase de datetime, así que un solo chequeo
    cubre ambos) y, de ser así, usarlo directamente sin pasar por texto.
    """
    if value is None or pd.isna(value):
        return None

    # Timestamp de pandas es subclase de datetime.datetime -> este chequeo
    # cubre tanto Timestamps como objetos datetime normales.
    if isinstance(value, datetime):
        return datetime(value.year, value.month, value.day)
    # Objetos `date` "puros" (sin hora), por si aparecen en otra fuente.
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)

    value_str = str(value).strip()
    if not value_str:
        return None

    for pattern in (
        "%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%B %d", "%b %d",
        "%Y-%m-%d %H:%M:%S", "%m/%d/%Y", "%m/%d/%Y %H:%M:%S",
    ):
        try:
            return datetime.strptime(value_str, pattern)
        except ValueError:
            continue

    # Último recurso: dejar que pandas intente inferir el formato
    # (cubre variantes que no anticipamos en la lista de patrones).
    parsed = pd.to_datetime(value_str, errors="coerce")
    if pd.notna(parsed):
        return parsed.to_pydatetime()
    return None


def normalizar_fecha(value: object) -> str:
    date_value = parse_fecha(value)
    if date_value:
        if date_value.year == 1900:
            date_value = date_value.replace(year=ahora_cr().year)
        return date_value.strftime("%B %d, %Y")
    return "" if value is None or pd.isna(value) else str(value).strip()


def normalizar_room(value: object) -> str:
    """Limpia el valor de ROOM: quita el ".0" que Excel deja al importar.

    IMPORTANTE: no convierte el valor a número, para no perder habitaciones
    escritas con ceros a la izquierda ("0821") o con letras ("PH-2"). Solo
    elimina el sufijo decimal cuando el valor es un entero tipo "811.0"
    (que es como llega una celda numérica de Excel) -> "811".
    """
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if not text or text.lower() in ("nan", "none", "null"):
        return ""
    if re.fullmatch(r"[+-]?\d+\.0+", text):
        return text.split(".")[0]
    return text


def normalizar_rate(value: object) -> str:
    """Deja RATE siempre con el símbolo $ (y sin el ".0" que agrega Excel).

    Se usa al importar, al guardar y al mostrar la tabla, así el valor queda
    consistente venga con "$" o sin él: "250", "250.0" y "$250" terminan
    todos como "$250". Si el texto no tiene números (por ejemplo "COMP") se
    respeta tal cual. Los dígitos siguen intactos para `evaluar_vip`, que los
    extrae del texto con `_extraer_numeros_rate`.
    """
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if not text or text.lower() in ("nan", "none", "null"):
        return ""
    match = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    if not match:
        return text
    numero = match.group(0)
    if re.fullmatch(r"\d[\d,]*\.0+", numero):
        numero = numero.split(".")[0]
    reemplazo = numero if "$" in text else "$" + numero
    return text[: match.start()] + reemplazo + text[match.end():]


def formatear_fecha_corta(value: object) -> str:
    """Formatea una fecha para MOSTRARSE en la tabla como "Sep 14, 2026" en
    vez de "September 14, 2026".

    IMPORTANTE: esto es solo para presentación en el grid. Los valores que
    se guardan en Supabase (via `normalizar_fecha`, `check_in.strftime(...)`,
    etc.) y los que usan los filtros (`apply_filters`, los links de checkout
    por fecha, `fecha_date` en la URL) siguen usando el formato largo
    "%B %d, %Y" sin ningún cambio. Esta función solo interviene al construir
    el DataFrame `visible` que se le pasa a AgGrid.
    """
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    parsed = parse_fecha(text)
    if not parsed:
        return text
    if parsed.year == 1900:
        parsed = parsed.replace(year=ahora_cr().year)
    return parsed.strftime("%b %d, %Y")


def es_checkout_pasado(check_out_value: object) -> bool:
    """True si `check_out_value` (fecha guardada, con o sin el icono 🏃 ya
    pegado) ya pasó (es hoy o antes de hoy). Usado tanto para pintar el
    icono 🏃 en la tabla principal como para saber en HUÉSPEDES cuáles
    reservas ya hicieron checkout."""
    if check_out_value is None or pd.isna(check_out_value):
        return False
    val_str = str(check_out_value).strip()
    if not val_str:
        return False
    cleaned = re.sub(r"(\d{4})\s*[^\d]*$", r"\1", val_str).strip()
    dt = parse_fecha(cleaned)
    if not dt:
        return False
    today = ahora_cr().replace(hour=0, minute=0, second=0, microsecond=0)
    return dt.replace(hour=0, minute=0, second=0, microsecond=0) <= today


def normalizar_eta(value: object) -> str:
    """Normaliza un valor de ETA a la misma forma que usan las opciones del
    selector de horas ("9:00 AM", "11:00 AM", sin cero a la izquierda).

    Soporta:
    - Texto ya en formato "hh:mm AM/PM" CON o SIN cero a la izquierda
      (ej. "09:00 AM", "9:00 AM", "03:00 PM") — así se puede importar el
      Excel con el formato "11:00 AM", "09:00 AM", "03:00 PM" tal cual lo
      pide el usuario.
    - Texto en formato 24 horas ("09:00", "15:00").
    - Objetos `datetime.time` / `datetime.datetime` / `pandas.Timestamp`,
      por si Excel guardó la celda con formato de hora real en vez de texto.
    - Vacío / "-- Sin hora --" / valores no reconocibles -> se devuelve "".
    """
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, datetime):
        return value.strftime("%I:%M %p").lstrip("0")
    if isinstance(value, time_cls):
        return value.strftime("%I:%M %p").lstrip("0")

    text = str(value).strip()
    if not text or text.lower() in ("nan", "none", "null", "-- sin hora --"):
        return ""

    for pattern in ("%I:%M %p", "%I:%M%p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text.upper(), pattern).strftime("%I:%M %p").lstrip("0")
        except ValueError:
            continue
    # No se pudo reconocer el formato: se deja el texto tal cual llegó en
    # vez de perderlo (mejor que mostrar vacío si el usuario escribió algo
    # que no calza con los patrones de arriba).
    return text


def generate_eta_options() -> list[str]:
    """Genera lista de horas cada 30 min en formato 12h AM/PM."""
    options = ["-- Sin hora --"]
    for hour in range(24):
        for minute in (0, 30):
            t = datetime.strptime(f"{hour}:{minute:02d}", "%H:%M")
            options.append(t.strftime("%I:%M %p").lstrip("0"))
    return options


def parse_eta_index(current: str, options: list[str]) -> int:
    """Devuelve el indice de la opcion que coincida con current, o 0.

    Primero intenta un match exacto de texto; si no calza (por ejemplo,
    datos importados con cero a la izquierda: "09:00 AM" en vez de
    "9:00 AM"), reintenta comparando la hora real en vez del texto.
    """
    if not current or current.strip() in ("", "nan", "none"):
        return 0
    current_clean = current.strip().upper()
    for i, opt in enumerate(options):
        if opt.upper() == current_clean:
            return i
    try:
        parsed_time = datetime.strptime(current_clean, "%I:%M %p").time()
    except ValueError:
        return 0
    for i, opt in enumerate(options):
        try:
            opt_time = datetime.strptime(opt.upper(), "%I:%M %p").time()
        except ValueError:
            continue
        if opt_time == parsed_time:
            return i
    return 0

def calcular_noches(check_in: object, check_out: object) -> int | None:
    """Devuelve checkout - checkin, sin contar una noche negativa."""
    start, end = parse_fecha(check_in), parse_fecha(check_out)
    if not start or not end:
        return None
    current_year = ahora_cr().year
    if start.year == 1900:
        start = start.replace(year=current_year)
    if end.year == 1900:
        end = end.replace(year=current_year)
    nights = (end - start).days
    return nights if nights >= 0 else None


def date_from_filter(value: str | None) -> datetime | None:
    try:
        return datetime.strptime(value or "", "%Y-%m-%d")
    except ValueError:
        return None


def url_with(**params: str) -> str:
    """Fusiona parámetros nuevos con los query_params actuales (conserva filtros)."""
    current = {k: v for k, v in st.query_params.items()}
    for key, value in params.items():
        if value in (None, ""):
            current.pop(key, None)
        else:
            current[key] = value
    return "?" + urlencode(current) if current else "?"


def _toggle_card_flip(flag: str) -> None:
    """Voltea una tarjeta del header (arrivals / reminders / QR). El estado vive en session_state."""
    st.session_state[flag] = not st.session_state.get(flag, False)


def _close_card(flag: str) -> None:
    """Regresa la tarjeta volteada al boton del header."""
    st.session_state[flag] = False


_HEADER_CARD_FLIPS = (
    # (flag de estado, contenedor del boton frente, contenedor de la tarjeta, ancho px)
    ("arrivals_flipped", "header_arrivals_btn", "card_arrivals_back", 440),
    ("reminders_flipped", "header_reminders_btn", "card_reminders_back", 980),
    ("qrcode_flipped", "header_qrcode_btn", "card_qrcode_back", 760),
)


def _header_card_flip_css() -> str:
    """CSS del giro 3D de los botones del header y del panel fijo de cada tarjeta."""
    parts = [
        "<style>",
        "@keyframes cardFlipIn { from { transform:translateX(-50%) perspective(1400px) rotateY(90deg); opacity:0; }"
        " to { transform:translateX(-50%) perspective(1400px) rotateY(0deg); opacity:1; } }",
    ]
    for flag, front, back, width in _HEADER_CARD_FLIPS:
        flipped = bool(st.session_state.get(flag, False))
        rot = "-180" if flipped else "0"
        parts.append(
            f".st-key-{front} {{ backface-visibility:hidden !important; -webkit-backface-visibility:hidden !important;"
            " transition:transform .7s cubic-bezier(.4,.2,.2,1);"
            f" transform:perspective(1000px) rotateY({rot}deg) !important; }}"
        )
        parts.append(
            f".st-key-{back} {{ position:fixed !important; top:3vh; left:50%; width:min({width}px,94vw) !important;"
            " max-height:94vh; overflow-y:auto; box-sizing:border-box; padding:18px 22px;"
            " border:2px solid #00e5ff !important; border-radius:14px; background:#05080f;"
            " box-shadow:0 0 8px rgba(0,229,255,.35), 0 0 20px rgba(0,229,255,.10); z-index:1000;"
            " transform:translateX(-50%); animation:cardFlipIn .7s cubic-bezier(.4,.2,.2,1) both; }"
        )
        # Mismas lineas doradas que recorren los popups (st.dialog)
        parts.append(
            f".st-key-{back}::before, .st-key-{back}::after {{ content:''; position:fixed; inset:0; border-radius:14px;"
            " padding:3px; pointer-events:none; z-index:1001;"
            " -webkit-mask:linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);"
            " -webkit-mask-composite:xor; mask-composite:exclude; }"
            f".st-key-{back}::before {{ background:conic-gradient(from var(--pop-ang), transparent 0deg, transparent 290deg, rgba(255,196,0,.35) 320deg, #ffc400 344deg, #fff6c2 360deg);"
            " filter:drop-shadow(0 0 4px rgba(255,196,0,.95)); animation:pop-scan-fwd 4s linear infinite; }"
            f".st-key-{back}::after {{ background:conic-gradient(from calc(var(--pop-ang) + 180deg), transparent 0deg, transparent 290deg, rgba(255,215,90,.35) 320deg, #ffd75a 344deg, #fffbe0 360deg);"
            " filter:drop-shadow(0 0 4px rgba(255,215,90,.95)); animation:pop-scan-rev 4s linear infinite; }"
        )
    parts.append("</style>")
    return "".join(parts)


def clear_selection() -> None:
    for key in ("selected_reservation", "selected_reservation_id"):
        st.session_state.pop(key, None)


def get_action() -> str:
    return str(st.query_params.get("action", ""))


def set_action(action: str) -> None:
    st.query_params["action"] = action
    st.rerun()


def get_selected_reservation(df: pd.DataFrame) -> dict | None:
    """Recupera la reserva seleccionada desde session_state o query_params."""
    reservation = st.session_state.get("selected_reservation")
    if reservation:
        return reservation
    sel_id = st.query_params.get("sel_id")
    if sel_id:
        candidate = df[df["id"].astype(str) == str(sel_id)]
        if not candidate.empty:
            row = candidate.iloc[0].to_dict()
            st.session_state["selected_reservation"] = row
            st.session_state["selected_reservation_id"] = sel_id
            return row
    return None


def bump_grid_version() -> None:
    """Fuerza que AgGrid se vuelva a montar desde cero en el próximo render.

    CORRECCIÓN (tabla en blanco tras Guardar Cambios): streamlit-aggrid es un
    componente basado en iframe. Cuando reutilizamos el mismo `key` en cada
    `st.rerun()`, el componente NO se destruye/recrea: solo recibe props
    nuevas dentro del mismo iframe/instancia de AG Grid. Justo después de
    editar/borrar/crear una reserva, la fila que estaba seleccionada ya no
    calza con los datos nuevos (no usamos `getRowId`), y el grid queda en un
    estado interno inconsistente que se renderiza en blanco. Solo una
    recarga real de página (como el link "APLICAR FECHA", que navega con
    <a href>) fuerza un iframe nuevo y "arregla" la tabla — por eso el
    workaround manual funcionaba.

    La solución real: cambiar el `key` del AgGrid cada vez que los datos
    cambian, para que Streamlit destruya el iframe viejo y monte uno nuevo,
    sin depender de una recarga de página manual.
    """
    st.session_state["grid_version"] = st.session_state.get("grid_version", 0) + 1


def clear_page() -> None:
    clear_selection()
    st.session_state.bulk_selected_ids = []
    bump_grid_version()
    # Preservar filtros; solo eliminamos parámetros de navegación
    for key in list(st.query_params.keys()):
        if key in ("action", "sel_id"):
            del st.query_params[key]
    st.query_params["skip_splash"] = "1"
    st.rerun()


# -----------------------------------------------------------------------------
# Supabase CRUD
# -----------------------------------------------------------------------------

@st.cache_resource
def init_supabase() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


try:
    supabase = init_supabase()
except KeyError:
    st.error("Configura `SUPABASE_URL` y `SUPABASE_KEY` en los Secrets de Streamlit.")
    st.stop()


@st.cache_data(ttl=30, show_spinner=False)
def cargar_reservaciones() -> pd.DataFrame:
    response = supabase.table(TABLE_NAME).select("*").execute()
    df = pd.DataFrame(response.data)
    if df.empty:
        return pd.DataFrame(columns=DB_COLUMNS + ["nights", RECOGNITION_COLUMN])

    for column in DB_COLUMNS:
        if column not in df.columns:
            df[column] = "" if column != "qty" else 0
    if RECOGNITION_COLUMN not in df.columns:
        df[RECOGNITION_COLUMN] = False

    df["nights"] = df.apply(
        lambda row: calcular_noches(row.get("check_in"), row.get("check_out")), axis=1
    )
    sort_date = df["check_in"].map(parse_fecha)
    return df.assign(_sort_date=sort_date).sort_values(
        by=["_sort_date", "name"], na_position="last"
    ).drop(columns="_sort_date")


@st.cache_data(ttl=30, show_spinner=False)
def recognition_column_available() -> bool:
    """Detecta si Supabase ya tiene el campo persistente de Recognition."""
    try:
        supabase.table(TABLE_NAME).select(RECOGNITION_COLUMN).limit(1).execute()
        return True
    except Exception:
        return False


def is_recognition_marked(value: object) -> bool:
    """Interpreta valores booleanos de Supabase y valores legados seguros."""
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "sí", "si", "on", "x"}


def recognition_percentage_label(recognized_count: int, total_count: int) -> str:
    """Formatea la proporción a dos decimales, truncada para coincidir con el ejemplo del usuario."""
    if total_count <= 0:
        return "0.00%"
    hundredths = (recognized_count * 10_000) // total_count
    return f"{hundredths // 100}.{hundredths % 100:02d}%"


def load_shared_counter() -> int:
    """Lee el único valor numérico del contador compartido en Supabase."""
    response = (
        supabase.table(COUNTER_TABLE)
        .select("value")
        .eq("id", COUNTER_ROW_ID)
        .limit(1)
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise RuntimeError("No existe la fila inicial del contador compartido.")

    value = int(rows[0]["value"])
    if not 0 <= value <= 100:
        raise ValueError("El contador guardado está fuera del rango permitido.")
    return value


def adjust_shared_counter(delta: int) -> None:
    """Suma o resta uno de forma atómica; Supabase limita el valor a 0–100."""
    if isinstance(delta, bool) or delta not in (-1, 1):
        raise ValueError("El contador solo puede cambiar de uno en uno.")
    supabase.rpc("adjust_concierge_counter", {"p_delta": delta}).execute()


def _shared_counter_reset() -> None:
    """Pone el contador compartido en 0 bajando de uno en uno (el RPC solo acepta ±1)."""
    try:
        valor_actual = load_shared_counter()
        for _ in range(valor_actual):
            adjust_shared_counter(-1)
    except Exception:
        st.session_state["shared_counter_error"] = (
            "No se pudo reiniciar el contador. Verifica la conexión con Supabase."
        )
    else:
        st.session_state.pop("shared_counter_error", None)


def _shared_counter_step(delta: int) -> None:
    """Callback de las flechas; conserva el error para mostrarlo en el popup."""
    try:
        adjust_shared_counter(delta)
    except Exception:
        st.session_state["shared_counter_error"] = (
            "No se pudo actualizar el contador. Verifica que la migración de "
            "Supabase esté aplicada y que la conexión funcione."
        )
    else:
        st.session_state.pop("shared_counter_error", None)


def insertar_reserva(data: dict) -> None:
    supabase.table(TABLE_NAME).insert(data).execute()
    st.cache_data.clear()
    bump_grid_version()


def actualizar_reserva(reservation_id: object, data: dict) -> None:
    supabase.table(TABLE_NAME).update(data).eq("id", reservation_id).execute()
    st.cache_data.clear()
    bump_grid_version()


def eliminar_reserva(reservation_id: object) -> None:
    supabase.table(TABLE_NAME).delete().eq("id", reservation_id).execute()
    st.cache_data.clear()
    bump_grid_version()


def eliminar_reservas(reservation_ids: list) -> None:
    if reservation_ids:
        supabase.table(TABLE_NAME).delete().in_("id", reservation_ids).execute()
        st.cache_data.clear()
        bump_grid_version()


def insertar_lote(records: list[dict]) -> None:
    if records:
        supabase.table(TABLE_NAME).insert(records).execute()
        st.cache_data.clear()
        bump_grid_version()


# -----------------------------------------------------------------------------
# Reminders (tabla `activity_logs`)
# -----------------------------------------------------------------------------

REMINDERS_TABLE = "activity_logs"


@st.cache_data(ttl=30, show_spinner=False)
def cargar_reminders() -> pd.DataFrame:
    response = supabase.table(REMINDERS_TABLE).select("*").execute()
    df = pd.DataFrame(response.data)
    if df.empty:
        return pd.DataFrame(columns=["id", "activity", "active_date", "due_date", "created_at"])
    sort_key = df["active_date"].map(parse_fecha) if "active_date" in df.columns else None
    if sort_key is not None:
        df = df.assign(_sort=sort_key).sort_values(by="_sort", na_position="last").drop(columns="_sort")
    return df.reset_index(drop=True)


def insertar_reminder(activity: str, active_date: date, due_date: date) -> None:
    supabase.table(REMINDERS_TABLE).insert({
        "activity": activity,
        "active_date": active_date.isoformat(),
        "due_date": due_date.isoformat(),
    }).execute()
    st.cache_data.clear()


def actualizar_reminder(reminder_id: object, activity: str, active_date: date, due_date: date) -> None:
    supabase.table(REMINDERS_TABLE).update({
        "activity": activity,
        "active_date": active_date.isoformat(),
        "due_date": due_date.isoformat(),
    }).eq("id", reminder_id).execute()
    st.cache_data.clear()


def eliminar_reminder(reminder_id: object) -> None:
    supabase.table(REMINDERS_TABLE).delete().eq("id", reminder_id).execute()
    st.cache_data.clear()


def reminders_tiene_contenido() -> bool:
    """True si hay al menos un reminder con actividad (texto) guardado."""
    df = cargar_reminders()
    if df.empty or "activity" not in df.columns:
        return False
    return df["activity"].astype(str).str.strip().ne("").any()


def reminders_contar_activos() -> int:
    """Cuenta cuántos reminders tienen actividad (texto) guardada."""
    df = cargar_reminders()
    if df.empty or "activity" not in df.columns:
        return 0
    return int(df["activity"].astype(str).str.strip().ne("").sum())


def limpiar_reminders_vencidos() -> None:
    """Borra automáticamente los reminders cuyo Due Date ya pasó (antes de hoy)."""
    df = cargar_reminders()
    if df.empty or "due_date" not in df.columns or "id" not in df.columns:
        return
    hoy = ahora_cr().date()
    vencidos = []
    for _, row in df.iterrows():
        due = parse_fecha(row.get("due_date"))
        if due is None:
            continue
        due_date_only = due.date() if isinstance(due, datetime) else due
        if due_date_only < hoy:
            vencidos.append(row.get("id"))
    if vencidos:
        supabase.table(REMINDERS_TABLE).delete().in_("id", vencidos).execute()
        st.cache_data.clear()


# -----------------------------------------------------------------------------
# Directorio Telefónico (tabla `directorio_personal`)  -  Supabase CRUD
# -----------------------------------------------------------------------------

DIRECTORIO_TABLE = "directorio_personal"
# Proporciones de las columnas de la tabla del Directorio (colaborador,
# departamento, puesto, correo, extension, telefono). PUESTO y CORREO llevan
# mas ancho porque son los que se cortaban con el popup estrecho.
DIRECTORIO_ROW_RATIOS = [1.5, 1.3, 2.0, 2.1, 0.9, 1.1]
DIRECTORIO_HEADERS = ["COLABORADOR", "DEPARTAMENTO", "PUESTO", "CORREO", "EXT.", "TELÉFONO"]
DIRECTORIO_COLUMNS = [
    "colaborador", "departamento", "nombre_puesto",
    "correo_electronico", "extension", "telefono_contacto",
]
# Encabezados tal cual vienen en "Directorio Telefonico.xlsx", para poder
# importar el Excel original directamente sin tener que renombrar columnas.
DIRECTORIO_EXCEL_HEADERS = {
    "Colaborador": "colaborador",
    "Departamento": "departamento",
    "Nombre / Puesto": "nombre_puesto",
    "Correo Electrónico": "correo_electronico",
    "Extensión": "extension",
    "Teléfono de Contacto": "telefono_contacto",
}


@st.cache_data(ttl=30, show_spinner=False)
def cargar_directorio() -> pd.DataFrame:
    response = supabase.table(DIRECTORIO_TABLE).select("*").execute()
    df = pd.DataFrame(response.data)
    if df.empty:
        return pd.DataFrame(columns=["id"] + DIRECTORIO_COLUMNS)
    for column in DIRECTORIO_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df.sort_values(
        by=["departamento", "colaborador"], na_position="last", key=lambda s: s.fillna("").astype(str).str.lower()
    ).reset_index(drop=True)


def insertar_colaborador(data: dict) -> None:
    supabase.table(DIRECTORIO_TABLE).insert(data).execute()
    st.cache_data.clear()


def actualizar_colaborador(colaborador_id: object, data: dict) -> None:
    supabase.table(DIRECTORIO_TABLE).update(data).eq("id", colaborador_id).execute()
    st.cache_data.clear()


def eliminar_colaborador(colaborador_id: object) -> None:
    supabase.table(DIRECTORIO_TABLE).delete().eq("id", colaborador_id).execute()
    st.cache_data.clear()


def insertar_colaboradores_lote(records: list[dict]) -> None:
    if records:
        supabase.table(DIRECTORIO_TABLE).insert(records).execute()
        st.cache_data.clear()


# -----------------------------------------------------------------------------
# Huéspedes / Contactos extra (tabla `guests`)  -  Supabase CRUD
#
# Columnas en Supabase: id (uuid), nombre (text), telefono (text),
# detalles (text), created_at (timestamptz, autogenerado).
# -----------------------------------------------------------------------------

GUESTS_TABLE = "guests"
GUESTS_COLUMNS = ["nombre", "telefono", "detalles"]


@st.cache_data(ttl=30, show_spinner=False)
def cargar_guests() -> pd.DataFrame:
    response = supabase.table(GUESTS_TABLE).select("*").execute()
    df = pd.DataFrame(response.data)
    if df.empty:
        return pd.DataFrame(columns=["id"] + GUESTS_COLUMNS + ["created_at"])
    for column in GUESTS_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df


def buscar_guest_por_nombre(nombre: str, guests_df: pd.DataFrame | None = None) -> dict | None:
    """Busca en `guests` (por nombre, sin distinguir mayúsculas/espacios) el
    contacto extra guardado para un huésped de la tabla principal."""
    if guests_df is None:
        guests_df = cargar_guests()
    if guests_df.empty or not nombre:
        return None
    text = nombre.strip().lower()
    matches = guests_df[guests_df["nombre"].astype(str).str.strip().str.lower() == text]
    if matches.empty:
        return None
    return matches.iloc[0].to_dict()


def insertar_guest(data: dict) -> None:
    supabase.table(GUESTS_TABLE).insert(data).execute()
    st.cache_data.clear()


def actualizar_guest(guest_id: object, data: dict) -> None:
    supabase.table(GUESTS_TABLE).update(data).eq("id", guest_id).execute()
    st.cache_data.clear()


def eliminar_guest(guest_id: object) -> None:
    supabase.table(GUESTS_TABLE).delete().eq("id", guest_id).execute()
    st.cache_data.clear()


def limpiar_guests_checkout() -> None:
    """Borra automáticamente de `guests` los contactos de huéspedes cuyas
    reservas YA hicieron checkout (o que ya no existen en la tabla
    principal), para que en HUÉSPEDES solo queden los datos de reservas que
    todavía no han hecho checkout. Se corre cada vez que se abre el popup
    de Huéspedes."""
    guests_df = cargar_guests()
    if guests_df.empty:
        return

    reservas_df = cargar_reservaciones()
    activos = set()
    if not reservas_df.empty:
        for _, row in reservas_df.iterrows():
            if es_checkout_pasado(row.get("check_out")):
                continue
            nombre = str(row.get("name", "")).strip().lower()
            if nombre:
                activos.add(nombre)

    to_delete = [
        row["id"] for _, row in guests_df.iterrows()
        if str(row.get("nombre", "")).strip().lower() not in activos
    ]
    if to_delete:
        supabase.table(GUESTS_TABLE).delete().in_("id", to_delete).execute()
        st.cache_data.clear()


# -----------------------------------------------------------------------------
# Pending  -  Supabase CRUD
# Columnas en Supabase: id (int8, autogenerado), numero_orden (int,
# 1 a 15), contenido (text), actualizado_at (timestamptz).
# -----------------------------------------------------------------------------

PENDING_TABLE = "block_notas"
PENDING_LINES = 15


@st.cache_data(ttl=15, show_spinner=False)
def cargar_pending() -> dict:
    """Devuelve {numero_orden: {"id": ..., "contenido": ...}} con lo que
    haya guardado en `block_notas`."""
    response = supabase.table(PENDING_TABLE).select("*").execute()
    data = {}
    for row in response.data or []:
        try:
            numero = int(row.get("numero_orden"))
        except (TypeError, ValueError):
            continue
        data[numero] = {"id": row.get("id"), "contenido": row.get("contenido", "") or ""}
    return data


def guardar_pending_linea(numero: int, texto: str) -> None:
    """Guarda (o borra si queda vacío) el contenido de una línea puntual."""
    texto = (texto or "").strip()
    existentes = cargar_pending()
    existente = existentes.get(numero)

    if not texto:
        if existente:
            eliminar_pending_linea(numero)
        return

    payload = {"numero_orden": numero, "contenido": texto, "actualizado_at": datetime.utcnow().isoformat()}
    if existente:
        supabase.table(PENDING_TABLE).update(payload).eq("id", existente["id"]).execute()
    else:
        supabase.table(PENDING_TABLE).insert(payload).execute()
    st.cache_data.clear()


def eliminar_pending_linea(numero: int) -> None:
    """Borra de la base de datos la línea `numero` (queda vacía)."""
    existentes = cargar_pending()
    existente = existentes.get(numero)
    if existente and existente.get("id") is not None:
        supabase.table(PENDING_TABLE).delete().eq("id", existente["id"]).execute()
    else:
        # Respaldo: por si no se encontró por id, intenta por numero_orden.
        supabase.table(PENDING_TABLE).delete().eq("numero_orden", numero).execute()
    st.cache_data.clear()


def eliminar_pending_todo() -> None:
    """Borra de la base de datos las 15 líneas."""
    existentes = cargar_pending()
    ids = [v["id"] for v in existentes.values() if v.get("id") is not None]
    if ids:
        supabase.table(PENDING_TABLE).delete().in_("id", ids).execute()
    st.cache_data.clear()


def _reminders_red_css() -> str:
    """CSS del botón REMINDERS en rojo. Se emite también después de NEON_PILL_CSS
    (que se repite en el dashboard) para que no la sobrescriba."""
    return """
    <style>
    .st-key-header_reminders_btn button {
        --c:#FF1744;
        background: linear-gradient(135deg,#B91C1C,#FF1744) !important;
        color:#ffffff !important;
        border:1px solid rgba(255,23,68,.7) !important;
        box-shadow:0 0 14px rgba(255,23,68,.55) !important;
        animation: reminderPulse 1.6s ease-in-out infinite;
    }
    @keyframes reminderPulse {
        0%, 100% { box-shadow:0 0 10px rgba(255,23,68,.45); }
        50% { box-shadow:0 0 20px rgba(255,23,68,.85); }
    }
    </style>
    """


def pending_tiene_contenido() -> bool:
    """True si alguna de las 15 líneas del Pending tiene texto."""
    data = cargar_pending()
    return any((v.get("contenido") or "").strip() for v in data.values())


def pending_contar_lineas() -> int:
    """Cuenta cuántas de las 15 líneas del Pending tienen texto."""
    data = cargar_pending()
    return sum(1 for v in data.values() if (v.get("contenido") or "").strip())


# -----------------------------------------------------------------------------
# Bonus / Aguinaldo  -  Supabase CRUD
# -----------------------------------------------------------------------------

BONUS_TABLE = "bonus_registro"


def cargar_bonus(year: int) -> dict[int, list[str]]:
    """Carga los datos de bonus para un año desde Supabase."""
    try:
        response = supabase.table(BONUS_TABLE).select("data").eq("year", year).execute()
        if response.data:
            raw = response.data[0]["data"]
            return {int(k): v for k, v in raw.items()}
    except Exception:
        pass
    return {m: ["", ""] for m in range(12)}


def guardar_bonus(year: int, data: dict[int, list[str]]) -> None:
    """Guarda o actualiza los datos de bonus para un año en Supabase."""
    try:
        # Verificar si ya existe
        existing = supabase.table(BONUS_TABLE).select("id").eq("year", year).execute()
        payload = {"year": year, "data": data}
        if existing.data:
            supabase.table(BONUS_TABLE).update({"data": data}).eq("year", year).execute()
        else:
            supabase.table(BONUS_TABLE).insert(payload).execute()
    except Exception as exc:
        st.error(f"No se pudo guardar en Supabase: {exc}")


def borrar_bonus(year: int) -> None:
    """Elimina los datos de bonus para un año."""
    try:
        supabase.table(BONUS_TABLE).delete().eq("year", year).execute()
    except Exception:
        pass


# -----------------------------------------------------------------------------
# Exportaciones
# -----------------------------------------------------------------------------

def exportar_excel_categorias_safe(df: pd.DataFrame) -> BytesIO:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    export_columns = [
        ("eta", "ETA"), ("name", "NAME"), ("qty", "QTY"),
        ("room", "ROOM"), ("email", "EMAIL"), ("check_in", "CHECK IN"),
        ("check_out", "CHECK OUT"), ("nights", "NIGHTS"),
        ("res_number", "RESERVATION"), ("phone", "PHONE"), ("info", "INFORMATION"),
        ("ird", "IRD"), ("hsk", "HSK"), ("rate", "RATE"), ("trans", "TRANSPORTATION"),
    ]

    # DEFENSA: garantizar que TODAS las columnas que usa la exportación existan.
    # Si falta alguna (p. ej. "info" renombrada/borrada en Supabase o caché viejo),
    # se crea vacía en lugar de lanzar KeyError.
    df = df.copy()
    for key, _ in export_columns:
        if key not in df.columns:
            df[key] = ""

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Arrivals"

    # Paleta tomada de la plantilla Excel de referencia:
    # categorías crema, encabezados turquesa y filas de datos gris muy claro.
    fill_section = PatternFill("solid", fgColor="FCD5B4")
    fill_header = PatternFill("solid", fgColor="4BACC6")
    fill_data = PatternFill("solid", fgColor="F4F7F9")
    section_font = Font(name="Calibri", size=10, bold=True, color="000000")
    header_font = Font(name="Calibri", size=10, bold=True, color="000000")
    black_font = Font(name="Calibri", size=10, color="000000")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    border = Border(*(Side(style="thin", color="D6DEE4") for _ in range(4)))

    groups = [
        ("CUMPLEAÑOS", ("BIRTHDAY", "CUMPLE", "BDAY")),
        ("VIP", ("VIP",)),
        ("HONEYMOON", ("HONEYMOON", "LUNA DE MIEL")),
        ("ANNIVERSARY", ("ANNIVERSARY", "ANIVERSARIO")),
        ("BABYMOON", ("BABYMOON",)),
        ("TEAM MEMBER", ("TEAM MEMBER", "STAFF", "EMPLOYEE")),
        ("GENERAL", ()),
    ]

    remaining = df.copy()
    row_number = 1
    for title, keywords in groups:
        if keywords:
            if remaining.empty:
                break
            mask = remaining["info"].fillna("").astype(str).str.upper().apply(
                lambda value: any(keyword in value for keyword in keywords)
            )
            rows = remaining[mask]
            remaining = remaining[~mask]
        else:
            rows = remaining

        if rows.empty:
            continue

        sheet.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=len(export_columns))
        cell = sheet.cell(row=row_number, column=1, value=title)
        cell.fill, cell.font, cell.alignment = fill_section, section_font, center
        sheet.row_dimensions[row_number].height = 24
        row_number += 1

        for column_index, (_, heading) in enumerate(export_columns, 1):
            cell = sheet.cell(row=row_number, column=column_index, value=heading)
            cell.fill, cell.font, cell.alignment, cell.border = fill_header, header_font, center, border
        sheet.row_dimensions[row_number].height = 22
        row_number += 1

        for _, data in rows.iterrows():
            for column_index, (key, _) in enumerate(export_columns, 1):
                value = data.get(key, "")
                if pd.isna(value):
                    value = ""
                cell = sheet.cell(row=row_number, column=column_index, value=value)
                cell.fill, cell.font, cell.alignment, cell.border = fill_data, black_font, left, border
            row_number += 1
        row_number += 1

    widths = [11, 24, 7, 10, 28, 17, 17, 9, 17, 18, 28, 18, 18, 10, 22]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + index)].width = width
    sheet.freeze_panes = "A3"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output

def exportar_reporte_excel(data: dict[str, pd.DataFrame], report_date: datetime) -> BytesIO:
    from openpyxl.styles import Alignment, Font, PatternFill

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # Hoja Resumen
        overview_data = []
        overview_data.append([f"REPORTE DE OCUPACIÓN — {report_date.strftime('%B %d, %Y').upper()}", "", "", ""])
        overview_data.append([])
        overview_data.append(["Métrica", "Reservas", "VIPs", "Habitaciones"])

        for title, frame in data.items():
            vip_count = int(frame["info"].fillna("").astype(str).str.upper().str.contains("VIP").sum())
            rooms_list = frame["room"].dropna().astype(str).replace("", pd.NA).dropna().tolist()
            rooms = ", ".join(rooms_list) if rooms_list else "—"
            overview_data.append([title, len(frame), vip_count, rooms])

        df_overview = pd.DataFrame(overview_data)
        df_overview.to_excel(writer, sheet_name="Resumen", index=False, header=False)

        # Estilizar Resumen
        ws = writer.sheets["Resumen"]
        cyan_fill = PatternFill("solid", fgColor="00B0F0")
        dark_fill = PatternFill("solid", fgColor="123047")
        white_font = Font(color="FFFFFF", bold=True)

        ws.merge_cells("A1:D1")
        ws["A1"].fill = cyan_fill
        ws["A1"].font = Font(color="FFFFFF", bold=True, size=14)
        ws["A1"].alignment = Alignment(horizontal="center")

        for cell in ws[3]:
            cell.fill = dark_fill
            cell.font = white_font

        for col, width in zip(("A", "B", "C", "D"), (30, 12, 12, 55)):
            ws.column_dimensions[col].width = width

        # Hojas individuales
        for title, frame in data.items():
            sheet_name = title[:31]
            visible = frame[[column for column in DISPLAY_COLUMNS if column in frame.columns]].copy()
            visible.to_excel(writer, sheet_name=sheet_name, index=False)

            ws = writer.sheets[sheet_name]
            for cell in ws[1]:
                cell.fill = dark_fill
                cell.font = white_font
            ws.freeze_panes = "A2"

    output.seek(0)
    return output


WALDORF_LOGO_FILENAMES = (
    "Waldorf Logo.png", "Waldorf_Logo.png", "Waldorf logo.png",
    "waldorf logo.png", "waldorf_logo.png", "WaldorfLogo.png",
)


@st.cache_data(show_spinner=False)
def _waldorf_logo_b64() -> str | None:
    """Devuelve el logo dorado de Waldorf Astoria (base64) si esta junto a la app."""
    base = os.path.dirname(os.path.abspath(__file__))
    for name in WALDORF_LOGO_FILENAMES:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                return base64.b64encode(fh.read()).decode("utf-8")
    return None


WALDORF_MINI_LOGO_FILENAMES = (
    "Waldorf Logo Mini.png", "Waldorf_Logo_Mini.png", "waldorf logo mini.png", "WaldorfLogoMini.png",
)


@st.cache_data(show_spinner=False)
def _waldorf_mini_logo_b64() -> str | None:
    """Logo Waldorf Mini (base64) para el centro del Reporte de Ocupación, si esta junto a la app."""
    base = os.path.dirname(os.path.abspath(__file__))
    for name in WALDORF_MINI_LOGO_FILENAMES:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            with open(path, "rb") as fh:
                return base64.b64encode(fh.read()).decode("utf-8")
    return None


NEON_PILL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
.st-key-header_arrivals_btn button, .st-key-header_reminders_btn button, .st-key-header_qrcode_btn button,
.st-key-btn_vip_candidates button, .st-key-btn_guests_directory button, .st-key-btn_pending button, .st-key-btn_occ_summary button, .st-key-btn_tools_pop button,
.neon-pill {
    display:flex !important; align-items:center !important; justify-content:center !important;
    width:fit-content !important; max-width:100%; box-sizing:border-box; min-height:46px; padding:0 22px !important; margin:0 auto !important;
    border-radius:999px !important; border:2px solid var(--c) !important;
    background: linear-gradient(90deg, #02101f 0%, #061d38 55%, #02101f 100%) !important;
    color:#f0faff !important; text-decoration:none !important;
    font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:11px !important;
    letter-spacing:1px !important; text-transform:uppercase !important; white-space:nowrap !important; overflow:hidden !important;
    text-shadow: 0 0 3px color-mix(in srgb, var(--c) 70%, transparent) !important;
    box-shadow: 0 0 3px var(--c), 0 0 9px color-mix(in srgb, var(--c) 30%, transparent), inset 0 0 8px color-mix(in srgb, var(--c) 18%, transparent) !important;
    transition: box-shadow .2s ease !important;
}
.st-key-header_arrivals_btn button:hover, .st-key-header_reminders_btn button:hover, .st-key-header_qrcode_btn button:hover,
.st-key-btn_vip_candidates button:hover, .st-key-btn_guests_directory button:hover, .st-key-btn_pending button:hover, .st-key-btn_occ_summary button:hover, .st-key-btn_tools_pop button:hover,
.neon-pill:hover {
    box-shadow: 0 0 4px var(--c), 0 0 14px color-mix(in srgb, var(--c) 40%, transparent), inset 0 0 10px color-mix(in srgb, var(--c) 25%, transparent) !important;
    transform:none !important; filter:none !important; color:#ffffff !important;
}
</style>
"""


MENU_FMT_CSS = """
<style>
html body .st-key-btn_header_arrivals button, html body .st-key-btn_header_reminders button, html body .st-key-btn_header_qrcode button,
html body .st-key-btn_vip_candidates button, html body .st-key-btn_guests_directory button, html body .st-key-btn_pending button, html body .st-key-btn_occ_summary button, html body .st-key-btn_tools_pop button,
html body .st-key-bulk_all button, html body .st-key-bulk_none button,
html body a.neon-pill, html body a.app-link {
    position:relative !important; overflow:visible !important;
    display:flex !important; align-items:center !important; justify-content:flex-start !important;
    width:fit-content !important; max-width:100% !important; min-width:0 !important; box-sizing:border-box !important;
    height:46px !important; min-height:46px !important; padding:0 26px 0 66px !important; margin:0 !important;
    border:2px solid var(--c, #1e9bff) !important; border-radius:999px !important;
    font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:12px !important;
    letter-spacing:1.5px !important; text-transform:uppercase !important; text-decoration:none !important;
    white-space:nowrap !important; text-align:left !important;
}
html body .st-key-btn_header_arrivals button { --c:#1e9bff; --ico:'📅'; }
html body .st-key-btn_header_reminders button { --ico:'🔔'; }
html body .st-key-btn_header_qrcode button { --c:#1e9bff; --ico:'🔗'; }
html body .st-key-btn_vip_candidates button { --c:#1e9bff; --ico:'🌟'; }
html body .st-key-btn_guests_directory button { --c:#1e9bff; --ico:'👥'; }
html body .st-key-btn_pending button { --ico:'📌'; }
html body .st-key-btn_occ_summary button { --c:#1e9bff; --ico:'📊'; }
html body .st-key-btn_tools_pop button { --c:#1e9bff; --ico:'🛠'; }
html body .st-key-bulk_all button { --c:#3b82f6; --ico:'✔'; }
html body .st-key-bulk_none button { --c:#3b82f6; --ico:'✖'; }
html body .st-key-bulk_row [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; gap:8px !important; align-items:center !important; }
html body .st-key-bulk_row [data-testid="stColumn"] { width:auto !important; flex:0 0 auto !important; min-width:0 !important; }
html body .st-key-bulk_row button { padding:0 10px 0 54px !important; font-size:9px !important; letter-spacing:.5px !important; }
html body .st-key-btn_header_arrivals button > div, html body .st-key-btn_header_arrivals button p,
html body .st-key-btn_header_reminders button > div, html body .st-key-btn_header_reminders button p,
html body .st-key-btn_header_qrcode button > div, html body .st-key-btn_header_qrcode button p,
html body .st-key-btn_vip_candidates button > div, html body .st-key-btn_vip_candidates button p,
html body .st-key-btn_guests_directory button > div, html body .st-key-btn_guests_directory button p,
html body .st-key-btn_pending button > div, html body .st-key-btn_pending button p, html body .st-key-btn_occ_summary button p, html body .st-key-btn_tools_pop button p,
html body .st-key-bulk_all button > div, html body .st-key-bulk_all button p,
html body .st-key-bulk_none button > div, html body .st-key-bulk_none button p {
    justify-content:flex-start !important; text-align:left !important; width:auto !important; margin:0 !important;
    color:inherit !important; font-family:inherit !important; font-weight:inherit !important; letter-spacing:inherit !important;
}
html body .st-key-btn_header_arrivals button::before, html body .st-key-btn_header_reminders button::before,
html body .st-key-btn_header_qrcode button::before, html body .st-key-btn_vip_candidates button::before,
html body .st-key-btn_guests_directory button::before, html body .st-key-btn_pending button::before, html body .st-key-btn_occ_summary button::before, html body .st-key-btn_tools_pop button::before,
html body .st-key-bulk_all button::before, html body .st-key-bulk_none button::before,
html body a.neon-pill::before, html body a.app-link::before {
    content:var(--ico,'•') !important; position:absolute !important; left:4px !important; top:50% !important; transform:translateY(-50%) !important;
    width:36px !important; height:36px !important; box-sizing:border-box !important; border-radius:50% !important;
    border:2px solid var(--c) !important; display:flex !important; align-items:center !important; justify-content:center !important;
    background:radial-gradient(circle, color-mix(in srgb, var(--c) 30%, #000) 0%, #05080f 85%) !important;
    box-shadow:0 0 6px var(--c), inset 0 0 8px color-mix(in srgb, var(--c) 45%, transparent) !important;
    color:#ffffff !important; font-size:15px !important; line-height:1 !important; text-shadow:0 0 6px var(--c) !important;
    font-family:'Segoe UI Emoji','Noto Color Emoji',sans-serif !important; letter-spacing:0 !important; text-transform:none !important;
}
html body .st-key-btn_header_arrivals button::after, html body .st-key-btn_header_reminders button::after,
html body .st-key-btn_header_qrcode button::after, html body .st-key-btn_vip_candidates button::after,
html body .st-key-btn_guests_directory button::after, html body .st-key-btn_pending button::after, html body .st-key-btn_occ_summary button::after, html body .st-key-btn_tools_pop button::after,
html body .st-key-bulk_all button::after, html body .st-key-bulk_none button::after,
html body a.neon-pill::after, html body a.app-link::after {
    content:'' !important; position:absolute !important; left:50px !important; top:50% !important; transform:translateY(-50%) !important;
    width:2px !important; height:28px !important; background:linear-gradient(var(--c), color-mix(in srgb, var(--c) 50%, #fff)) !important;
    box-shadow:0 0 6px var(--c) !important;
}
html body .st-key-btn_header_arrivals button:hover, html body .st-key-btn_header_reminders button:hover,
html body .st-key-btn_header_qrcode button:hover, html body .st-key-btn_vip_candidates button:hover,
html body .st-key-btn_guests_directory button:hover, html body .st-key-btn_pending button:hover, html body .st-key-btn_occ_summary button:hover, html body .st-key-btn_tools_pop button:hover,
html body .st-key-bulk_all button:hover, html body .st-key-bulk_none button:hover,
html body a.neon-pill:hover, html body a.app-link:hover {
    filter:brightness(1.15) !important; color:#ffffff !important;
}
</style>
"""


TOP_NAV_ITEMS = [
    ("Home", "home", "#d4af37", True),
    ("OPERACIONES", "gear", "#00e5ff", False),
    ("HERRAMIENTAS", "tool", "#b388ff", False),
    ("CONCIERGE SERVICES", "bell", "#7cf7c4", False),
    ("QUICK ACCESS", "bolt", "#d4af37", False),
    ("BOX FILES", "folder", "#ffb74d", False),
    ("DIRECTORIO", "contact", "#b388ff", False),
    ("ABOUT", "help", "#7cf7c4", False),
]

TOP_NAV_CSS = """
<style>
.tn-wrap { display:flex; flex-wrap:wrap; gap:8px; align-items:center; justify-content:center; width:100%; margin:6px 0 14px 0; }
.tn-pill { display:flex; align-items:center; gap:8px; height:42px; padding:0 14px 0 5px;
  border-radius:999px; border:1.5px solid var(--tn-c); background:rgba(0,0,0,.85);
  color:var(--tn-c); font:700 10.5px 'Orbitron','Segoe UI',Arial,sans-serif; letter-spacing:.6px;
  text-transform:uppercase; white-space:nowrap; box-shadow:0 0 10px color-mix(in srgb,var(--tn-c) 35%,transparent); }
.tn-ic { width:32px; height:32px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  border:1.5px solid var(--tn-c); flex:0 0 32px; }
.tn-ic svg { width:18px; height:18px; stroke:var(--tn-c); fill:none; stroke-width:2; stroke-linecap:round; stroke-linejoin:round; }
.tn-div { width:1.5px; height:24px; background:var(--tn-c); opacity:.7; }
.tn-pill { text-decoration:none !important; cursor:pointer; }
a.tn-pill:hover { filter:brightness(1.25); }
.tn-pill.tn-on { background:var(--tn-c); color:#000; }
.tn-pill.tn-on .tn-ic { border-color:#000; background:rgba(0,0,0,.12); }
.tn-pill.tn-on .tn-ic svg { stroke:#000; }
.tn-pill.tn-on .tn-div { background:#000; }
@media (max-width:768px){ .tn-wrap{ gap:8px; } .tn-pill{ height:40px; font-size:10px; padding:0 12px 0 5px; } .tn-ic{ width:30px; height:30px; flex-basis:30px; } }
@media (min-width:769px){
  div[data-testid="stElementContainer"]:has(.tn-wrap) { position:sticky; top:0; z-index:1000; background:#000; padding:0 0 14px 0; height:auto !important; min-height:0 !important; overflow:visible !important; }
  div[data-testid="stElementContainer"]:has(.tn-wrap) .tn-wrap { margin:0; padding-bottom:30px; background:#000; }
}
</style>
"""

# Popups de la barra superior: el overlay empieza justo debajo de la barra para no tapar los iconos.
TOP_POPUP_OFFSET_CSS = """
<style>
div[data-testid="stDialog"] { top:80px !important; height:calc(100vh - 80px) !important; padding-top:0 !important; }
@media (max-width:768px){ div[data-testid="stDialog"] { top:276px !important; height:calc(100vh - 276px) !important; } }
</style>
"""

_TN_ICONS = {
    "home": '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "users": '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6"/><path d="M16 4a4 4 0 010 8"/>',
    "chart": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "tool": '<path d="M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.5 2.5-2.5-.5-.5-2.5z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 115 .5c0 1.5-2.5 2-2.5 3.5M12 17h.01"/>',
    "bell": '<path d="M6 8a6 6 0 0112 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10.3 21a1.9 1.9 0 003.4 0"/>',
    "bolt": '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>',
    "folder": '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
    "contact": '<rect x="2" y="4" width="20" height="16" rx="2"/><circle cx="9" cy="10" r="2.5"/><path d="M5 17c.5-2 2-3 4-3s3.5 1 4 3M15 9h4M15 13h4"/>',
    "power": '<path d="M12 2v10"/><path d="M6.4 6.4a8 8 0 1011.2 0"/>',
}


def render_top_nav() -> None:
    """Barra superior. HOME limpia filtros (igual que LIMPIAR FILTROS); OPERACIONES abre su popup."""
    links = {
        "Home": url_with(fecha_date="", checkout_filtro="", skip_splash="1"),
        "OPERACIONES": url_with(top="operaciones", skip_splash="1"),
        "HERRAMIENTAS": url_with(top="herramientas", skip_splash="1"),
        "CONCIERGE SERVICES": url_with(top="concierge", skip_splash="1"),
        "QUICK ACCESS": url_with(top="quick", skip_splash="1"),
        "DIRECTORIO": url_with(top="directorio", skip_splash="1"),
        "ABOUT": url_with(top="about", skip_splash="1"),
        "BOX FILES": BOX_FOLDER_URL,
    }
    parts = [TOP_NAV_CSS, '<div class="tn-wrap">']
    for label, icon, color, active in TOP_NAV_ITEMS:
        cls = "tn-pill tn-on" if active else "tn-pill"
        href = links.get(label)
        if href:
            tgt = "_blank" if label == "BOX FILES" else "_self"
            rel = ' rel="noopener noreferrer"' if tgt == "_blank" else ""
            open_tag = f'<a class="{cls}" style="--tn-c:{color}" href="{html.escape(href, quote=True)}" target="{tgt}"{rel}>'
            close_tag = "</a>"
        else:
            open_tag = f'<div class="{cls}" style="--tn-c:{color}">'
            close_tag = "</div>"
        parts.append(
            open_tag
            + f'<span class="tn-ic"><svg viewBox="0 0 24 24">{_TN_ICONS[icon]}</svg></span>'
            + f'<span class="tn-div"></span><span>{label}</span>'
            + close_tag
        )
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def _main_spin_logo_b64() -> str | None:
    """Logo Waldorf Mini reducido (base64) para el giro en la pantalla principal."""
    import io
    from PIL import Image
    base = os.path.dirname(os.path.abspath(__file__))
    for name in WALDORF_MINI_LOGO_FILENAMES:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            im = Image.open(path).convert("RGBA")
            im.thumbnail((220, 220))
            buf = io.BytesIO()
            im.save(buf, "PNG", optimize=True)
            return base64.b64encode(buf.getvalue()).decode("utf-8")
    return None


def render_main_spin_logo() -> None:
    """Un solo logo Waldorf Mini dando vueltas (fijo, sin interactuar). Oculto en celular."""
    _b64 = _main_spin_logo_b64()
    if not _b64:
        return
    st.markdown(
        """
        <style>
        @keyframes mainLogoSpin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
        @keyframes mainLogoPath { 0%, 100% { transform: translateY(calc(100vh - 120px)); } 40%, 60% { transform: translateY(0); } }
        .main-spin-track {
            position: fixed; left: 0; right: 0; margin: 0 auto; top: 70px; width: 56px; height: 0;
            z-index: 1; pointer-events: none;
            animation: mainLogoPath 20s ease-in-out infinite; will-change: transform;
        }
        .main-spin-logo {
            width: 100%; aspect-ratio: 584 / 427; opacity: .9;
            background: url("data:image/png;base64,__B64__") center / contain no-repeat;
            animation: mainLogoSpin 8s linear infinite; will-change: transform;
        }
        @media (max-width: 768px) { .main-spin-track { display: none !important; } }
        @media (min-width: 769px) and (max-width: 1200px) { .main-spin-track { top: 150px; } }
        @media (min-width: 1201px) { .main-spin-track { top: 96px; width: 40px; } }
        </style>
        <div class="main-spin-track"><div class="main-spin-logo"></div></div>
        """.replace("__B64__", _b64),
        unsafe_allow_html=True,
    )


GLASS_CSS = """
<style>
div[class*="st-key-glass_btn"] { width:fit-content !important; margin:14px 0 14px 2px !important; }
div[class*="st-key-glass_btn"] button {
  width:34px !important; height:34px !important; min-height:34px !important; padding:0 !important;
  border-radius:50% !important; background:transparent !important; border:0 !important; box-shadow:none !important;
  display:flex !important; align-items:center !important; justify-content:center !important;
  transition:transform .2s, filter .2s !important; outline:none !important;
  filter:drop-shadow(0 0 4px rgba(212,175,55,.6)) !important;
}
div[class*="st-key-glass_btn"] button p { font-size:0 !important; margin:0 !important; }
div[class*="st-key-glass_btn"] button::before {
  content:""; width:34px; height:34px; display:block;
  background:url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='%23f5e6b0'/><stop offset='.5' stop-color='%23d4af37'/><stop offset='1' stop-color='%238a6f22'/></linearGradient></defs><circle cx='50' cy='50' r='44' fill='none' stroke='url(%23g)' stroke-width='8'/><rect x='28' y='32' width='44' height='7' fill='url(%23g)'/><rect x='28' y='46.5' width='44' height='7' fill='url(%23g)'/><rect x='28' y='61' width='44' height='7' fill='url(%23g)'/></svg>") center / 100% 100% no-repeat;
}
div[class*="st-key-glass_btn"] button:hover { transform:scale(1.12) !important; filter:drop-shadow(0 0 8px #f3e3a1) drop-shadow(0 0 3px #d4af37) !important; background:transparent !important; }
div[class*="st-key-glass_backdrop"] { position:static !important; }
div[class*="st-key-glass_backdrop"] button {
  position:fixed !important; inset:0 !important; width:100vw !important; height:100vh !important;
  min-height:0 !important; opacity:0 !important; z-index:9999 !important; background:transparent !important;
  border:0 !important; border-radius:0 !important; padding:0 !important; box-shadow:none !important;
}
div[class*="st-key-glass_panel"] {
  position:fixed !important; top:170px !important; left:14px !important; width:330px !important;
  height:calc(100vh - 190px) !important; z-index:10000 !important; box-sizing:border-box !important;
  padding:18px 16px !important; border-radius:22px !important; overflow-y:auto !important;
  background:url("__GLASS_BG__") center / cover no-repeat !important;
  backdrop-filter:blur(30px) !important; -webkit-backdrop-filter:blur(30px) !important;
  border:1px solid rgba(255,255,255,.3) !important; box-shadow:0 8px 24px rgba(0,0,0,.35) !important;
}
.gp-title { color:#e9f3ff; font:700 18px 'Segoe UI',Arial,sans-serif; letter-spacing:.5px; margin:4px 0 14px 8px; }
.gp-item { display:flex; align-items:center; gap:14px; padding:10px 12px; border-radius:14px; color:#e9f3ff; font:600 14px 'Segoe UI',Arial,sans-serif; }
.gp-item:hover { background:rgba(255,255,255,.12); }
.gp-item svg { width:20px; height:20px; flex:0 0 20px; fill:none; stroke:#e9f3ff; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; display:block; }
.gp-sep { height:1px; background:rgba(255,255,255,.25); margin:8px 4px; }
div[class*="st-key-glass_guest_toggle"] { margin:0 0 2px 0 !important; }
div[class*="st-key-glass_guest_toggle"] button {
  position:relative !important; width:100% !important; height:auto !important; min-height:0 !important;
  justify-content:flex-start !important; text-align:left !important; padding:9px 12px 9px 44px !important;
  background:transparent !important; border:0 !important; border-radius:14px !important; box-shadow:none !important;
  outline:none !important; color:#e9f3ff !important;
}
div[class*="st-key-glass_guest_toggle"] button > div { justify-content:flex-start !important; width:100% !important; text-align:left !important; }
div[class*="st-key-glass_guest_toggle"] button p { margin:0 !important; font:700 15px 'Segoe UI',Arial,sans-serif !important; color:#e9f3ff !important; text-align:left !important; }
div[class*="st-key-glass_guest_toggle"] button:hover { background:rgba(255,255,255,.12) !important; border:0 !important; }
div[class*="st-key-glass_guest_toggle"] button:focus, div[class*="st-key-glass_guest_toggle"] button:active { box-shadow:none !important; }
div[class*="st-key-glass_guest_toggle"] button::before {
  content:""; position:absolute; left:14px; top:50%; transform:translateY(-50%); width:20px; height:20px;
  background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23e9f3ff' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='9' cy='8' r='3.5'/%3E%3Cpath d='M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6'/%3E%3Ccircle cx='17' cy='9' r='2.6'/%3E%3Cpath d='M16 14.2c3 .1 5.5 1.9 5.5 5.3'/%3E%3C/svg%3E") center / contain no-repeat;
}
div[class*="st-key-glass_act_"] { margin:0 0 2px 10px !important; }
div[class*="st-key-glass_act_"] button {
  position:relative !important; width:100% !important; height:auto !important; min-height:0 !important;
  justify-content:flex-start !important; text-align:left !important; padding:9px 12px 9px 44px !important;
  background:transparent !important; border:0 !important; border-radius:14px !important; box-shadow:none !important;
  color:#e9f3ff !important; font:600 14px 'Segoe UI',Arial,sans-serif !important; outline:none !important;
}
div[class*="st-key-glass_act_"] button > div { justify-content:flex-start !important; width:100% !important; text-align:left !important; }
div[class*="st-key-glass_act_"] button p { margin:0 !important; font:600 14px 'Segoe UI',Arial,sans-serif !important; color:#e9f3ff !important; text-align:left !important; }
div[class*="st-key-glass_act_"] button:hover { background:rgba(255,255,255,.12) !important; border:0 !important; }
div[class*="st-key-glass_act_"] button:focus, div[class*="st-key-glass_act_"] button:active { box-shadow:none !important; }
div[class*="st-key-glass_act_"] button::before {
  content:""; position:absolute; left:14px; top:50%; transform:translateY(-50%); width:20px; height:20px;
  background:center / contain no-repeat;
}
</style>
"""

GLASS_CSS = GLASS_CSS.replace("__GLASS_BG__", GLASS_BG_URL)


# Fondo bg.avif en TODOS los popups (st.dialog). Selectores con mas peso que los
# overrides de fondo de cada popup (menu, occ, notas) para que el fondo gane.
POPUP_BG_CSS = """
<style>
html body div[data-testid="stDialog"] > div:first-child:not(#_pop_bg_x) {
    background: url("__GLASS_BG__") center / cover no-repeat !important;
}
html body div[data-testid="stDialog"]:has(.notas-root) > div:first-child:not(#_pop_bg_x) {
    background: url("__GLASS_BG__") center / cover no-repeat !important;
}
html body .st-key-menu_back:not(#_pop_bg_x) {
    background: url("__GLASS_BG__") center / cover no-repeat !important;
}
html body .st-key-card_arrivals_back:not(#_pop_bg_x), html body .st-key-card_reminders_back:not(#_pop_bg_x), html body .st-key-card_qrcode_back:not(#_pop_bg_x) {
    background: url("__GLASS_BG__") center / cover no-repeat !important;
}
</style>
""".replace("__GLASS_BG__", GLASS_BG_URL)
st.markdown(POPUP_BG_CSS, unsafe_allow_html=True)

# Fondo bg.avif detras de TODA la app (en vez del negro)
APP_BG_CSS = """
<style>
/* Fondo negro original en toda la app */
html { background:#000 !important; }
html body, html body .stApp, html body [data-testid="stApp"], html body [data-testid="stAppViewContainer"], html body [data-testid="stMain"],
html body [data-testid="stMainBlockContainer"], html body .main, html body .block-container, html body [data-testid="stHeader"] {
  background: transparent !important;
}
/* bg.avif solo hasta la linea roja (530px); debajo queda negro */
html::before {
  content:""; position:fixed; top:0; left:0; width:100vw; height:530px; z-index:-1; pointer-events:none;
  background: url("__GLASS_BG__") center / cover no-repeat;
}
</style>
""".replace("__GLASS_BG__", GLASS_BG_URL)
st.markdown(APP_BG_CSS, unsafe_allow_html=True)


def _glass_icon_uri(path: str) -> str:
    return ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' "
            "stroke='%23e9f3ff' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E"
            "%3Cpath d='" + path + "'/%3E%3C/svg%3E")




GUESTS_ICON_SVG = '<svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><circle cx="17" cy="9" r="2.6"/><path d="M16 14.2c3 .1 5.5 1.9 5.5 5.3"/></svg>'

GLASS_ACTIONS = [
    ("nueva", "NUEVA", "open_nueva", "M12 5v14M5 12h14"),
    ("importar", "IMPORTAR", "open_importar", "M12 19V5M6 11l6-6 6 6"),
    ("exportar", "EXPORTAR", "open_exportar", "M12 5v14M6 13l6 6 6-6"),
    ("reporte", "REPORTE", "open_reporte", "M4 20V10M10 20V4M16 20v-8M22 20H2"),
    ("agenda", "AGENDA", "open_agenda", "M3 5h18v16H3zM3 10h18M8 3v4M16 3v4"),
    ("pdinning", "P. DINNING", "open_pdinning", "M7 3v7a2 2 0 0 0 4 0V3M9 10v11M17 21V3c-2 1-3 3-3 6h3"),
    ("checkin", "CHECK-IN DEL DÍA", "open_checkin_dia", "M5 12l5 5L20 7"),
    ("recognition", "RECOGNITION", "open_recognition", "M12 3l2.6 5.3 5.9.9-4.2 4.1 1 5.8L12 16.5 6.7 19.1l1-5.8-4.2-4.1 5.9-.9z"),
]

GLASS_CSS = GLASS_CSS.replace(
    "</style>",
    "".join(
        'div[class*="st-key-glass_act_' + k + '"] button::before { background-image:url("' + _glass_icon_uri(p) + '"); }\n'
        for k, _lbl, _flag, p in GLASS_ACTIONS
    ) + "</style>",
)

GLASS_BOX_LINK_HTML = (
    '<a class="gp-item" href="' + BOX_FOLDER_URL + '" target="_blank" rel="noopener noreferrer" '
    'style="margin-left:10px;text-decoration:none;color:#e9f3ff;font:600 14px \'Segoe UI\',Arial,sans-serif;">'
    '<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/></svg>'
    '<span>BOX FILES</span></a>'
)

GLASS_TOOLS_CSS = """
<style>
div[class*="st-key-glass_tools_toggle"] { margin:0 0 2px 0 !important; }
div[class*="st-key-glass_tools_toggle"] button { background:transparent !important; border:0 !important; box-shadow:none !important; min-height:40px !important; padding:8px 12px !important; border-radius:14px !important; }
div[class*="st-key-glass_tools_toggle"] button > div { justify-content:flex-start !important; width:100% !important; text-align:left !important; }
div[class*="st-key-glass_tools_toggle"] button p { margin:0 !important; font:700 15px 'Segoe UI',Arial,sans-serif !important; color:#e9f3ff !important; text-align:left !important; }
div[class*="st-key-glass_tools_toggle"] button:hover { background:rgba(255,255,255,.12) !important; }
div[class*="st-key-glass_tools_toggle"] button::before {
  content:""; display:inline-block; width:20px; height:20px; flex:0 0 20px; margin-right:14px; vertical-align:middle;
  background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23e9f3ff' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.5 2.5-2.5-.5-.5-2.5z'/%3E%3C/svg%3E") center / contain no-repeat;
}
</style>
"""

_QA_LINK_DICT = {name: url for name, url, _c in QUICK_LINKS}
GLASS_QA_NAMES = ["ALICE", "OPEN TABLE", "OUTLOOK-RES", "LA CERNIA", "OUTLOOK-FW", "RELAXURY", "NO LIMIT", "OUTLOOK-PC"]
GLASS_QA_LINKS_HTML = "".join(
    '<a class="gp-item" href="' + html.escape(_QA_LINK_DICT[_n], quote=True) + '" target="_blank" rel="noopener noreferrer" '
    'style="margin-left:10px;text-decoration:none;color:#e9f3ff;font:600 14px \'Segoe UI\',Arial,sans-serif;">'
    '<svg viewBox="0 0 24 24"><path d="M10 13a5 5 0 007.5.5l3-3a5 5 0 00-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 00-7.5-.5l-3 3a5 5 0 007 7l1.7-1.7"/></svg>'
    '<span>' + html.escape(_n) + '</span></a>'
    for _n in GLASS_QA_NAMES
)

GLASS_QA_CSS = """
<style>
div[class*="st-key-glass_qa_toggle"] { margin:0 0 2px 0 !important; }
div[class*="st-key-glass_qa_toggle"] button { background:transparent !important; border:0 !important; box-shadow:none !important; min-height:40px !important; padding:8px 12px !important; border-radius:14px !important; }
div[class*="st-key-glass_qa_toggle"] button > div { justify-content:flex-start !important; width:100% !important; text-align:left !important; }
div[class*="st-key-glass_qa_toggle"] button p { margin:0 !important; font:700 15px 'Segoe UI',Arial,sans-serif !important; color:#e9f3ff !important; text-align:left !important; }
div[class*="st-key-glass_qa_toggle"] button:hover { background:rgba(255,255,255,.12) !important; }
div[class*="st-key-glass_qa_toggle"] button::before {
  content:""; display:inline-block; width:20px; height:20px; flex:0 0 20px; margin-right:14px; vertical-align:middle;
  background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23e9f3ff' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M13 2L3 14h9l-1 8 10-12h-9l1-8z'/%3E%3C/svg%3E") center / contain no-repeat;
}
</style>
"""

GLASS_PANEL_TOP_HTML = """
<div class="gp-title">User Panel</div>
"""

GLASS_PANEL_BOTTOM_HTML = """
<div class="gp-item"><svg viewBox="0 0 24 24"><path d="M4 5h16v11H8l-4 4z"/></svg><span>Message</span></div>
<div class="gp-item"><svg viewBox="0 0 24 24"><path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/></svg><span>Notifications</span></div>
<div class="gp-sep"></div>
<div class="gp-item"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8" stroke-dasharray="3 3"/></svg><span>Settings</span></div>
<div class="gp-sep"></div>
<a class="gp-item" href="./" target="_self" title="Cerrar sesión" style="text-decoration:none;"><svg viewBox="0 0 24 24"><path d="M9 21H5V3h4M16 17l5-5-5-5M21 12H9"/></svg><span>Logout</span></a>
"""


def _toggle_glass() -> None:
    """Abre/cierra el panel User Panel bajo el logo. Estado en session_state."""
    st.session_state["glass_open"] = not st.session_state.get("glass_open", False)
    st.session_state["glass_guest_open"] = False
    st.session_state["glass_tools_open"] = False
    st.session_state["glass_qa_open"] = False


def _sess_expire() -> None:
    # Lo dispara el temporizador SESIÓN al llegar a 00:00: cierra la sesión al instante.
    st.session_state.auth_ok = False
    st.session_state.login_expired = True
    _quitar_token_auth()


def show_header() -> None:
    import streamlit.components.v1 as components

    st.markdown(
        "<style>.st-key-sess_expire_box { display:none !important; }</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="sess_expire_box"):
        st.button("sess_expire", key="sess_expire_btn", on_click=_sess_expire)

    st.markdown(MENU_FMT_CSS, unsafe_allow_html=True)

    header_left, header_center, header_right = st.columns([1.15, 1.35, 0.85])
    with header_left:
        _logo_b64 = _waldorf_logo_b64()
        _fire_b64 = _fire_gif_b64() or ''
        if _logo_b64:
            st.markdown(
                """
<style>
.wa-brand { display:flex; align-items:center; gap:26px; padding:2px 0 4px 2px; }
.wa-logo { height:80px; width:auto; display:block; filter:drop-shadow(0 0 6px rgba(212,175,55,.25)); }
.wa-div { width:2px; height:66px; flex:0 0 2px; background:linear-gradient(180deg,transparent,#d4af37 20%,#d4af37 80%,transparent); }
.wa-prod { color:#00e5ff; font:800 24px/1.15 'Segoe UI',Arial,sans-serif; letter-spacing:.3px; text-shadow:0 0 8px rgba(0,229,255,.6); white-space:nowrap; }
.wa-prod span { color:#8ca4ba; font-weight:700; }
.wa-prod .wa-fire { display:inline-block; padding-bottom:3px; color:transparent; -webkit-text-fill-color:transparent; text-shadow:none; background:url("data:image/gif;base64,""" + _fire_b64 + """") bottom center / 100% 300%; -webkit-background-clip:text; background-clip:text; }
.wa-info { position:relative; z-index:5; display:inline-flex; align-items:center; justify-content:center; width:30px; height:30px; margin-left:12px; vertical-align:middle; border-radius:50%; text-decoration:none !important; cursor:pointer; transition:transform .2s, filter .2s; filter:drop-shadow(0 0 4px rgba(212,175,55,.6)); }
.wa-info svg { width:30px; height:30px; display:block; }
.wa-info:hover { transform:scale(1.12); filter:drop-shadow(0 0 8px #f3e3a1) drop-shadow(0 0 3px #d4af37); }
</style>
<div class="wa-brand">
  <img class="wa-logo" alt="Waldorf Astoria" src="data:image/png;base64,""" + _logo_b64 + """" />
  <span class="wa-div"></span>
  <div class="wa-prod"><span class="wa-fire">Concierge Master</span> <span>v6.0</span><a class="wa-info" href="#" title="Foto Fred Wayne"><svg viewBox="0 0 100 100"><defs><linearGradient id="waGold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f5e6b0"/><stop offset=".5" stop-color="#d4af37"/><stop offset="1" stop-color="#8a6f22"/></linearGradient></defs><circle cx="50" cy="50" r="44" fill="none" stroke="url(#waGold)" stroke-width="8"/><rect x="28" y="32" width="44" height="7" fill="url(#waGold)"/><rect x="28" y="46.5" width="44" height="7" fill="url(#waGold)"/><rect x="28" y="61" width="44" height="7" fill="url(#waGold)"/></svg></a></div>
</div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                """
<div class="page-title">
  <div class="brand">
    <div class="brand-mark">WA</div>
    <div>
      <div class="brand-name">WALDORF ASTORIA</div>
      <div class="brand-place">COSTA RICA · PUNTA CACIQUE</div>
      <div class="brand-product">Concierge Master <span style="color:#6f879a">v6.0</span></div>
    </div>
  </div>
</div>
                """,
                unsafe_allow_html=True,
            )
        st.session_state.setdefault("glass_open", False)
        st.session_state.setdefault("glass_guest_open", False)
        st.session_state.setdefault("glass_tools_open", False)
        st.session_state.setdefault("glass_qa_open", False)
        st.markdown(GLASS_CSS, unsafe_allow_html=True)
        st.button("Abrir panel", key="glass_btn", on_click=_toggle_glass)
        if st.session_state["glass_open"]:
            with st.container(key="glass_backdrop"):
                st.button("Cerrar panel", key="glass_close_btn", on_click=_toggle_glass)
            with st.container(key="glass_panel"):
                st.markdown(GLASS_PANEL_TOP_HTML, unsafe_allow_html=True)
                st.markdown(GLASS_PANEL_BOTTOM_HTML, unsafe_allow_html=True)
    st.markdown(
        "<style>.st-key-wa_info_box { display:none !important; }</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="wa_info_box"):
        if st.button("Foto Fred Wayne", key="wa_info_btn"):
            st.session_state["wa_info_open"] = True
    components.html(
        """
<script>
(function () {
  var P = window.parent;
  if (!P || !P.document) return;
  var code = "(function(){var d=document;if(d.__waInfoBound)return;d.__waInfoBound=true;"
    + "d.addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a.wa-info'):null;"
    + "if(!a)return;e.preventDefault();var b=d.querySelector('.st-key-wa_info_box button');if(b)b.click();},true);})();";
  try {
    var s = P.document.createElement('script');
    s.textContent = code;
    P.document.head.appendChild(s);
    s.remove();
  } catch (err) {}
})();
</script>
        """,
        height=0,
    )
    with header_center:
        st.markdown(
            "<div style='text-align:center;color:#00e5ff;font-size:13px;font-weight:800;letter-spacing:1px;margin:0 0 4px 0;'>"
            "Made by FREDDY DIAZ | CONCIERGE</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div style='text-align:center;margin:2px 0 8px 0;line-height:1.15;font-family:\"Segoe UI\",Arial,sans-serif'>"
            "<div style='color:#f1f5f9;font-size:15px;letter-spacing:.3px'>Connection Status</div>"
            "<div style='color:#4ade80;font-size:17px;letter-spacing:1px;margin-top:2px;text-shadow:0 0 8px rgba(74,222,128,.55)'>"
            "<span style='display:inline-block;width:11px;height:11px;border-radius:50%;background:#4ade80;box-shadow:0 0 10px #4ade80;margin-right:8px;vertical-align:middle'></span>ONLINE</div></div>",
            unsafe_allow_html=True,
        )
        # Botones centrales: reemplazan el logo Fred Wayne. Abren popups de
        # "Arrivals By Date" y "Reminders" sobre el dashboard.
        st.markdown(NEON_PILL_CSS, unsafe_allow_html=True)
        st.markdown(
            """
            <style>
            .st-key-header_center_btns { display:flex; justify-content:center; align-items:center; gap:8px; }
            .st-key-header_center_btns [data-testid="stHorizontalBlock"] { justify-content:center !important; gap:10px !important; }
            .st-key-header_center_btns [data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
            .st-key-header_arrivals_btn button { --c:#1e9bff; }
            .st-key-header_reminders_btn button { --c:#1e9bff; }
            .st-key-header_qrcode_btn button { --c:#1e9bff; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        if reminders_tiene_contenido():
            st.markdown(_reminders_red_css(), unsafe_allow_html=True)
        with st.container(key="header_center_btns"):
            btn_col1, btn_col2, btn_col3 = st.columns(3)
            with btn_col1:
                with st.container(key="header_arrivals_btn"):
                    st.button(
                        "Arrivals By Date",
                        key="btn_header_arrivals",
                        use_container_width=True,
                        on_click=_toggle_card_flip,
                        args=("arrivals_flipped",),
                    )
            with btn_col2:
                with st.container(key="header_reminders_btn"):
                    _reminders_count = reminders_contar_activos()
                    _reminders_label = (
                        f"Reminders  {_reminders_count}" if _reminders_count > 0 else "Reminders"
                    )
                    st.button(
                        _reminders_label,
                        key="btn_header_reminders",
                        use_container_width=True,
                        on_click=_toggle_card_flip,
                        args=("reminders_flipped",),
                    )
            with btn_col3:
                with st.container(key="header_qrcode_btn"):
                    st.button(
                        "QR Code",
                        key="btn_header_qrcode",
                        use_container_width=True,
                        on_click=_toggle_card_flip,
                        args=("qrcode_flipped",),
                    )
    with header_right:
        st.markdown(
            """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
    .logout-wrap { display:flex; justify-content:flex-end; margin:0 0 6px 0; }
    .logout-btn {
        display:flex; align-items:center; width:150px; height:40px; box-sizing:border-box;
        border-radius:999px; text-decoration:none !important; cursor:pointer;
        background: linear-gradient(90deg, #02101f 0%, #061d38 55%, #02101f 100%);
        border: 2px solid #1e9bff;
        box-shadow: 0 0 6px #1e9bff, 0 0 18px rgba(30,155,255,.55), inset 0 0 14px rgba(30,155,255,.35);
        transition: box-shadow .2s ease;
    }
    .logout-btn:hover, html body a.logout-btn:hover {
        background: #7a0b14 !important;
        border-color: #ff2d3d !important;
        box-shadow: 0 0 10px #ff3b4a, 0 0 28px rgba(255,30,50,.85), inset 0 0 18px rgba(255,30,50,.55) !important;
    }
    .logout-btn:hover .lo-ico { border-color: #ff5a66; background: radial-gradient(circle, #5a0810 0%, #2a0306 85%); box-shadow: 0 0 8px #ff3b4a, inset 0 0 8px rgba(255,30,50,.5); }
    .logout-btn:hover .lo-sep { background: linear-gradient(#ff5a66, #b00014); box-shadow: 0 0 6px #ff3b4a; }
    .logout-btn:hover .lo-txt { text-shadow: 0 0 6px #ff7a85, 0 0 14px rgba(255,40,60,.7); }
    .logout-btn:hover .lo-arr { color: #ff7a85; text-shadow: 0 0 6px #ff3b4a; }
    .logout-btn .lo-ico {
        flex: 0 0 auto; width: 30px; height: 30px; margin-left: 3px; border-radius: 50%; box-sizing: border-box;
        border: 2px solid #39a8ff; display: flex; align-items: center; justify-content: center;
        background: radial-gradient(circle, #0b2b52 0%, #02101f 85%);
        box-shadow: 0 0 8px #1e9bff, inset 0 0 8px rgba(30,155,255,.5);
    }
    .logout-btn .lo-sep {
        flex: 0 0 auto; width: 2px; height: 22px; margin: 0 9px;
        background: linear-gradient(#00d4ff, #0066ff); box-shadow: 0 0 6px #00d4ff;
    }
    .logout-btn .lo-txt {
        flex: 1; font-family: 'Orbitron', 'Segoe UI', sans-serif; font-weight: 700; font-size: 12px;
        letter-spacing: 1.5px; color: #f0faff; text-shadow: 0 0 6px #5ec8ff, 0 0 14px rgba(0,212,255,.6);
    }
    .logout-btn .lo-arr {
        flex: 0 0 auto; margin-right: 9px; color: #5ee7ff; font-size: 15px; font-weight: 700;
        text-shadow: 0 0 6px #00d4ff;
    }
    </style>
    <div class="logout-wrap">
    <a class="logout-btn" href="./" target="_self" title="Cerrar sesión">
      <span class="lo-ico">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="filter:drop-shadow(0 0 3px #00d4ff)">
          <path d="M11 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h6"/>
          <path d="M9 12h11"/><path d="M16 8l4 4-4 4"/>
        </svg>
      </span>
      <span class="lo-sep"></span>
      <span class="lo-txt">LOGOUT</span>
      <span class="lo-arr">&raquo;</span>
    </a>
    </div>
            """,
            unsafe_allow_html=True,
        )
        components.html(
            """
<!doctype html>
<html>
<head>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
  body { margin:0; background:transparent; font-family:Segoe UI,sans-serif; text-align:right; }
  #sess-row { display:flex; justify-content:flex-end; align-items:center; gap:10px; }
  #sess-timer { font-family:'Orbitron','Courier New',monospace; font-size:14px; font-weight:700; color:#d4af37; border:1px solid rgba(212,175,55,.75); border-radius:8px; padding:4px 9px 3px 9px; text-shadow:0 0 6px rgba(212,175,55,.7); box-shadow:0 0 8px rgba(212,175,55,.35); white-space:nowrap; }
  #sess-timer .sess-label { font-size:10px; letter-spacing:1px; margin-right:6px; }
  #sess-timer.warn { color:#ff3b3b; border-color:#ff3b3b; text-shadow:0 0 6px #ff3b3b; box-shadow:0 0 8px rgba(255,59,59,.55); }
  #digital-box { display:inline-block; padding:4px 14px 3px 14px; border-radius:10px; border:2px solid #00e5ff; background:linear-gradient(180deg,#041a24,#02101a); box-shadow:0 0 10px rgba(0,229,255,.55), inset 0 0 12px rgba(0,229,255,.25); }
  #local-clock { font-family:'Orbitron','Digital-7','Courier New',monospace; color:#7ff6ff; font-size:26px; font-weight:700; line-height:1.1; letter-spacing:2px; text-shadow:0 0 6px #00e5ff, 0 0 16px rgba(0,229,255,.8); white-space:nowrap; }
  #local-ampm { font-size:12px; margin-left:4px; color:#7ff6ff; text-shadow:0 0 6px #00e5ff; }
  #local-date { color:#00e5ff; font-size:14px; font-weight:700; margin-top:5px; text-transform:capitalize; }
  #local-online { color:#00e5ff; font-size:12px; font-weight:700; margin-top:3px; letter-spacing:.3px; }
</style>
</head>
<body>
  <div id="sess-row"><div id="sess-timer" title="Tiempo hasta el cierre de sesión por inactividad"><span class="sess-label">SESIÓN</span><span id="sess-val">--:--</span></div><div id="digital-box"><span id="local-clock">--:--:--</span><span id="local-ampm"></span></div></div>
  <div id="local-date">Loading date…</div>
  <div id="local-online">Online(<span id="local-since" style="color:#ff3b3b;">Mar 1, 2026</span>): <span id="local-elapsed">…</span></div>
<script>
  const clock = document.getElementById('local-clock');
  const date = document.getElementById('local-date');
  const ampmEl = document.getElementById('local-ampm');
  const timeFormatter = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true });
  const dateFormatter = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
  const ONLINE_SINCE = new Date(2026, 2, 1);
  const SESS_REST = %%REST%%;
  const sessEnd = Date.now() + SESS_REST * 1000;
  const sessVal = document.getElementById('sess-val');
  const sessTimer = document.getElementById('sess-timer');
  let sessFired = false;
  function tickSess() {
    const l = Math.max(0, Math.round((sessEnd - Date.now()) / 1000));
    sessVal.textContent = String(Math.floor(l / 60)).padStart(2, '0') + ':' + String(l % 60).padStart(2, '0');
    sessTimer.classList.toggle('warn', l <= 300);
    if (l <= 0 && !sessFired) {
      sessFired = true;
      try {
        const b = window.parent.document.querySelector('.st-key-sess_expire_box button');
        if (b) b.click();
      } catch (e) {}
    }
  }
  tickSess();
  setInterval(tickSess, 1000);
  const elapsed = document.getElementById('local-elapsed');
  function onlineTime(from, to) {
    let y = to.getFullYear() - from.getFullYear();
    let m = to.getMonth() - from.getMonth();
    let d = to.getDate() - from.getDate();
    if (d < 0) { m -= 1; d += new Date(to.getFullYear(), to.getMonth(), 0).getDate(); }
    if (m < 0) { y -= 1; m += 12; }
    return y + ' Years, ' + m + ' Months, ' + d + ' Days';
  }
  function updateLocalClock() {
    const now = new Date();
    const partes = timeFormatter.formatToParts(now);
    clock.textContent = partes.filter(p => p.type !== 'dayPeriod').map(p => p.value).join('').trim();
    ampmEl.textContent = (partes.find(p => p.type === 'dayPeriod') || {}).value || '';
    date.textContent = dateFormatter.format(now);
    const endOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    elapsed.textContent = onlineTime(ONLINE_SINCE, endOfToday);
  }
  updateLocalClock();
  setInterval(updateLocalClock, 1000);
</script>
</body>
</html>
            """.replace("%%REST%%", str(_sesion_restante())),
            height=110,
            scrolling=False,
        )


def _menu_go(**flags) -> None:
    """Guarda la acción elegida en el menú y hace un rerun completo de la app."""
    st.session_state["main_menu_nonce"] = st.session_state.get("main_menu_nonce", 0) + 1
    st.session_state["menu_flipped"] = False
    for key, value in flags.items():
        st.session_state[key] = value
    _app_rerun()


MENU_DIALOG_CSS = """
<style>
.st-key-menu_back > div {
    background: radial-gradient(circle at 50% 0%, #0b1a2e 0%, #050812 55%, #03050a 100%) !important;
    border: 2px solid #00e5ff !important;
    border-radius: 16px !important;
    box-shadow: 0 0 8px rgba(0,229,255,.35), 0 0 20px rgba(0,229,255,.10) !important;
    padding: 18px !important;
}
.st-key-menu_back .mn-title {
    text-align: center;
    display: block;
    font: 800 20px/1.1 "Georgia", "Times New Roman", serif;
    letter-spacing: 3px;
    background: linear-gradient(90deg, #f5e6b0, #d4af37, #f5e6b0);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    margin: 4px 0 2px;
}
.st-key-menu_back .mn-sub {
    text-align: center;
    color: #8ca4ba;
    font: 600 11px "Segoe UI", sans-serif;
    letter-spacing: 1px;
    margin-bottom: 10px;
}
.st-key-menu_back .mn-bar {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    padding: 8px 14px;
    align-items: center;
    border-top: 1px solid rgba(0,229,255,.35);
    border-bottom: 1px solid rgba(0,229,255,.35);
    color: #cfe9f5;
    font: 600 11px "Segoe UI", sans-serif;
    margin-bottom: 14px;
}
.st-key-menu_back .mn-fecha {
    color: #00e5ff;
    font-weight: 800;
    letter-spacing: .6px;
    text-shadow: 0 0 8px rgba(0,229,255,.7);
}
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) {
    margin-bottom: 14px;
    animation: menu_rise .4s ease-out both;
}
.st-key-menu_back .st-key-card_mn_ops { --sc: #00e5ff; --c: #00e5ff; animation-delay: 0s; }
.st-key-menu_back .st-key-card_mn_tools { --sc: #a78bfa; --c: #a78bfa; animation-delay: .08s; }
.st-key-menu_back .st-key-card_mn_services { --sc: #4ade80; --c: #4ade80; animation-delay: .16s; }
.st-key-menu_back .st-key-card_mn_quick { --sc: #fbbf24; --c: #fbbf24; animation-delay: .24s; }
@keyframes menu_rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
.st-key-menu_back .mn-sec {
    display: inline-block;
    color: #eafaff;
    font: 800 13px "Segoe UI", sans-serif;
    letter-spacing: 1.4px;
    text-transform: uppercase;
    padding: 2px 14px 6px 4px;
    margin-bottom: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--sc) 60%, transparent);
    text-shadow: 0 0 8px var(--sc);
    width: 100%;
}
.st-key-menu_back .mn-ico { color: var(--sc); margin-right: 8px; }
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) [data-testid="stHorizontalBlock"] { flex-wrap:wrap !important; gap:8px !important; align-items:center !important; }
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) [data-testid="stColumn"] { width:auto !important; flex:0 0 auto !important; min-width:0 !important; }
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) a {
    position:relative !important; overflow:visible !important;
    display:flex !important; align-items:center !important; justify-content:flex-start !important;
    width:fit-content !important; max-width:100% !important; min-width:0 !important; box-sizing:border-box !important;
    height:44px !important; min-height:44px !important; padding:0 22px 0 58px !important; margin:0 !important;
    background:linear-gradient(90deg, #05080f 0%, color-mix(in srgb, var(--c) 14%, #05080f) 55%, #05080f 100%) !important;
    border:2px solid var(--c) !important; border-radius:999px !important;
    color:#eafaff !important; font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important;
    font-size:11px !important; letter-spacing:1.5px !important; text-transform:uppercase !important; text-decoration:none !important;
    text-align:left !important; white-space:nowrap !important;
    box-shadow:0 0 8px color-mix(in srgb, var(--c) 55%, transparent), inset 0 0 10px color-mix(in srgb, var(--c) 18%, transparent) !important;
    transition:filter .15s ease !important;
}
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button > div, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button p, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button [data-testid="stMarkdownContainer"] {
    justify-content:flex-start !important; text-align:left !important; width:auto !important; margin:0 !important;
    color:inherit !important; font-family:inherit !important; font-weight:inherit !important; letter-spacing:inherit !important;
}
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button::before, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) a::before {
    content:var(--ico,'•') !important; position:absolute !important; left:4px !important; top:50% !important; transform:translateY(-50%) !important;
    width:34px !important; height:34px !important; box-sizing:border-box !important; border-radius:50% !important;
    border:2px solid var(--c) !important; display:flex !important; align-items:center !important; justify-content:center !important;
    background:radial-gradient(circle, color-mix(in srgb, var(--c) 30%, #000) 0%, #05080f 85%) !important;
    box-shadow:0 0 6px var(--c), inset 0 0 8px color-mix(in srgb, var(--c) 45%, transparent) !important;
    color:#ffffff !important; font-size:14px !important; line-height:1 !important; text-shadow:0 0 6px var(--c) !important;
    font-family:'Segoe UI Emoji','Noto Color Emoji',sans-serif !important; letter-spacing:0 !important; text-transform:none !important;
}
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button::after, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) a::after {
    content:'' !important; position:absolute !important; left:46px !important; top:50% !important; transform:translateY(-50%) !important;
    width:2px !important; height:26px !important; background:linear-gradient(var(--c), color-mix(in srgb, var(--c) 50%, #fff)) !important;
    box-shadow:0 0 6px var(--c) !important;
}
.st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) button:hover, .st-key-menu_back :is(.st-key-card_mn_ops,.st-key-card_mn_tools,.st-key-card_mn_services,.st-key-card_mn_quick) a:hover { filter:brightness(1.2) !important; color:#ffffff !important; }
.st-key-menu_back .st-key-card_mn_nueva button { --ico:'➕'; }
.st-key-menu_back .st-key-card_mn_importar button { --ico:'⬆'; }
.st-key-menu_back .st-key-card_mn_exportar button { --ico:'⬇'; }
.st-key-menu_back .st-key-card_mn_reporte button { --ico:'📊'; }
.st-key-menu_back .st-key-card_mn_agenda button { --ico:'📅'; }
.st-key-menu_back .st-key-card_mn_bonus button { --ico:'💰'; }
.st-key-menu_back .st-key-card_mn_calculadora button { --ico:'🧮'; }
.st-key-menu_back .st-key-card_mn_almanaque button { --ico:'📆'; }
.st-key-menu_back .st-key-card_mn_fred button { --ico:'🏷️'; }
.st-key-menu_back .st-key-card_mn_directorio button { --ico:'📇'; }
.st-key-menu_back .st-key-card_open_pdinning button { --ico:'🍽️'; }
.st-key-menu_back .st-key-card_open_shared_counter button { --ico:'🔢'; }
.st-key-menu_back .st-key-card_open_checkin_dia button { --ico:'✅'; }
.st-key-menu_back .st-key-card_open_notas button { --ico:'📝'; }
.st-key-menu_back .st-key-card_open_recognition button { --ico:'🏅'; }
.st-key-menu_back .st-key-card_mn_box a { --ico:'📁'; }
.st-key-menu_back a.mn-pill { --ico:'🔗'; }
.st-key-menu_back .st-key-card_mn_box a, .st-key-menu_back .st-key-card_mn_box a p { font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:11px !important; letter-spacing:1.5px !important; color:#eafaff !important; }
@media (min-width: 640px) {
.st-key-menu_back .st-key-card_mn_quick [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; align-items:flex-start !important; }
.st-key-menu_back .st-key-card_mn_quick [data-testid="stColumn"] { width:auto !important; flex:0 1 auto !important; min-width:0 !important; }
.st-key-menu_back .st-key-card_mn_quick [data-testid="stColumn"]:nth-child(n+2) { padding-left:14px !important; }
}
@media (max-width: 639px) {
.st-key-menu_back .st-key-card_mn_quick [data-testid="stColumn"] { width:100% !important; flex:1 1 100% !important; }
}
.st-key-menu_back :is([data-testid="stElementContainer"],[data-testid="stMarkdown"],[data-testid="stMarkdownContainer"],[data-testid="stVerticalBlock"]):has(> .mn-foot),
.st-key-menu_back :is([data-testid="stElementContainer"],[data-testid="stMarkdown"],[data-testid="stMarkdownContainer"]):has(.mn-foot) {
    border: none !important; box-shadow: none !important; background: transparent !important; padding: 0 !important; outline: none !important;
}
/* Sin lineas cyan en el encabezado (arriba) ni en el recuadro de CERRAR (abajo) */
.st-key-menu_back [data-testid="stElementContainer"]:has(.mn-title),
.st-key-menu_back [data-testid="stLayoutWrapper"]:has(.st-key-menu_hide) {
    border: none !important; box-shadow: none !important; outline: none !important;
}
.st-key-menu_back .mn-foot {
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid #1a2a3a;
    text-align: center;
    color: #4a5a6a;
    font-size: 10px;
}
</style>
"""


MENU_POP_CSS = """
<style>
.st-key-menu_pop > div {
    background: radial-gradient(circle at 50% 0%, #0b1a2e 0%, #050812 55%, #03050a 100%) !important;
    border: 2px solid #00e5ff !important;
    border-radius: 16px !important;
    box-shadow: 0 0 8px rgba(0,229,255,.35), 0 0 20px rgba(0,229,255,.10) !important;
    padding: 18px !important;
}
.st-key-menu_pop .mn-title {
    text-align: center;
    display: block;
    font: 800 20px/1.1 "Georgia", "Times New Roman", serif;
    letter-spacing: 3px;
    background: linear-gradient(90deg, #f5e6b0, #d4af37, #f5e6b0);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    margin: 4px 0 2px;
}
.st-key-menu_pop .mn-sub {
    text-align: center;
    color: #8ca4ba;
    font: 600 11px "Segoe UI", sans-serif;
    letter-spacing: 1px;
    margin-bottom: 10px;
}
.st-key-menu_pop .mn-bar {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    padding: 8px 14px;
    align-items: center;
    border-top: 1px solid rgba(0,229,255,.35);
    border-bottom: 1px solid rgba(0,229,255,.35);
    color: #cfe9f5;
    font: 600 11px "Segoe UI", sans-serif;
    margin-bottom: 14px;
}
.st-key-menu_pop .mn-fecha {
    color: #00e5ff;
    font-weight: 800;
    letter-spacing: .6px;
    text-shadow: 0 0 8px rgba(0,229,255,.7);
}
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) {
    margin-bottom: 14px;
    animation: menu_rise .4s ease-out both;
}
.st-key-menu_pop .st-key-pop_mn_ops { --sc: #00e5ff; --c: #00e5ff; animation-delay: 0s; }
.st-key-menu_pop .st-key-pop_mn_tools { --sc: #a78bfa; --c: #a78bfa; animation-delay: .08s; }
.st-key-menu_pop .st-key-pop_mn_services { --sc: #4ade80; --c: #4ade80; animation-delay: .16s; }
.st-key-menu_pop .st-key-pop_mn_quick { --sc: #fbbf24; --c: #fbbf24; animation-delay: .24s; }
@keyframes menu_rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
.st-key-menu_pop .mn-sec {
    display: inline-block;
    color: #eafaff;
    font: 800 13px "Segoe UI", sans-serif;
    letter-spacing: 1.4px;
    text-transform: uppercase;
    padding: 2px 14px 6px 4px;
    margin-bottom: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--sc) 60%, transparent);
    text-shadow: 0 0 8px var(--sc);
    width: 100%;
}
.st-key-menu_pop .mn-ico { color: var(--sc); margin-right: 8px; }
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) [data-testid="stHorizontalBlock"] { flex-wrap:wrap !important; gap:8px !important; align-items:center !important; }
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) [data-testid="stColumn"] { width:auto !important; flex:0 0 auto !important; min-width:0 !important; }
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) a {
    position:relative !important; overflow:visible !important;
    display:flex !important; align-items:center !important; justify-content:flex-start !important;
    width:fit-content !important; max-width:100% !important; min-width:0 !important; box-sizing:border-box !important;
    height:44px !important; min-height:44px !important; padding:0 22px 0 58px !important; margin:0 !important;
    background:linear-gradient(90deg, #05080f 0%, color-mix(in srgb, var(--c) 14%, #05080f) 55%, #05080f 100%) !important;
    border:2px solid var(--c) !important; border-radius:999px !important;
    color:#eafaff !important; font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important;
    font-size:11px !important; letter-spacing:1.5px !important; text-transform:uppercase !important; text-decoration:none !important;
    text-align:left !important; white-space:nowrap !important;
    box-shadow:0 0 8px color-mix(in srgb, var(--c) 55%, transparent), inset 0 0 10px color-mix(in srgb, var(--c) 18%, transparent) !important;
    transition:filter .15s ease !important;
}
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button > div, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button p, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button [data-testid="stMarkdownContainer"] {
    justify-content:flex-start !important; text-align:left !important; width:auto !important; margin:0 !important;
    color:inherit !important; font-family:inherit !important; font-weight:inherit !important; letter-spacing:inherit !important;
}
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button::before, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) a::before {
    content:var(--ico,'•') !important; position:absolute !important; left:4px !important; top:50% !important; transform:translateY(-50%) !important;
    width:34px !important; height:34px !important; box-sizing:border-box !important; border-radius:50% !important;
    border:2px solid var(--c) !important; display:flex !important; align-items:center !important; justify-content:center !important;
    background:radial-gradient(circle, color-mix(in srgb, var(--c) 30%, #000) 0%, #05080f 85%) !important;
    box-shadow:0 0 6px var(--c), inset 0 0 8px color-mix(in srgb, var(--c) 45%, transparent) !important;
    color:#ffffff !important; font-size:14px !important; line-height:1 !important; text-shadow:0 0 6px var(--c) !important;
    font-family:'Segoe UI Emoji','Noto Color Emoji',sans-serif !important; letter-spacing:0 !important; text-transform:none !important;
}
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button::after, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) a::after {
    content:'' !important; position:absolute !important; left:46px !important; top:50% !important; transform:translateY(-50%) !important;
    width:2px !important; height:26px !important; background:linear-gradient(var(--c), color-mix(in srgb, var(--c) 50%, #fff)) !important;
    box-shadow:0 0 6px var(--c) !important;
}
.st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) button:hover, .st-key-menu_pop :is(.st-key-pop_mn_ops,.st-key-pop_mn_tools,.st-key-pop_mn_services,.st-key-pop_mn_quick) a:hover { filter:brightness(1.2) !important; color:#ffffff !important; }
.st-key-menu_pop .st-key-pop_mn_nueva button { --ico:'➕'; }
.st-key-menu_pop .st-key-pop_mn_importar button { --ico:'⬆'; }
.st-key-menu_pop .st-key-pop_mn_exportar button { --ico:'⬇'; }
.st-key-menu_pop .st-key-pop_mn_reporte button { --ico:'📊'; }
.st-key-menu_pop .st-key-pop_mn_agenda button { --ico:'📅'; }
.st-key-menu_pop .st-key-pop_mn_bonus button { --ico:'💰'; }
.st-key-menu_pop .st-key-pop_mn_calculadora button { --ico:'🧮'; }
.st-key-menu_pop .st-key-pop_mn_almanaque button { --ico:'📆'; }
.st-key-menu_pop .st-key-pop_mn_fred button { --ico:'🏷️'; }
.st-key-menu_pop .st-key-pop_mn_directorio button { --ico:'📇'; }
.st-key-menu_pop .st-key-pop_open_pdinning button { --ico:'🍽️'; }
.st-key-menu_pop .st-key-pop_open_shared_counter button { --ico:'🔢'; }
.st-key-menu_pop .st-key-pop_open_checkin_dia button { --ico:'✅'; }
.st-key-menu_pop .st-key-pop_open_notas button { --ico:'📝'; }
.st-key-menu_pop .st-key-pop_open_recognition button { --ico:'🏅'; }
.st-key-menu_pop .st-key-pop_mn_box a { --ico:'📁'; }
.st-key-menu_pop a.mn-pill { --ico:'🔗'; }
.st-key-menu_pop .st-key-pop_mn_box a, .st-key-menu_pop .st-key-pop_mn_box a p { font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:11px !important; letter-spacing:1.5px !important; color:#eafaff !important; }
@media (min-width: 640px) {
.st-key-menu_pop .st-key-pop_mn_quick [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; align-items:flex-start !important; }
.st-key-menu_pop .st-key-pop_mn_quick [data-testid="stColumn"] { width:auto !important; flex:0 1 auto !important; min-width:0 !important; }
.st-key-menu_pop .st-key-pop_mn_quick [data-testid="stColumn"]:nth-child(n+2) { padding-left:14px !important; }
}
@media (max-width: 639px) {
.st-key-menu_pop .st-key-pop_mn_quick [data-testid="stColumn"] { width:100% !important; flex:1 1 100% !important; }
}
.st-key-menu_pop :is([data-testid="stElementContainer"],[data-testid="stMarkdown"],[data-testid="stMarkdownContainer"],[data-testid="stVerticalBlock"]):has(> .mn-foot),
.st-key-menu_pop :is([data-testid="stElementContainer"],[data-testid="stMarkdown"],[data-testid="stMarkdownContainer"]):has(.mn-foot) {
    border: none !important; box-shadow: none !important; background: transparent !important; padding: 0 !important; outline: none !important;
}
.st-key-menu_pop .mn-foot {
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid #1a2a3a;
    text-align: center;
    color: #4a5a6a;
    font-size: 10px;
}
.st-key-menu_pop { margin-top: 22px !important; }
.st-key-menu_pop { background: radial-gradient(circle at 50% 0%, #0b1a2e 0%, #050812 55%, #03050a 100%) !important; padding: 18px 20px !important; border-radius: 12px !important; }
.st-key-menu_pop > div { background: transparent !important; border: none !important; box-shadow: none !important; padding: 0 !important; border-radius: 0 !important; }
div[data-testid="stDialog"]:has(.st-key-menu_pop) > div:first-child { background: #050812 !important; }
.st-key-menu_pop .mn-sec { margin-bottom: 18px !important; }
.st-key-menu_pop [data-testid="stVerticalBlock"] { gap: 0.6rem; }
</style>
"""


def _mn_sec(title: str, icon: str) -> None:
    """Encabezado de sección dentro del MENÚ (el color lo pone el contenedor vía --sc)."""
    st.markdown(
        f"<div class='mn-sec'><span class='mn-ico'>{icon}</span>{html.escape(title)}</div>",
        unsafe_allow_html=True,
    )


def _mn_link(label: str, url: str) -> str:
    return f'<a class="mn-pill" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(label)}</a>'


_MN_DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_MN_MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


@st.fragment(run_every=15)
def _mn_bar() -> None:
    """Franja del usuario con fecha y hora actual (Costa Rica), se refresca sola."""
    ahora = ahora_cr()
    hora = ahora.strftime("%I:%M %p").lstrip("0")
    fecha = f"{_MN_DIAS[ahora.weekday()]}, {ahora.day} {_MN_MESES[ahora.month - 1]} {ahora.year}  |  {hora}"
    st.markdown(
        f"<div class='mn-bar'><span>User: Fred Wayne</span><span class='mn-fecha'>{html.escape(fecha)}</span><span>Concierge Master v6.0</span></div>",
        unsafe_allow_html=True,
    )


def _menu_card_body() -> None:
    """Menú principal centrado en la app (diseño neón por secciones)."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_DIALOG_CSS, unsafe_allow_html=True)
    _menu_logo = _waldorf_logo_b64()
    _menu_logo_html = (
        "<img alt='Waldorf Astoria' src='data:image/png;base64," + _menu_logo + "' "
        "style='display:block;margin:-24px auto 0 auto;height:72px;width:auto;"
        "filter:drop-shadow(0 0 6px rgba(212,175,55,.25));' />"
    ) if _menu_logo else ""
    st.markdown(
        _menu_logo_html
        + "<div class='mn-title'>CONCIERGE MASTER</div>",
        unsafe_allow_html=True,
    )
    _mn_bar()

    # ── Operaciones ──
    with st.container(key="card_mn_ops"):
        _mn_sec("Operaciones", "⚙")
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        if c1.button("NUEVA", use_container_width=True, key="card_mn_nueva"):
            # Abre el popup sobre el dashboard en vez de navegar a otra pagina.
            st.query_params["skip_splash"] = "1"
            _menu_go(open_nueva=True)
        if c2.button("IMPORTAR", use_container_width=True, key="card_mn_importar"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_importar=True)
        if c3.button("EXPORTAR", use_container_width=True, key="card_mn_exportar"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_exportar=True)
        if c4.button("REPORTE", use_container_width=True, key="card_mn_reporte"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_reporte=True)
        if c5.button("AGENDA", use_container_width=True, key="card_mn_agenda"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_agenda=True)
        if c6.button("BONUS", use_container_width=True, key="card_mn_bonus"):
            st.query_params["action"] = "bonus"
            _menu_go()

    # ── Herramientas ──
    with st.container(key="card_mn_tools"):
        _mn_sec("Herramientas", "🛠")
        if st.button("FRED WAYNE", use_container_width=True, key="card_mn_fred"):
            _menu_go(open_logo=True)

    # ── Concierge Services ──
    with st.container(key="card_mn_services"):
        _mn_sec("Concierge Services", "🛎")
        s1, s2 = st.columns(2)
        if s1.button("P. DINNING", use_container_width=True, key="card_menu_open_pdinning"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_pdinning=True)
        if s2.button("CHECK-IN DEL DÍA", use_container_width=True, key="card_menu_open_checkin_dia"):
            st.query_params["skip_splash"] = "1"
            _menu_go(open_checkin_dia=True)

    # ── Quick Access (enlaces rápidos) ──
    with st.container(key="card_mn_quick"):
        _mn_sec("Quick Access", "⚡")
        qa, qb, qc = st.columns(3)
        with qa:
            st.markdown(_mn_link("ALICE", QUICK_LINKS[1][1]), unsafe_allow_html=True)
            st.markdown(_mn_link("OPEN TABLE", QUICK_LINKS[5][1]), unsafe_allow_html=True)
            st.markdown(_mn_link("OUTLOOK-RES", QUICK_LINKS[8][1]), unsafe_allow_html=True)
            st.link_button("BOX FILES", BOX_FOLDER_URL, use_container_width=True, key="card_mn_box")
        with qb:
            st.markdown(_mn_link("LA CERNIA", QUICK_LINKS[3][1]), unsafe_allow_html=True)
            st.markdown(_mn_link("OUTLOOK-FW", QUICK_LINKS[6][1]), unsafe_allow_html=True)
            st.markdown(_mn_link("RELAXURY", QUICK_LINKS[9][1]), unsafe_allow_html=True)
        with qc:
            st.markdown(_mn_link("NO LIMIT", QUICK_LINKS[4][1]), unsafe_allow_html=True)
            st.markdown(_mn_link("OUTLOOK-PC", QUICK_LINKS[7][1]), unsafe_allow_html=True)
            if st.button("Recognition", use_container_width=True, key="card_menu_open_recognition"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_recognition=True)

    st.markdown(
        "<div class='mn-foot'>Waldorf Astoria Costa Rica · Concierge Master v6.0</div>",
        unsafe_allow_html=True,
    )
    with st.container(key="menu_hide"):
        st.button("CERRAR", key="menu_hide_btn", on_click=_toggle_menu_flip, use_container_width=True)


def _toggle_menu_flip() -> None:
    """Voltea la tarjeta del MENÚ. El estado vive en session_state para sobrevivir a los reruns."""
    st.session_state["menu_flipped"] = not st.session_state.get("menu_flipped", False)


def _menu_card_body() -> None:
    """Menú principal centrado en la app (diseño neón por secciones)."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_DIALOG_CSS, unsafe_allow_html=True)
    _menu_logo = _waldorf_logo_b64()
    _menu_logo_html = (
        "<img alt='Waldorf Astoria' src='data:image/png;base64," + _menu_logo + "' "
        "style='display:block;margin:-24px auto 0 auto;height:72px;width:auto;"
        "filter:drop-shadow(0 0 6px rgba(212,175,55,.25));' />"
    ) if _menu_logo else ""
    st.markdown(
        _menu_logo_html
        + "<div class='mn-title'>CONCIERGE MASTER</div>",
        unsafe_allow_html=True,
    )
    _mn_bar()

    st.markdown(
        "<div class='mn-foot'>Waldorf Astoria Costa Rica · Concierge Master v6.0</div>",
        unsafe_allow_html=True,
    )
    with st.container(key="menu_hide"):
        st.button("CERRAR", key="menu_hide_btn", on_click=_toggle_menu_flip, use_container_width=True)


def render_menu() -> None:
    """Botón ☰ MENÚ: pill dorado ajustado al texto (mismo formato que LOGOUT). Abre el menú centrado."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
        div[class*="st-key-main_menu_btn"] { margin-top:18px !important; }
        div[class*="st-key-main_menu_btn"] [data-testid="stButton"] { display:flex !important; justify-content:flex-end !important; width:100% !important; }
        div[class*="st-key-main_menu_btn"] button {
            position:relative !important; overflow:visible !important;
            width:fit-content !important; min-width:0 !important; display:flex !important;
            height:46px !important; min-height:46px !important; padding:0 26px 0 68px !important;
            background: linear-gradient(90deg, #0d0a02 0%, #1f1705 55%, #0d0a02 100%) !important;
            border: 2px solid #d4af37 !important;
            border-radius: 999px !important;
            color: #f3e3a1 !important;
            font-family: 'Orbitron','Segoe UI',sans-serif !important;
            font-weight: 700 !important; font-size: 14px !important;
            letter-spacing: 2px !important; text-transform: uppercase !important;
            text-shadow: 0 0 4px rgba(212,175,55,.7) !important;
            box-shadow: 0 0 3px #d4af37, 0 0 9px rgba(212,175,55,.3), inset 0 0 8px rgba(212,175,55,.18) !important;
            transition: box-shadow .2s ease !important;
        }
        div[class*="st-key-main_menu_btn"] button::before {
            content:"☰"; position:absolute; left:4px; top:50%; transform:translateY(-50%);
            width:36px; height:36px; box-sizing:border-box; border-radius:50%;
            border:2px solid #d4af37; display:flex; align-items:center; justify-content:center;
            background: radial-gradient(circle, #2a2008 0%, #0d0a02 85%);
            box-shadow: 0 0 6px #d4af37, inset 0 0 8px rgba(212,175,55,.45);
            color:#fff7d6; font-size:18px; line-height:1; text-shadow:0 0 6px #d4af37;
        }
        div[class*="st-key-main_menu_btn"] button::after {
            content:""; position:absolute; left:50px; top:50%; transform:translateY(-50%);
            width:2px; height:28px; background:linear-gradient(#f3e3a1,#d4af37); box-shadow:0 0 6px #d4af37;
        }
        div[class*="st-key-main_menu_btn"] button p {
            color:inherit !important; font-family:inherit !important; font-weight:inherit !important;
            letter-spacing:inherit !important; margin:0 !important;
        }
        div[class*="st-key-main_menu_btn"] button:hover {
            border-color:#f3e3a1 !important; color:#fff7d6 !important;
            box-shadow: 0 0 4px #f3e3a1, 0 0 14px rgba(212,175,55,.4), inset 0 0 10px rgba(212,175,55,.25) !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    flipped = bool(st.session_state.get("menu_flipped", False))
    rot_front = "-180" if flipped else "0"
    rot_back = "0" if flipped else "180"
    st.markdown(
        "<style>"
        ".st-key-menu_front, .st-key-menu_back { backface-visibility:hidden !important; -webkit-backface-visibility:hidden !important;"
        " transition:transform .7s cubic-bezier(.4,.2,.2,1); }"
        ".st-key-menu_front { transform:perspective(1000px) rotateY(" + rot_front + "deg) !important; }"
        ".st-key-menu_back { position:fixed !important; top:3vh; left:50%; width:min(920px,94vw) !important; max-height:94vh; overflow-y:auto;"
        " box-sizing:border-box; padding:18px 22px; border:1px solid #00e5ff66; border-radius:14px; background:#05080f;"
        " box-shadow:0 0 18px rgba(0,229,255,.25); z-index:1000;"
        " transform:translateX(-50%) perspective(1400px) rotateY(" + rot_back + "deg) !important; }"
        ".st-key-menu_back [data-testid='stVerticalBlock'] { gap:0.6rem; }"
        ".st-key-menu_back [data-testid='stElementContainer']:has(style), .st-key-menu_back [data-testid='stElementContainer']:has(.main-menu-marker)"
        " { display:none !important; }"
        "</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="menu_front"):
        st.button("MENÚ »", key="main_menu_btn", on_click=_toggle_menu_arco)
        if st.session_state.get("menu_arco_open", False):
            _menu_arco_panel()
    with st.container(key="menu_back"):
        _menu_card_body()


@st.dialog("⚙ OPERACIONES", width="large")
def operaciones_dialog() -> None:
    """Popup OPERACIONES: mismos botones, formato y funciones que la sección del MENÚ."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_POP_CSS, unsafe_allow_html=True)
    with st.container(key="menu_pop"):
        with st.container(key="pop_mn_ops"):
            _mn_sec("Operaciones", "⚙")
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            if c1.button("NUEVA", use_container_width=True, key="pop_mn_nueva"):
                # Abre el popup sobre el dashboard en vez de navegar a otra pagina.
                st.query_params["skip_splash"] = "1"
                _menu_go(open_nueva=True)
            if c2.button("IMPORTAR", use_container_width=True, key="pop_mn_importar"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_importar=True)
            if c3.button("EXPORTAR", use_container_width=True, key="pop_mn_exportar"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_exportar=True)
            if c4.button("REPORTE", use_container_width=True, key="pop_mn_reporte"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_reporte=True)
            if c5.button("AGENDA", use_container_width=True, key="pop_mn_agenda"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_agenda=True)
            if c6.button("BONUS", use_container_width=True, key="pop_mn_bonus"):
                st.query_params["action"] = "bonus"
                _menu_go()


@st.dialog("🛠 HERRAMIENTAS", width="large")
def herramientas_dialog() -> None:
    """Popup HERRAMIENTAS: mismos botones y funciones que el MENÚ."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_POP_CSS, unsafe_allow_html=True)
    with st.container(key="menu_pop"):
        with st.container(key="pop_mn_tools"):
            _mn_sec("Herramientas", "🛠")
            if st.button("FRED WAYNE", use_container_width=True, key="pop_mn_fred"):
                _menu_go(open_logo=True)


@st.dialog("🛎 CONCIERGE SERVICES", width="large")
def concierge_services_dialog() -> None:
    """Popup CONCIERGE SERVICES: mismos botones y funciones que el MENÚ."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_POP_CSS, unsafe_allow_html=True)
    with st.container(key="menu_pop"):
        with st.container(key="pop_mn_services"):
            _mn_sec("Concierge Services", "🛎")
            s1, s2 = st.columns(2)
            if s1.button("P. DINNING", use_container_width=True, key="pop_open_pdinning"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_pdinning=True)
            if s2.button("CHECK-IN DEL DÍA", use_container_width=True, key="pop_open_checkin_dia"):
                st.query_params["skip_splash"] = "1"
                _menu_go(open_checkin_dia=True)


GUEST_MINI_ACTIONS = GLASS_ACTIONS[:6]  # NUEVA, IMPORTAR, EXPORTAR, REPORTE, AGENDA, P. DINNING

GUEST_MINI_CSS = (
    "<style>"
    + "".join(
        'html body div[class*="st-key-guest_mini_' + k + '"] button::before { background-image:url("' + _glass_icon_uri(p) + '") !important; }\n'
        for k, _lbl, _flag, p in GUEST_MINI_ACTIONS
    )
    + """
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] > div {
  background:url("__GLASS_BG__") center / cover no-repeat !important;
  border:1px solid rgba(255,255,255,.3) !important; border-radius:22px !important; padding:14px !important;
  box-shadow:0 8px 24px rgba(0,0,0,.35) !important;
}
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] div[class*="st-key-guest_mini_"] { margin:0 0 4px 0 !important; }
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] button {
  background:transparent !important; background-image:none !important; border:0 !important; box-shadow:none !important;
  min-height:44px !important; height:auto !important; padding:8px 12px !important; border-radius:14px !important;
  justify-content:flex-start !important; color:#e9f3ff !important; filter:none !important;
}
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] button:hover { background:rgba(255,255,255,.12) !important; filter:none !important; box-shadow:none !important; }
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] button > div { justify-content:flex-start !important; width:100% !important; text-align:left !important; }
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_panel"] button p {
  margin:0 !important; font:700 14px 'Segoe UI',Arial,sans-serif !important; color:#e9f3ff !important; text-align:left !important; letter-spacing:.3px !important;
}
html body div[data-testid="stDialog"] div[class*="st-key-guest_mini_"] button::before {
  content:"" !important; display:inline-block !important; width:20px !important; height:20px !important; flex:0 0 20px !important; margin-right:14px !important;
  vertical-align:middle !important; background-size:contain !important; background-repeat:no-repeat !important; background-position:center !important;
}
</style>
""".replace("__GLASS_BG__", GLASS_BG_URL)
)


@st.dialog("🛎 Guest Services", width="small")
def guest_services_mini_dialog() -> None:
    """Popup pequeño con solo las funciones de Guest Services (mismo look que el User Panel)."""
    st.markdown(GUEST_MINI_CSS, unsafe_allow_html=True)
    with st.container(key="guest_mini_panel"):
        for _gk, _glabel, _gflag, _gpath in GUEST_MINI_ACTIONS:
            with st.container(key="guest_mini_" + _gk):
                if st.button(_glabel, key="guest_mini_btn_" + _gk, use_container_width=True):
                    st.query_params["skip_splash"] = "1"
                    _menu_go(**{_gflag: True})


@st.dialog("⚡ QUICK ACCESS", width="large")
def quick_access_dialog() -> None:
    """Popup QUICK ACCESS: mismos enlaces y formato que el MENÚ."""
    st.markdown("<span class='main-menu-marker'></span>", unsafe_allow_html=True)
    st.markdown(MENU_POP_CSS, unsafe_allow_html=True)
    with st.container(key="menu_pop"):
        with st.container(key="pop_mn_quick"):
            _mn_sec("Quick Access", "⚡")
            qa, qb, qc = st.columns(3)
            with qa:
                st.markdown(_mn_link("ALICE", QUICK_LINKS[1][1]), unsafe_allow_html=True)
                st.markdown(_mn_link("OPEN TABLE", QUICK_LINKS[5][1]), unsafe_allow_html=True)
                st.markdown(_mn_link("OUTLOOK-RES", QUICK_LINKS[8][1]), unsafe_allow_html=True)
                st.link_button("BOX FILES", BOX_FOLDER_URL, use_container_width=True, key="pop_mn_box")
            with qb:
                st.markdown(_mn_link("LA CERNIA", QUICK_LINKS[3][1]), unsafe_allow_html=True)
                st.markdown(_mn_link("OUTLOOK-FW", QUICK_LINKS[6][1]), unsafe_allow_html=True)
                st.markdown(_mn_link("RELAXURY", QUICK_LINKS[9][1]), unsafe_allow_html=True)
            with qc:
                st.markdown(_mn_link("NO LIMIT", QUICK_LINKS[4][1]), unsafe_allow_html=True)
                st.markdown(_mn_link("OUTLOOK-PC", QUICK_LINKS[7][1]), unsafe_allow_html=True)
                if st.button("Recognition", use_container_width=True, key="pop_open_recognition"):
                    st.query_params["skip_splash"] = "1"
                    _menu_go(open_recognition=True)


def _occ_clean(value: object) -> str:
    return "" if value is None or pd.isna(value) else str(value).strip()


_OCC_GUEST_FLAG = "occ_guest_detail"


def _occ_pick_guest(record: dict) -> None:
    """Guarda la reserva elegida y reabre la app: el popup de info se abre desde el nivel principal."""
    st.session_state[_OCC_GUEST_FLAG] = record
    _app_rerun()


@st.dialog("📊 Reporte de Ocupación", width="large")
def occ_detail_dialog(label: str, frame: pd.DataFrame) -> None:
    """Popup con habitación, huésped, entrada y salida. Cada fila abre la información completa."""
    st.markdown(
        "<style>"
        "div[data-testid='stDialog'] .occ-detail-title { margin:22px 0 20px !important; padding-top:6px; }"
        "div[data-testid='stDialog'] .occ-detail-head { margin-top:6px; }"
        "div[data-testid='stDialog'] .st-key-occ_detail_list { margin-top:8px; }"
        "div[data-testid='stDialog'] [data-testid='stAlert'] { margin-top:14px !important; }"
        "</style>"
        f"<div class='occ-detail-title'>{safe_text(label)} · {len(frame)}</div>",
        unsafe_allow_html=True,
    )
    if frame.empty:
        st.info("No hay huéspedes en esta categoría.")
        return
    st.markdown(
        "<style>"
        ".occ-detail-title { text-align:center; color:#1e9bff; font-family:'Orbitron','Segoe UI',sans-serif; font-size:16px;"
        " font-weight:700; letter-spacing:1.5px; text-transform:uppercase; margin-bottom:12px; text-shadow:0 0 5px rgba(30,155,255,.5); }"
        ".occ-detail-head { color:#FFD700; font-family:'Orbitron','Segoe UI',sans-serif; font-size:11px; letter-spacing:1px;"
        " text-transform:uppercase; border-bottom:1px solid #1e9bff55; padding:8px 10px; }"
        ".occ-h-short { display:none; }"
        ".st-key-occ_detail_list [data-testid='stHorizontalBlock'] { gap:0 !important; }"
        ".st-key-occ_detail_list [data-testid='stButton'] button { background:transparent !important; border:none !important;"
        " border-bottom:1px solid #1e9bff22 !important; border-radius:0 !important; box-shadow:none !important;"
        " color:#e8f6ff !important; justify-content:flex-start !important; text-align:left !important;"
        " padding:7px 10px !important; min-height:0 !important; width:100%; font-size:14px !important; }"
        ".st-key-occ_detail_list [data-testid='stButton'] button > div, .st-key-occ_detail_list [data-testid='stButton'] button p"" { justify-content:flex-start !important; text-align:left !important; width:100%; margin:0 !important; color:#e8f6ff !important; }"
        ".st-key-occ_detail_list [data-testid='stButton'] button:hover { background:#1e9bff14 !important; color:#ffffff !important; }"
        "</style>",
        unsafe_allow_html=True,
    )
    heads = st.columns([1.2, 2.5, 1.6, 1.6])
    head_labels = [
        "<span class='occ-h-full'>Habitación</span><span class='occ-h-short'>Hab.</span>",
        "Huésped", "Entrada", "Salida",
    ]
    for col, title in zip(heads, head_labels):
        col.markdown(f"<div class='occ-detail-head'>{title}</div>", unsafe_allow_html=True)
    with st.container(key="occ_detail_list"):
        for i, (_, g) in enumerate(frame.iterrows()):
            values = [
                _occ_clean(g.get("room")) or "SIN ROOM",
                _occ_clean(g.get("name")) or "SIN NOMBRE",
                _occ_clean(g.get("check_in")),
                _occ_clean(g.get("check_out")),
            ]
            cols = st.columns([1.2, 2.5, 1.6, 1.6])
            for c, (col, value) in enumerate(zip(cols, values)):
                with col:
                    if st.button(value, key=f"occ_pick_{i}_{c}", use_container_width=True, help="Ver información completa"):
                        _occ_pick_guest(g.to_dict())


def _occ_open_edit(reservation: dict) -> None:
    """Cierra el popup de información y abre EDITAR con esta reserva, igual que al elegirla en la tabla."""
    st.session_state["selected_reservation"] = reservation
    st.session_state["selected_reservation_id"] = reservation.get("id")
    st.query_params["sel_id"] = str(reservation.get("id"))
    st.session_state["open_editar"] = True
    _app_rerun()


@st.dialog("👤 Información de la Reservación", width="large")
def occ_guest_dialog(reservation: dict, allow_edit: bool = True) -> None:
    """Solo lectura: muestra todo lo que aparece en EDITAR, sin formulario. allow_edit agrega el botón EDIT."""
    room = _occ_clean(reservation.get("room")) or "—"
    name = _occ_clean(reservation.get("name")) or "SIN NOMBRE"
    info_cat, info_notes = split_information_category(reservation.get("info", ""))
    qty = pd.to_numeric(reservation.get("qty", 0), errors="coerce")
    qty_txt = "" if pd.isna(qty) else f"{float(qty):.1f}"
    recognized = is_recognition_marked(reservation.get(RECOGNITION_COLUMN, False))
    fields = [
        ("ETA", _occ_clean(reservation.get("eta"))),
        ("Huéspedes", qty_txt),
        ("Habitación", room),
        ("Nombre", name),
        ("Email", _occ_clean(reservation.get("email"))),
        ("Check-in", _occ_clean(reservation.get("check_in"))),
        ("Check-out", _occ_clean(reservation.get("check_out"))),
        ("Reservation #", _occ_clean(reservation.get("res_number"))),
        ("Teléfono", _occ_clean(reservation.get("phone"))),
        ("Categoría", "" if info_cat == INFORMATION_CATEGORY_NONE else info_cat),
        ("Information", info_notes),
        ("IRD", _occ_clean(reservation.get("ird"))),
        ("HSK", _occ_clean(reservation.get("hsk"))),
        ("Rate", _occ_clean(reservation.get("rate"))),
        ("Transportation", _occ_clean(reservation.get("trans"))),
        ("Recognition", "Sí" if recognized else "No"),
    ]
    cells = "".join(
        f"<div class='occ-g-cell{' occ-g-wide' if k in ('Information', 'Transportation') else ''}'>"
        f"<div class='occ-g-label'>{safe_text(k)}</div>"
        f"<div class='occ-g-value'>{safe_text(v) or '—'}</div>"
        "</div>"
        for k, v in fields
    )
    _g_logo = _waldorf_mini_logo_b64()
    if _g_logo:
        cells += f"<div class='occ-g-cell occ-g-logo'><img src='data:image/png;base64,{_g_logo}' alt='Waldorf'></div>"
    st.markdown(
        "<style>"
        ".occ-g-head { color:#D4AF37; font:800 15px/1.3 'Orbitron','Segoe UI',sans-serif; letter-spacing:1.4px;"
        " text-transform:uppercase; margin-bottom:12px; text-shadow:0 0 6px rgba(212,175,55,.5); }"
        ".occ-g-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:10px; }"
        ".occ-g-cell { background:#0b1220; border:1px solid #D4AF3744; border-radius:8px; padding:8px 10px; min-width:0; }"
        ".occ-g-label { color:#D4AF37; font:700 10px/1.2 'Orbitron','Segoe UI',sans-serif; letter-spacing:1px; text-transform:uppercase; }"
        ".occ-g-value { color:#f0faff; font:500 14px/1.35 'Segoe UI',sans-serif; margin-top:4px; word-break:break-word; white-space:pre-wrap; }"
        ".occ-g-cell { min-height:62px; }"
        ".occ-g-wide { grid-column:span 2; }"
        ".occ-g-grid { min-height:380px; align-content:start; }"
        ".occ-g-logo { display:flex; align-items:center; justify-content:flex-end; padding-right:28px; background:transparent; border:none; grid-column:1 / -1; }"
        "div[data-testid='stDialog']:has(.occ-g-grid) > div { width:min(94vw,1450px) !important; max-width:94vw !important; }"
        ".occ-g-logo img { max-width:100%; max-height:150px; object-fit:contain; filter:drop-shadow(0 0 8px rgba(212,175,55,.35)); }"
        "</style>"
        f"<div class='occ-g-head'>{safe_text(name)} &nbsp;·&nbsp; Room {safe_text(room)}</div>"
        f"<div class='occ-g-grid'>{cells}</div>",
        unsafe_allow_html=True,
    )
    if allow_edit:
        _, edit_col = st.columns([3, 1])
        with edit_col:
            if st.button("✏️ EDIT", use_container_width=True, key="occ_guest_edit", help="Editar esta reservación"):
                _occ_open_edit(reservation)
    if st.button("Cerrar", use_container_width=True, key="close_occ_guest_dialog"):
        st.rerun()


def _toggle_occ_flip() -> None:
    """Voltea la tarjeta del Reporte de Ocupación. El estado vive en session_state para sobrevivir a los reruns."""
    st.session_state["occ_flipped"] = not st.session_state.get("occ_flipped", False)


def render_occupancy_panel(df: pd.DataFrame) -> None:
    """Resumen de ocupación: mismos conteos que el Reporte de Ocupación del menú. Cada fila abre un popup."""
    today = ahora_cr()
    tomorrow = today + timedelta(days=1)
    today_label, tomorrow_label = today.strftime("%B %d, %Y"), tomorrow.strftime("%B %d, %Y")
    parsed_check_in = df["check_in"].map(parse_fecha)
    parsed_check_out = df["check_out"].map(parse_fecha)
    frames = {
        "En casa": df[(parsed_check_in <= today) & (parsed_check_out > today)],
        "Salen hoy": df[df["check_out"] == today_label],
        "Salen mañana": df[df["check_out"] == tomorrow_label],
        "Llegan hoy": df[df["check_in"] == today_label],
        "Llegan mañana": df[df["check_in"] == tomorrow_label],
    }
    st.markdown(
        "<style>"
        ".st-key-occ_outer { position:relative !important; height:0 !important; min-height:0 !important; overflow:visible !important; }"
        ".st-key-occ_outer > div, .st-key-occ_outer [data-testid='stVerticalBlock'] { overflow:visible !important; }"
        ".st-key-occ_wrap { position:absolute !important; top:0; left:auto; right:0; width:480px; z-index:5; height:282px; box-sizing:border-box;"
        " margin-top:14px; padding:16px 20px 14px; border:1px solid #1e9bff55; border-radius:12px;"
        " background:linear-gradient(135deg,#1e9bff14 0%,#05080f 85%); box-shadow:0 0 10px rgba(30,155,255,.15);"
        " display:flex; flex-direction:column; justify-content:space-between; overflow:visible !important; }"
        ".st-key-occ_wrap [data-testid='stVerticalBlock'] { gap:0 !important; }"
        ".occ-title { text-align:center; color:#D4AF37; font-family:'Orbitron','Segoe UI',sans-serif; font-size:15px; font-weight:700;"
        " letter-spacing:2px; text-transform:uppercase; margin-bottom:8px; text-shadow:0 0 6px rgba(212,175,55,.55), 0 0 14px rgba(212,175,55,.25); }"
        ".st-key-occ_wrap [data-testid='stHorizontalBlock'] { align-items:center !important; border-top:1px solid #D4AF3733; gap:6px !important; }"
        ".st-key-occ_wrap [data-testid='stHorizontalBlock'] > [data-testid='stColumn']:last-child { flex:0 0 58px !important; width:58px !important; min-width:58px !important; }"
        ".st-key-occ_wrap [data-testid='stHorizontalBlock'] > [data-testid='stColumn']:first-child { flex:1 1 auto !important; min-width:0 !important; }"
        ".st-key-occ_wrap [data-testid='stButton'] button { background:transparent !important; border:none !important; box-shadow:none !important;"
        " color:#D4AF37 !important; font-family:'Orbitron','Segoe UI',sans-serif !important; font-size:12px !important; font-weight:700 !important;"
        " letter-spacing:1px !important; text-transform:uppercase !important; justify-content:flex-start !important;"
        " padding:6px 6px !important; min-height:0 !important; width:100%; text-align:left !important;"
        " text-shadow:0 0 6px rgba(212,175,55,.55) !important; }"
        ".st-key-occ_wrap [data-testid='stButton'] button > div, .st-key-occ_wrap [data-testid='stButton'] button p { justify-content:flex-start !important; text-align:left !important; width:100%; margin:0 !important; font-family:'Orbitron','Segoe UI',sans-serif !important; color:#D4AF37 !important; }"
        ".st-key-occ_wrap [data-testid='stButton'] button:hover, .st-key-occ_wrap [data-testid='stButton'] button:focus { color:#F7E9AE !important;"
        " text-shadow:0 0 8px rgba(212,175,55,.9) !important; background:#D4AF3714 !important; }"
        ".st-key-occ_wrap [data-testid='stMarkdownContainer'] p { margin:0 !important; line-height:1 !important; }"
        ".occ-value { color:#00e5ff; font-family:'Orbitron','Segoe UI',sans-serif; font-size:16px; font-weight:700; text-align:right;"
        " padding-right:4px; position:relative; top:-3px; text-shadow:0 0 6px rgba(0,229,255,.6); }"
        "</style>",
        unsafe_allow_html=True,
    )
    mini_logo = _waldorf_mini_logo_b64()
    if mini_logo:
        st.markdown(
            "<style>.st-key-occ_wrap::before { content:''; position:absolute; left:50%; top:50%; transform:translate(-50%,-50%);"
            " width:130px; height:130px; background:url('data:image/png;base64," + mini_logo + "') center / contain no-repeat;"
            " pointer-events:none; z-index:-1; }</style>",
            unsafe_allow_html=True,
        )
    flipped = bool(st.session_state.get("occ_flipped", False))
    rot_front = "-180" if flipped else "0"
    rot_back = "0" if flipped else "180"
    flip_css = (
        "<style>"
        ".st-key-occ_wrap, .st-key-occ_back { backface-visibility:hidden !important; -webkit-backface-visibility:hidden !important;"
        " transition:transform .7s cubic-bezier(.4,.2,.2,1); }"
        ".st-key-occ_wrap { transform:perspective(1000px) rotateY(" + rot_front + "deg) !important; }"
        ".st-key-occ_back { position:absolute !important; top:0; right:0; width:480px; height:282px; box-sizing:border-box;"
        " margin-top:14px; padding:16px 20px 14px; border:1px solid #1e9bff55; border-radius:12px;"
        " background:linear-gradient(135deg,#1e9bff14 0%,#05080f 85%); box-shadow:0 0 10px rgba(30,155,255,.15);"
        " transform:perspective(1000px) rotateY(" + rot_back + "deg) !important; z-index:5; overflow-y:auto; scrollbar-width:thin; }"
        ".st-key-occ_back [data-testid='stVerticalBlock'] { gap:0 !important; }"
        ".st-key-occ_flip_btn button, .st-key-occ_flip_back_btn button { background:transparent !important; border:none !important; box-shadow:none !important;"
        " color:#D4AF37 !important; font-family:'Orbitron','Segoe UI',sans-serif !important; font-size:15px !important; font-weight:700 !important;"
        " letter-spacing:2px !important; text-transform:uppercase !important; justify-content:center !important; text-align:center !important;"
        " padding:6px 6px !important; min-height:0 !important; text-shadow:0 0 6px rgba(212,175,55,.55) !important; }"
        ".st-key-occ_wrap .st-key-occ_flip_btn button > div, .st-key-occ_wrap .st-key-occ_flip_btn button p,"
        " .st-key-occ_back .st-key-occ_flip_back_btn button > div, .st-key-occ_back .st-key-occ_flip_back_btn button p"
        " { justify-content:center !important; text-align:center !important; width:100%; margin:0 !important; color:#D4AF37 !important;"
        " font-family:'Orbitron','Segoe UI',sans-serif !important; }"
        ".occ-row { display:flex; justify-content:space-between; align-items:center; border-top:1px solid #D4AF3733;"
        " padding:3px 4px; font-family:'Orbitron','Segoe UI',sans-serif; color:#D4AF37; font-size:11px; font-weight:700;"
        " letter-spacing:1px; text-transform:uppercase; }"
        ".occ-row b { color:#00e5ff; font-size:14px; text-shadow:0 0 6px rgba(0,229,255,.6); }"
        ".occ-row-rooms { align-items:flex-start; padding:5px 4px; }"
        ".occ-row-rooms > span:first-child { white-space:nowrap; flex:0 0 auto; }"
        ".occ-rooms { color:#00e5ff; font-size:10px; font-weight:700; letter-spacing:.5px; text-align:right; text-transform:none;"
        " line-height:1.4; max-width:62%; word-break:break-word; text-shadow:0 0 6px rgba(0,229,255,.6); }"
        ".occ-hint { text-align:center; color:#9fb4c8; font-size:9px; letter-spacing:1px; margin-top:2px; font-family:'Orbitron','Segoe UI',sans-serif; }"
        "</style>"
    )
    st.markdown(flip_css, unsafe_allow_html=True)
    def _occ_room_list(frame: pd.DataFrame) -> str:
        """Números de habitación de cada reserva de la categoría, ordenados (sin repetir el conteo)."""
        if "room" not in frame.columns:
            return "—"
        rooms = [normalizar_room(_occ_clean(v)) for v in frame["room"]]
        rooms = [r for r in rooms if r]
        if not rooms:
            return "—"
        rooms.sort(key=lambda r: (0, int(r), "") if r.isdigit() else (1, 0, r))
        return ", ".join(safe_text(r) for r in rooms)

    back_rows = "".join(
        f"<div class='occ-row occ-row-rooms'><span>{label} <b>{len(frames[label])}</b></span>"
        f"<span class='occ-rooms'>{_occ_room_list(frames[label])}</span></div>"
        for label in ["En casa", "Llegan hoy", "Llegan mañana", "Salen hoy", "Salen mañana"]
    )
    back_rows += f"<div class='occ-row'><span>Total reservas</span><b>{len(df)}</b></div>"

    with st.container(key="occ_outer"):
        with st.container(key="occ_wrap"):
            st.button("Reporte de Ocupación", key="occ_flip_btn", on_click=_toggle_occ_flip, use_container_width=True)
            for i, (label, frame) in enumerate(frames.items()):
                c_btn, c_val = st.columns([3, 1], gap="small")
                with c_btn:
                    if st.button(label, key=f"occ_btn_{i}", use_container_width=True):
                        st.session_state["occ_detail_pick"] = (label, frame)
                        _app_rerun()
                with c_val:
                    st.markdown(f"<div class='occ-value'>{len(frame)}</div>", unsafe_allow_html=True)
        with st.container(key="occ_back"):
            st.button("Resumen", key="occ_flip_back_btn", on_click=_toggle_occ_flip, use_container_width=True)
            st.markdown(back_rows + "<div class='occ-hint'>TOCA EL TÍTULO PARA VOLVER</div>", unsafe_allow_html=True)


@st.dialog("📊 Reporte de Ocupación", width="small")
def occ_summary_dialog(df: pd.DataFrame) -> None:
    """Popup del Reporte de Ocupación, abierto desde el botón REP. OCC."""
    st.markdown(
        "<style>div[data-testid='stDialog'] .st-key-occ_outer { height:320px !important; min-height:320px !important; }"
        "div[data-testid='stDialog'] .st-key-occ_wrap, div[data-testid='stDialog'] .st-key-occ_back"
        " { left:0 !important; right:0 !important; width:100% !important; margin-top:14px !important; }"
        "div[data-testid='stDialog']:has(.st-key-occ_wrap) > div:first-child { background:#050812 !important; }</style>",
        unsafe_allow_html=True,
    )
    render_occupancy_panel(df)


@st.dialog("🛠 Tools", width="small")
def tools_dialog() -> None:
    """Popup TOOLS: las 4 apps, abierto desde el botón de la fila de filtros."""
    apps = [
        ("🏊", "Aquatic Reservations", "https://activities-avhsghtxc4ewcdvhqjejrp.streamlit.app/"),
        ("📋", "Operator's Log", "https://hotel-logbook-zu2ywlashxhykapkbxawfc.streamlit.app/"),
        ("✏️", "VT Creator", "https://activity-certificate-waldorf-jwxquxl93r5ntvye4w3ftu.streamlit.app/"),
        ("🗄️", "VT DataBase", "https://activity-certificates-fimphxc9yzupjuoimxrkc7.streamlit.app/"),
    ]
    for ico, label, url in apps:
        st.markdown(
            f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" '
            'style="display:flex;align-items:center;justify-content:center;min-height:44px;margin-bottom:10px;'
            'border:2px solid #1e9bff;border-radius:999px;color:#f0faff;text-decoration:none;'
            "font-family:'Orbitron','Segoe UI',sans-serif;font-weight:700;font-size:12px;letter-spacing:1px;text-transform:uppercase;"
            'background:linear-gradient(90deg,#02101f 0%,#061d38 55%,#02101f 100%);'
            'box-shadow:0 0 3px #1e9bff,0 0 9px rgba(30,155,255,.3);">'
            f"{ico}&nbsp;&nbsp;{html.escape(label)}</a>",
            unsafe_allow_html=True,
        )


def _toggle_tools_flip() -> None:
    """Voltea la tarjeta TOOLS. El estado vive en session_state para sobrevivir a los reruns."""
    st.session_state["tools_flipped"] = not st.session_state.get("tools_flipped", False)


def render_app_links() -> None:
    """Botón TOOLS: la tarjeta gira en 3D y muestra las 4 apps; OCULTAR la regresa al botón TOOLS."""
    apps = [
        ("🏊", "Aquatic Reservations", "https://activities-avhsghtxc4ewcdvhqjejrp.streamlit.app/", "#1e9bff"),
        ("📋", "Operator's Log", "https://hotel-logbook-zu2ywlashxhykapkbxawfc.streamlit.app/", "#1e9bff"),
        ("✏️", "VT Creator", "https://activity-certificate-waldorf-jwxquxl93r5ntvye4w3ftu.streamlit.app/", "#1e9bff"),
        ("🗄️", "VT DataBase", "https://activity-certificates-fimphxc9yzupjuoimxrkc7.streamlit.app/", "#1e9bff"),
    ]
    flipped = bool(st.session_state.get("tools_flipped", False))
    rot_front = "-180" if flipped else "0"
    rot_back = "0" if flipped else "180"
    st.markdown(
        "<style>"
        ".st-key-tools_outer { position:relative !important; width:fit-content !important; height:50px !important; min-height:0 !important;"
        " margin:14px 0 4px !important; overflow:visible !important; }"
        ".st-key-tools_outer > div, .st-key-tools_outer [data-testid='stVerticalBlock'] { overflow:visible !important; }"
        ".st-key-tools_front, .st-key-tools_back { backface-visibility:hidden !important; -webkit-backface-visibility:hidden !important;"
        " transition:transform .7s cubic-bezier(.4,.2,.2,1); }"
        ".st-key-tools_front { position:relative !important; width:fit-content !important; transform:perspective(1000px) rotateY(" + rot_front + "deg) !important; }"
        ".st-key-tools_back { position:absolute !important; top:0; left:0; width:320px !important; min-width:320px !important; height:372px; box-sizing:border-box;"
        " padding:44px 18px 16px; border:1px solid #1e9bff55; border-radius:12px;"
        " background:linear-gradient(135deg,#0b2440 0%,#05080f 85%) #05080f; box-shadow:0 0 10px rgba(30,155,255,.25);"
        " transform:perspective(1000px) rotateY(" + rot_back + "deg) !important; z-index:5; overflow:visible !important; }"
        ".st-key-tools_back [data-testid='stVerticalBlock'] { gap:10px !important; width:100% !important; }"
        ".st-key-tools_back [data-testid='stElementContainer'], .st-key-tools_back [data-testid='stMarkdownContainer'] { width:100% !important; }"
        ".st-key-tools_back [data-testid='stMarkdown'], .st-key-tools_back [data-testid='stMarkdownContainer'] { height:auto !important; overflow:visible !important; }"
        ".tools-title { display:block; margin:0 0 12px !important; line-height:1.3 !important; text-align:center; color:#1e9bff; font-family:'Orbitron','Segoe UI',sans-serif; font-size:14px; font-weight:700;"
        " letter-spacing:2px; text-transform:uppercase; text-shadow:0 0 6px rgba(30,155,255,.55); }"
        ".app-link { display:flex; align-items:center; justify-content:center; box-sizing:border-box; width:100%; min-height:42px;"
        " padding:0 16px; border:2px solid var(--c); border-radius:999px; color:#f0faff !important; text-decoration:none !important;"
        " font-family:'Orbitron','Segoe UI',sans-serif; font-weight:700; font-size:10.5px; letter-spacing:1px; text-transform:uppercase;"
        " text-align:center; white-space:nowrap; overflow:hidden;"
        " background:linear-gradient(90deg,#02101f 0%,#061d38 55%,#02101f 100%);"
        " box-shadow:0 0 3px var(--c), 0 0 9px color-mix(in srgb, var(--c) 30%, transparent), inset 0 0 8px color-mix(in srgb, var(--c) 18%, transparent); }"
        ".app-link:hover, .app-link:visited, .app-link:active { color:#fff !important; text-decoration:none !important; }"
        ".app-link:hover { box-shadow:0 0 4px var(--c), 0 0 14px color-mix(in srgb, var(--c) 40%, transparent), inset 0 0 10px color-mix(in srgb, var(--c) 25%, transparent); }"
        ".app-link span { color:#f0faff !important; text-shadow:0 0 3px color-mix(in srgb, var(--c) 70%, transparent); }"
        ".st-key-tools_front button, .st-key-tools_hide button {"
        " position:relative !important; display:flex !important; align-items:center !important; justify-content:flex-start !important;"
        " width:fit-content !important; height:46px !important; min-height:46px !important; padding:0 26px 0 58px !important; margin:0 !important;"
        " background:linear-gradient(90deg,#02101f 0%,#061d38 55%,#02101f 100%) !important; border:2px solid #1e9bff !important; border-radius:999px !important;"
        " color:#f0faff !important; font-family:'Orbitron','Segoe UI',sans-serif !important; font-weight:700 !important; font-size:11px !important;"
        " letter-spacing:1.5px !important; text-transform:uppercase !important; white-space:nowrap !important;"
        " box-shadow:0 0 3px #1e9bff, 0 0 9px rgba(30,155,255,.3), inset 0 0 8px rgba(30,155,255,.18) !important; }"
        ".st-key-tools_front button > div, .st-key-tools_front button p, .st-key-tools_hide button > div, .st-key-tools_hide button p"
        " { margin:0 !important; width:auto !important; justify-content:flex-start !important; text-align:left !important; color:inherit !important; font:inherit !important; letter-spacing:inherit !important; }"
        ".st-key-tools_front button::before { content:'🛠'; position:absolute; left:4px; top:50%; transform:translateY(-50%); width:36px; height:36px; box-sizing:border-box;"
        " border-radius:50%; border:2px solid #1e9bff; display:flex; align-items:center; justify-content:center;"
        " background:radial-gradient(circle, #0a2a4a 0%, #05080f 85%); box-shadow:0 0 6px #1e9bff, inset 0 0 8px rgba(30,155,255,.45);"
        " font-size:15px; line-height:1; font-family:'Segoe UI Emoji','Noto Color Emoji',sans-serif; }"
        ".st-key-tools_front button::after { content:''; position:absolute; left:46px; top:50%; transform:translateY(-50%); width:2px; height:28px;"
        " background:linear-gradient(#1e9bff,#8fd3ff); box-shadow:0 0 6px #1e9bff; }"
        ".st-key-tools_hide, .st-key-tools_hide [data-testid='stElementContainer'], .st-key-tools_hide button { width:100% !important; }"
        ".st-key-tools_hide button { justify-content:center !important; padding:0 18px !important; }"
        ".st-key-tools_hide button > div, .st-key-tools_hide button p { justify-content:center !important; text-align:center !important; width:100% !important; }"
        ".st-key-tools_front button:hover, .st-key-tools_hide button:hover { filter:brightness(1.2) !important; }"
        "@media (max-width:768px){"
        ".st-key-tools_outer { height:auto !important; width:100% !important; margin:10px 0 4px !important; }"
        ".st-key-tools_back { position:relative !important; top:auto !important; left:auto !important; width:100% !important; min-width:0 !important; max-width:100% !important; height:auto !important; }"
        "}"
        + (".st-key-tools_front { display:none !important; }" if flipped else ".st-key-tools_back { display:none !important; }")
        + ""
        "</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="tools_outer"):
        with st.container(key="tools_front"):
            st.button("TOOLS", key="tools_show_btn", on_click=_toggle_tools_flip, use_container_width=True)
        with st.container(key="tools_back"):
            st.markdown("<div class='tools-title'>Tools</div>", unsafe_allow_html=True)
            for ico, label, url, bg in apps:
                st.markdown(
                    f'<a class="app-link" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" style="--c:{bg}">'
                    f"<span>{label}</span></a>",
                    unsafe_allow_html=True,
                )
            with st.container(key="tools_hide"):
                st.button("OCULTAR", key="tools_hide_btn", on_click=_toggle_tools_flip, use_container_width=True)


def apply_filters(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    checkout = str(st.query_params.get("checkout_filtro", ""))
    arrival_day = str(st.query_params.get("fecha_date", ""))
    search = st.session_state.get("global_search", "").strip()
    filters: dict[str, str] = {}
    result = df.copy()

    if checkout:
        result = result[result["check_out"] == checkout]
        filters["checkout"] = checkout
    if arrival_day:
        selected = date_from_filter(arrival_day)
        if selected:
            formatted = selected.strftime("%B %d, %Y")
            result = result[result["check_in"] == formatted]
            filters["arrival"] = formatted
    if search:
        text = search.lower()
        mask = result.astype(str).apply(
            lambda row: row.str.lower().str.contains(text, na=False).any(), axis=1
        )
        result = result[mask]
        filters["search"] = search
    return result, filters


# Categorías del panel "Guest categories" (incluye RELAXURY, que tiene su
# propia barra debajo del grid pero comparte la misma lógica de click).
CATEGORY_CHART_COLORS: dict[str, str] = {
    category: CATEGORY_COLORS[category]
    for category in (
        "VIP", "BIRTHDAY", "HONEYMOON", "BABYMOON", "ANNIVERSARY",
        "TEAM MEMBER", "LEISURE", "RELAXURY",
    )
}

# Categorías especiales que "consumen" una reserva (todas menos LEISURE, que
# es la categoría "sobrante": todo lo que no calzó con ninguna otra).
_SPECIAL_CATEGORIES = ["VIP", "BIRTHDAY", "HONEYMOON", "BABYMOON", "ANNIVERSARY", "RELAXURY", "TEAM MEMBER"]


def category_match_mask(df: pd.DataFrame, category: str) -> pd.Series:
    """Devuelve la máscara booleana de las filas de `df` que pertenecen a
    `category`, con la misma lógica usada para contar en el panel de
    Guest categories — así el popup de detalle siempre calza con el número
    mostrado en la tarjeta."""
    if df.empty:
        return pd.Series([], dtype=bool)

    info = df["info"].fillna("").astype(str).str.upper() if "info" in df.columns else pd.Series([""] * len(df), index=df.index)

    if category == "LEISURE":
        has_special = info.apply(lambda text: any(cat in text for cat in _SPECIAL_CATEGORIES) if pd.notna(text) else False)
        has_special = has_special.fillna(False).astype(bool)
        return ~has_special

    if category == "RELAXURY":
        # RELAXURY puede aparecer en cualquier columna (no solo INFORMATION),
        # igual que el conteo ya usado en el dashboard y la tira inferior.
        return df.astype(str).apply(lambda column: column.str.upper().str.contains("RELAXURY", na=False)).any(axis=1)

    return info.str.contains(category, na=False)


CATEGORY_CHART_ICONS = {
    "VIP": "💎",
    "BIRTHDAY": "🎂",
    "HONEYMOON": "💍",
    "BABYMOON": "🍼",
    "ANNIVERSARY": "📅",
    "TEAM MEMBER": "👥",
    "LEISURE": "🌴",
    "RELAXURY": "🧘",
}


def render_relaxury_card(count: int, max_count: int) -> None:
    """RELAXURY con el mismo estilo de tarjeta que Guest Categories."""
    color = "#f472b6"
    pct = max(4, min(100, round(count / max(max_count, 1) * 100)))
    with st.container(key="catbtn_RELAXURY_strip"):
        st.markdown(
            f'<div class="category-card" style="--category-color:{color};background:linear-gradient(135deg,{color}24 0%,#0b0b0b 85%);border:1px solid {color}55;">'
            f'<div class="cc-row">'
            f'<div class="cc-icon" style="background:{color}22;border:1px solid {color}66;box-shadow:0 0 12px {color}40;">🧘</div>'
            f'<div class="cc-main"><div class="cc-label">RELAXURY</div>'
            f'<div class="cc-track"><div class="cc-fill" style="width:{pct}%;background:linear-gradient(90deg,{color}88,{color});box-shadow:0 0 8px {color}88;"></div></div></div>'
            f'<div class="cc-count"><span>{count}</span><svg class="cc-person" width="14" height="14" viewBox="0 0 24 24" style="fill:#00e5ff;filter:drop-shadow(0 0 4px rgba(0,229,255,.7));"><circle cx="12" cy="7.5" r="4.5"/><path d="M3.5 21.5c0-4.9 3.8-8 8.5-8s8.5 3.1 8.5 8z"/></svg></div>'
            f'</div></div>',
            unsafe_allow_html=True,
        )
        clicked = st.button("📊", key="do_open_cat_RELAXURY_strip")
    if clicked:
        st.session_state["category_detail_name"] = "RELAXURY"
        st.session_state["open_category_detail"] = True
        st.query_params["skip_splash"] = "1"
        st.rerun()
    st.markdown(
        """
        <style>
        .st-key-catbtn_RELAXURY_strip { position:relative !important; min-height:54px !important; }
        .st-key-catbtn_RELAXURY_strip [data-testid="stVerticalBlock"] { gap:0 !important; }
        .st-key-do_open_cat_RELAXURY_strip {
            position:absolute !important; top:50% !important; right:36px !important; transform:translateY(-50%) !important;
            width:24px !important; height:24px !important; z-index:5 !important; margin:0 !important;
        }
        .st-key-do_open_cat_RELAXURY_strip button {
            width:24px !important; height:24px !important; min-height:24px !important; padding:0 !important;
            background:transparent !important; border:none !important; color:transparent !important;
            font-size:1px !important; line-height:1 !important; box-shadow:none !important; cursor:pointer !important;
        }
        .st-key-do_open_cat_RELAXURY_strip button:hover { background:#f472b626 !important; border-radius:50% !important; }
        .st-key-do_open_cat_RELAXURY_strip [data-testid="stTooltipIcon"] { display:none !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_category_chart(df: pd.DataFrame) -> None:
    # Todas las categorías del grid (8 tarjetas iguales, 2 filas de 4).
    chart_categories = dict(CATEGORY_CHART_COLORS)

    with st.container(key="category_chart_panel"):
        st.markdown('<div class="category-chart-title">Guest Categories</div>', unsafe_allow_html=True)

        counts: dict[str, int] = {}
        for category in chart_categories:
            counts[category] = int(category_match_mask(df, category).sum())
        max_count = max(counts.values()) if counts and max(counts.values()) > 0 else 1

        items = list(chart_categories.items())
        # Dos filas de cuatro columnas iguales.
        row1 = st.columns(4, gap="small")
        row2 = st.columns(4, gap="small")
        slots = list(row1) + list(row2)

        style_rules = []
        for (category, color), col in zip(items, slots):
            slug = re.sub(r"[^A-Z0-9]+", "_", category.upper())
            count = counts[category]
            pct = max(4, min(100, round(count / max_count * 100)))
            with col:
                with st.container(key=f"catcard_{slug}"):
                    icon = CATEGORY_CHART_ICONS.get(category, "•")
                    st.markdown(
                        f'<div class="category-card" style="--category-color:{color};background:linear-gradient(135deg,{color}24 0%,#0b0b0b 85%);border:1px solid {color}55;">'
                        f'<div class="cc-row">'
                        f'<div class="cc-icon" style="background:{color}22;border:1px solid {color}66;box-shadow:0 0 12px {color}40;">{icon}</div>'
                        f'<div class="cc-main"><div class="cc-label">{category}</div>'
                        f'<div class="cc-track"><div class="cc-fill" style="width:{pct}%;background:linear-gradient(90deg,{color}88,{color});box-shadow:0 0 8px {color}88;"></div></div></div>'
                        f'<div class="cc-count"><span>{count}</span><svg class="cc-person" width="14" height="14" viewBox="0 0 24 24" style="fill:#00e5ff;filter:drop-shadow(0 0 4px rgba(0,229,255,.7));"><circle cx="12" cy="7.5" r="4.5"/><path d="M3.5 21.5c0-4.9 3.8-8 8.5-8s8.5 3.1 8.5 8z"/></svg></div>'
                        f'</div></div>',
                        unsafe_allow_html=True,
                    )
                    clicked = st.button("📊", key=f"do_open_cat_{slug}")
                if clicked:
                    st.session_state["category_detail_name"] = category
                    st.session_state["open_category_detail"] = True
                    st.query_params["skip_splash"] = "1"
                    st.rerun()
            style_rules.append(
                f'.st-key-catcard_{slug} {{ position:relative !important; min-height:54px !important; }}'
                f'.st-key-catcard_{slug} [data-testid="stVerticalBlock"] {{ gap:0 !important; }}'
                f'.st-key-do_open_cat_{slug} {{'
                f' position:absolute !important; top:50% !important; right:36px !important; transform:translateY(-50%) !important;'
                f' width:24px !important; height:24px !important; z-index:5 !important; margin:0 !important;}}'
                f'.st-key-do_open_cat_{slug} button {{'
                f' width:24px !important; height:24px !important; min-height:24px !important; padding:0 !important;'
                f' background:transparent !important; border:none !important; color:transparent !important;'
                f' font-size:1px !important; line-height:1 !important; box-shadow:none !important; cursor:pointer !important;}}'
                f'.st-key-do_open_cat_{slug} button:hover {{'
                f' background:#00e5ff26 !important; border-radius:50% !important;}}'
                f'.st-key-do_open_cat_{slug} [data-testid="stTooltipIcon"] {{ display:none !important; }}'
            )
        st.markdown("<style>" + "".join(style_rules) + "</style>", unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# Vistas secundarias
# -----------------------------------------------------------------------------

def render_back_link() -> None:
    current = {k: v for k, v in st.query_params.items()}
    current.pop("action", None)
    current.pop("sel_id", None)
    current["skip_splash"] = "1"
    back_url = "?" + urlencode(current) if current else "?"
    st.markdown(
        f'<a class="action-link" href="{back_url}" target="_self" style="background:#2a2a2a;max-width:185px">REGRESAR A LA TABLA</a>',
        unsafe_allow_html=True,
    )


INFORMATION_CATEGORY_NONE = "— Sin categoría —"
INFORMATION_CATEGORY_OPTIONS = [
    INFORMATION_CATEGORY_NONE,
    "BLUE",
    "GOLD",
    "SILVER",
    "DIAMOND",
    "VIP",
    "VIP 1",
    "VIP 2",
    "VIP 3",
    "VIP 4",
    "VIP 5",
    "BIRTHDAY",
    "HONEYMOON",
    "BABYMOON",
    "ANNIVERSARY",
    "TEAM MEMBER",
    "EXPEDIA",
    "RELAXURY",
    "LEISURE",
]


def split_information_category(value: object) -> tuple[str, str]:
    """Separa una categoría inicial de las notas guardadas en INFORMATION."""
    raw = "" if value is None else str(value).strip()
    if not raw:
        return INFORMATION_CATEGORY_NONE, ""

    prefixes = [(category, category) for category in INFORMATION_CATEGORY_OPTIONS[1:]]
    prefixes.extend([
        ("CUMPLEAÑOS", "BIRTHDAY"),
        ("CUMPLEANOS", "BIRTHDAY"),
        ("CUMPLE", "BIRTHDAY"),
        ("LUNA DE MIEL", "HONEYMOON"),
        ("ANIVERSARIO", "ANNIVERSARY"),
        ("STAFF", "TEAM MEMBER"),
        ("EMPLOYEE", "TEAM MEMBER"),
    ])

    for prefix, category in sorted(prefixes, key=lambda item: len(item[0]), reverse=True):
        if prefix.startswith("VIP ") and prefix[-1:].isdigit():
            prefix_pattern = r"VIP[\s-]*" + prefix[-1]
        else:
            prefix_pattern = r"[\s-]+".join(re.escape(part) for part in prefix.split())
        match = re.match(
            rf"^\s*\|?\s*{prefix_pattern}(?:\s*(?:\||:|–|—|-)\s*|\s+|$)",
            raw,
            flags=re.IGNORECASE,
        )
        if match:
            return category, raw[match.end():].strip()

    return INFORMATION_CATEGORY_NONE, raw


def compose_information(category: str, notes: str) -> str:
    """Guarda la categoría con una barra inicial y conserva el texto de información."""
    clean_notes = str(notes or "").strip()
    if category == INFORMATION_CATEGORY_NONE:
        return clean_notes
    if clean_notes:
        return f"|{category} | {clean_notes}"
    return f"|{category}"


def _apply_information_category(text_key: str, category_key: str) -> None:
    """Inserta o cambia la categoría seleccionada directamente en INFORMATION."""
    current_text = str(st.session_state.get(text_key, "") or "").strip()
    category = st.session_state.get(category_key, INFORMATION_CATEGORY_NONE)
    existing_category, notes = split_information_category(current_text)

    if category == INFORMATION_CATEGORY_NONE:
        updated_text = notes if existing_category != INFORMATION_CATEGORY_NONE else current_text
    else:
        preserved_text = notes if existing_category != INFORMATION_CATEGORY_NONE else current_text
        updated_text = compose_information(category, preserved_text)

    st.session_state[text_key] = updated_text


def _new_reservation_form(context: str = "page") -> None:
    """Formulario de nueva reserva, reutilizable en pagina o en popup."""
    eta_options = generate_eta_options()
    version_key = f"new_reservation_form_version_{context}"
    version = st.session_state.get(version_key, 0)
    field_key = lambda field: f"new_reservation_{context}_{version}_{field}"

    r1 = st.columns(3)
    eta = r1[0].selectbox("ETA", options=eta_options, index=0, key=field_key("eta"))
    name = r1[1].text_input("Name *", placeholder="Guest name", key=field_key("name"))
    qty = r1[2].number_input(
        "QTY (adultos,niños)", min_value=0.0, step=0.1, format="%.1f",
        value=0.0, key=field_key("qty"),
    )
    r2 = st.columns(3)
    room = r2[0].text_input("Room", placeholder="101", key=field_key("room"))
    email = r2[1].text_input("Email", placeholder="guest@email.com", key=field_key("email"))
    res_number = r2[2].text_input("Reservation #", placeholder="RES-001", key=field_key("res_number"))
    r3 = st.columns(3)
    check_in = r3[0].date_input("Check In", key=field_key("check_in"))
    check_out = r3[1].date_input(
        "Check Out", value=ahora_cr().date() + timedelta(days=1), key=field_key("check_out")
    )
    phone = r3[2].text_input("Phone", placeholder="+1 555 0000", key=field_key("phone"))
    r4 = st.columns(3)
    rate = r4[0].text_input("Rate", placeholder="$250", key=field_key("rate"))
    ird = r4[1].text_input("IRD", key=field_key("ird"))
    hsk = r4[2].text_input("HSK", key=field_key("hsk"))
    info_row = st.columns([3, 1.5])
    info_text_key = field_key("information")
    info_category_key = field_key("information_category")
    info_category = info_row[1].selectbox(
        "Categoría",
        options=INFORMATION_CATEGORY_OPTIONS,
        key=info_category_key,
        on_change=_apply_information_category,
        args=(info_text_key, info_category_key),
    )
    info_text = info_row[0].text_input(
        "Information",
        placeholder="Amenidades, preferencias u otros detalles",
        key=info_text_key,
    )
    trans = st.text_input("Transportation", key=field_key("trans"))
    submitted = st.button(
        "Guardar Cambios", type="primary", use_container_width=True, key=field_key("save")
    )

    if submitted:
        if not name.strip():
            st.error("El nombre del huésped es obligatorio.")
            return
        if check_out < check_in:
            st.error("La fecha de check-out no puede ser anterior al check-in.")
            return
        qty_val = float(qty)
        insertar_reserva({
            "eta": eta if eta != "-- Sin hora --" else "", "name": name.strip(), "qty": qty_val,
            "room": normalizar_room(room), "email": email.strip(), "check_in": check_in.strftime("%B %d, %Y"),
            "check_out": check_out.strftime("%B %d, %Y"), "res_number": res_number.strip(),
            "phone": phone.strip(), "info": info_text.strip(),
            "ird": ird.strip(), "hsk": hsk.strip(),
            "rate": normalizar_rate(rate), "trans": trans.strip(),
        })
        st.success("Reservación guardada correctamente.")
        st.session_state[version_key] = version + 1
        clear_page()


@st.dialog("➕ Nueva Reservación", width="large")
def new_reservation_dialog() -> None:
    """Popup flotante para crear una reserva sin salir del dashboard."""
    _new_reservation_form("dialog")
    if st.button("Cerrar", use_container_width=True, key="close_new_dialog"):
        version_key = "new_reservation_form_version_dialog"
        st.session_state[version_key] = st.session_state.get(version_key, 0) + 1
        st.rerun()


def render_new_reservation() -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Nueva Reservación")
    render_back_link()
    _new_reservation_form("page")


def _edit_reservation_form(reservation: dict, context: str = "page") -> None:
    """Formulario de edicion, reutilizable en pagina o en popup."""
    check_in_default = parse_fecha(reservation.get("check_in")) or ahora_cr()
    check_out_default = parse_fecha(reservation.get("check_out")) or ahora_cr() + timedelta(days=1)
    qty_default = pd.to_numeric(reservation.get("qty", 0), errors="coerce")
    qty_default = 0.0 if pd.isna(qty_default) else float(qty_default)
    info_category_default, info_notes_default = split_information_category(reservation.get("info", ""))
    info_category_index = INFORMATION_CATEGORY_OPTIONS.index(info_category_default)
    # ETA ahora se edita con el mismo selector de horas (cada 30 min,
    # formato 12h AM/PM) que ya usaba "Nueva Reservación", en vez de un
    # cuadro de texto libre — evita horas mal escritas y hace que calce con
    # lo que se importa desde el Excel.
    eta_options = generate_eta_options()
    eta_index = parse_eta_index(str(reservation.get("eta", "")), eta_options)
    recognition_available = recognition_column_available()
    reservation_id = reservation.get("id", "selected")
    version_key = f"edit_reservation_form_version_{context}_{reservation_id}"
    version = st.session_state.get(version_key, 0)
    field_key = lambda field: f"edit_reservation_{context}_{reservation_id}_{version}_{field}"

    # Estilo del botón VIP Alert (rojo, para que no se confunda con Guardar).
    st.markdown(
        """
        <style>
        [class*="st-key-vip_alert_btn_"] button {
            background:#7f1d1d !important; border:1px solid #f43f5e !important;
            color:#ffffff !important; font-weight:800 !important;
            min-height:44px !important; letter-spacing:0.6px !important;
        }
        [class*="st-key-vip_alert_btn_"] button:hover {
            background:#f43f5e !important; color:#fff !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Recognition y VIP Alert van fuera del st.form y uno al lado del otro: un
    # botón dentro de un form sólo puede ser un submit, así que el popup de
    # VIP Alert no podría abrirse desde adentro. El valor del checkbox se
    # sigue leyendo igual al guardar, vía session_state (misma key de antes).
    recognition_key = f"recognition_{context}_{reservation_id}"
    reconocimiento_col, vip_col = st.columns([3, 1])
    with reconocimiento_col:
        recognition = st.checkbox(
            "Recognition",
            value=is_recognition_marked(reservation.get(RECOGNITION_COLUMN, False)),
            key=recognition_key,
            disabled=not recognition_available,
        )
        st.caption("Marca esta casilla para guardar al huésped en tu lista de Recognition.")
        if not recognition_available:
            st.caption(
                "Para guardar esta marca, primero agrega la columna `recognition` "
                "en Supabase usando `supabase/migrations/20261004_add_recognition_to_huespedes.sql`."
            )
    with vip_col:
        if st.button(
            "🚨 VIP Alert",
            use_container_width=True,
            key=f"vip_alert_btn_{context}_{reservation_id}",
            help="Llena los datos del VIP Alert y descarga el Word.",
        ):
            st.session_state["vip_alert_prefill"] = _vip_alert_prefill(reservation)
            st.session_state.pop("vip_alert_doc", None)
            st.session_state["open_vip_alert"] = True
            _app_rerun()

    first = st.columns(4)
    eta = first[0].selectbox("ETA", options=eta_options, index=eta_index, key=field_key("eta"))
    name = first[1].text_input("Nombre *", value=str(reservation.get("name", "")), key=field_key("name"))
    qty = first[2].number_input(
        "Huéspedes", min_value=0.0, step=0.1, format="%.1f",
        value=float(qty_default), key=field_key("qty"),
    )
    room = first[3].text_input(
        "Habitación", value=str(reservation.get("room", "")), key=field_key("room")
    )
    second = st.columns(4)
    email = second[0].text_input("Email", value=str(reservation.get("email", "")), key=field_key("email"))
    check_in = second[1].date_input(
        "Check-in", value=check_in_default.date(), key=field_key("check_in")
    )
    check_out = second[2].date_input(
        "Check-out", value=check_out_default.date(), key=field_key("check_out")
    )
    res_number = second[3].text_input(
        "Reservation #", value=str(reservation.get("res_number", "")), key=field_key("res_number")
    )
    third = st.columns([1.15, 2.1, 1.3, 1.15, 1.15])
    phone = third[0].text_input(
        "Teléfono", value=str(reservation.get("phone", "")), key=field_key("phone")
    )
    info_text_key = field_key("information")
    info_category_key = field_key("information_category")
    info_text = third[1].text_input(
        "Information",
        value=str(reservation.get("info", "") or ""),
        key=info_text_key,
    )
    info_category = third[2].selectbox(
        "Categoría",
        options=INFORMATION_CATEGORY_OPTIONS,
        index=info_category_index,
        key=info_category_key,
        on_change=_apply_information_category,
        args=(info_text_key, info_category_key),
    )
    ird = third[3].text_input(
        "IRD", value=str(reservation.get("ird", "")), key=field_key("ird")
    )
    hsk = third[4].text_input(
        "HSK", value=str(reservation.get("hsk", "")), key=field_key("hsk")
    )
    fourth = st.columns(2)
    rate = fourth[0].text_input("Rate", value=str(reservation.get("rate", "")), key=field_key("rate"))
    trans = fourth[1].text_input(
        "Transportation", value=str(reservation.get("trans", "")), key=field_key("trans")
    )
    submitted = st.button(
        "GUARDAR CAMBIOS", use_container_width=True, key=field_key("save")
    )

    if submitted:
        if not name.strip():
            st.error("El nombre del huésped es obligatorio.")
            return
        if check_out < check_in:
            st.error("La fecha de check-out no puede ser anterior al check-in.")
            return
        update_data = {
            "eta": eta if eta != "-- Sin hora --" else "", "name": name.strip(), "qty": float(qty), "room": normalizar_room(room),
            "email": email.strip(), "check_in": check_in.strftime("%B %d, %Y"),
            "check_out": check_out.strftime("%B %d, %Y"), "res_number": res_number.strip(),
            "phone": phone.strip(), "info": info_text.strip(),
            "ird": ird.strip(), "hsk": hsk.strip(),
            "rate": normalizar_rate(rate), "trans": trans.strip(),
        }
        if recognition_available:
            update_data[RECOGNITION_COLUMN] = bool(recognition)
        actualizar_reserva(reservation["id"], update_data)
        st.success("Reserva actualizada correctamente.")
        st.session_state[version_key] = version + 1
        clear_page()


@st.dialog("✏️ Editar Reservación", width="large")
def edit_reservation_dialog() -> None:
    """Popup flotante de edicion sobre el dashboard."""
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva de la tabla antes de editar.")
        if st.button("Cerrar", use_container_width=True, key="close_edit_dialog_empty"):
            st.rerun()
        return

    st.markdown(
        '<div style="color:#D4AF37;font:800 12px/1.2 \'Segoe UI\',sans-serif;letter-spacing:1.4px;'
        'text-transform:uppercase;margin-bottom:10px;">'
        f'{safe_text(reservation.get("name", ""))} &nbsp;·&nbsp; Room {safe_text(reservation.get("room", "—"))}</div>',
        unsafe_allow_html=True,
    )
    _edit_reservation_form(reservation, "dialog")
    if st.button("Cerrar", use_container_width=True, key="close_edit_dialog"):
        st.rerun()


def render_edit_reservation() -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva de la tabla antes de editar.")
        render_back_link()
        return
    st.subheader(f"Editar reservación· {safe_text(reservation.get('name', ''))}")
    render_back_link()
    _edit_reservation_form(reservation, "page")


@st.dialog("🔢 Contador", width="small")
def shared_counter_dialog() -> None:
    """Contador global con un único valor entero persistido en Supabase."""
    st.caption("Un número compartido por el equipo · mínimo 0 · máximo 100")
    try:
        value = load_shared_counter()
    except Exception:
        st.error("No se pudo cargar el contador compartido.")
        st.caption(
            "Aplica esta migración en el SQL Editor de Supabase y vuelve a intentarlo:"
        )
        st.code("supabase/migrations/20261020_add_shared_counter.sql")
        st.button("🔄 REINTENTAR", use_container_width=True, key="retry_shared_counter")
        return

    error_message = st.session_state.get("shared_counter_error")
    if error_message:
        st.warning(error_message)

    st.markdown(
        "<div style='text-align:center;font-size:0.85rem;opacity:0.75;"
        "letter-spacing:0.08em;margin-top:4px'>CONTADOR</div>"
        f"<div style='text-align:center;font-size:3.6rem;font-weight:800;"
        f"line-height:1.1;margin:2px 0 10px;color:#00E5FF;"
        f"text-shadow:0 0 14px rgba(0,229,255,.6)'>{value}</div>",
        unsafe_allow_html=True,
    )
    down_col, up_col = st.columns(2)
    down_col.button(
        "⬇️ Bajar",
        use_container_width=True,
        disabled=value <= 0,
        on_click=_shared_counter_step,
        args=(-1,),
        key="shared_counter_down",
    )
    up_col.button(
        "⬆️ Subir",
        use_container_width=True,
        disabled=value >= 100,
        on_click=_shared_counter_step,
        args=(1,),
        key="shared_counter_up",
    )
    _, reset_col, _ = st.columns([1, 1, 1])
    reset_col.button(
        "🔄",
        help="Poner en 0 (para todo el equipo)",
        use_container_width=True,
        disabled=value <= 0,
        on_click=_shared_counter_reset,
        key="shared_counter_reset",
    )


CHECKIN_COLUMN = "checked_in"


@st.cache_data(ttl=30, show_spinner=False)
def checkin_column_available() -> bool:
    """Detecta si Supabase ya tiene la columna `checked_in` en `huespedes`."""
    try:
        supabase.table(TABLE_NAME).select(CHECKIN_COLUMN).limit(1).execute()
        return True
    except Exception:
        return False


def actualizar_checkin(reservation_id: object, marked: bool) -> None:
    supabase.table(TABLE_NAME).update({CHECKIN_COLUMN: bool(marked)}).eq("id", reservation_id).execute()
    st.cache_data.clear()


def _toggle_checkin(reservation_id: object) -> None:
    """Callback del checkbox: guarda en Supabase el nuevo estado de la reserva."""
    marked = bool(st.session_state.get(f"checkin_chk_{reservation_id}", False))
    try:
        actualizar_checkin(reservation_id, marked)
    except Exception:
        st.session_state["checkin_dia_error"] = "No se pudo guardar el check-in. Intenta de nuevo."
    else:
        st.session_state.pop("checkin_dia_error", None)


def _solo_fecha(value: object) -> date | None:
    parsed = parse_fecha(value)
    if parsed is None:
        return None
    return parsed.date() if isinstance(parsed, datetime) else parsed


def limpiar_checkins_pasados() -> None:
    """Desmarca el check-in de las reservas cuya fecha de llegada ya pasó.

    Las marcas solo duran el día de la llegada: al abrir el popup en otro día,
    las reservas de días anteriores vuelven a quedar sin marcar en Supabase.
    """
    hoy = ahora_cr().date()
    df = cargar_reservaciones()
    if df.empty or "check_in" not in df.columns or CHECKIN_COLUMN not in df.columns:
        return
    marcadas = df[df[CHECKIN_COLUMN].map(is_recognition_marked)]
    ids = [
        rid for rid, check_in in zip(marcadas["id"], marcadas["check_in"])
        if (fecha := _solo_fecha(check_in)) is not None and fecha < hoy
    ]
    if ids:
        supabase.table(TABLE_NAME).update({CHECKIN_COLUMN: False}).in_("id", ids).execute()
        st.cache_data.clear()


CHECKIN_CAL_CSS = """
<style>
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_"] button {
    min-height:34px !important; padding:2px 0 !important;
    font-size:11px !important; border-radius:8px !important;
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_hit_"] button {
    background:#3a2c00 !important; border:1px solid #D4AF37 !important;
    color:#FFD24A !important; font-weight:800 !important;
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_hit_"] button:hover {
    background:#D4AF37 !important; border-color:#FFE9A8 !important;
    color:#1C1300 !important; transform:scale(1.06);
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_miss_"] button {
    background:#0d0d0d !important; border:1px solid #1c1c1c !important;
    color:#5f7286 !important; font-weight:600 !important;
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_miss_"] button:hover {
    border-color:#2c3a48 !important; color:#8ca4ba !important;
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_today_"] button {
    background:#06171c !important; border:1px solid #00e5ff !important;
    color:#00e5ff !important; font-weight:800 !important;
}
div[data-testid="stDialog"]:not(#_ck) [class*="st-key-checkin_cal_sel_"] button {
    background:#00e5ff !important; border:1px solid #00e5ff !important;
    color:#00151d !important; font-weight:900 !important;
}
.checkin-cal-head {
    display:flex; align-items:center; justify-content:center; min-height:30px;
    color:#c9e4ef; font-size:11px; font-weight:900; text-transform:uppercase;
    letter-spacing:0.9px; padding:4px 0 10px; margin-bottom:4px;
}
.checkin-cal-pad { height:34px; }
</style>
"""


def _checkin_set_day(dia: date) -> None:
    """Al hacer clic en un día del almanaque de check-in, lo deja seleccionado."""
    st.session_state["checkin_dia_fecha"] = dia


def _checkin_shift_month(meses: int) -> None:
    base = st.session_state.get("checkin_cal_mes") or ahora_cr().date().replace(day=1)
    total = base.year * 12 + (base.month - 1) + meses
    st.session_state["checkin_cal_mes"] = date(total // 12, total % 12 + 1, 1)


def _checkin_go_current_month() -> None:
    st.session_state["checkin_cal_mes"] = ahora_cr().date().replace(day=1)


def _render_checkin_calendar(counts: dict, seleccionada: date, hoy: date) -> None:
    """Almanaque mensual: los días con check-ins van en dorado con su cantidad.
    Al hacer clic en un día se muestran las reservas de ese día."""
    st.markdown(CHECKIN_CAL_CSS, unsafe_allow_html=True)

    mes = st.session_state.get("checkin_cal_mes") or seleccionada.replace(day=1)
    mes = mes.replace(day=1)
    st.session_state["checkin_cal_mes"] = mes

    t, p, h, n = st.columns([3, 1, 1, 1])
    t.markdown(
        "<div style='color:#D4AF37;font:800 15px/2.1 Segoe UI,sans-serif;"
        "letter-spacing:1px;text-transform:uppercase;'>"
        f"{mes.strftime('%B %Y')}</div>",
        unsafe_allow_html=True,
    )
    p.button("◀", key="checkin_cal_prev", use_container_width=True, help="Mes anterior",
             on_click=_checkin_shift_month, args=(-1,))
    h.button("●", key="checkin_cal_go_today", use_container_width=True, help="Mes actual",
             on_click=_checkin_go_current_month)
    n.button("▶", key="checkin_cal_next", use_container_width=True, help="Mes siguiente",
             on_click=_checkin_shift_month, args=(1,))

    for columna, etiqueta in zip(st.columns(7), ("Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb")):
        columna.markdown(f"<div class='checkin-cal-head'>{etiqueta}</div>", unsafe_allow_html=True)

    dias_del_mes = (mes + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    desplazamiento = (mes.weekday() + 1) % 7
    semanas = math.ceil((desplazamiento + dias_del_mes.day) / 7)

    for semana in range(semanas):
        for posicion, columna in enumerate(st.columns(7)):
            numero = semana * 7 + posicion - desplazamiento + 1
            with columna:
                if numero < 1 or numero > dias_del_mes.day:
                    st.markdown("<div class='checkin-cal-pad'></div>", unsafe_allow_html=True)
                    continue
                dia = mes.replace(day=numero)
                llegadas = counts.get(dia, 0)
                if dia == seleccionada:
                    prefijo = "checkin_cal_sel_"
                    ayuda = f"{llegadas} check-in(s) · día seleccionado"
                elif llegadas:
                    prefijo = "checkin_cal_hit_"
                    ayuda = f"{llegadas} reserva{'s' if llegadas != 1 else ''} · clic para ver"
                elif dia == hoy:
                    prefijo = "checkin_cal_today_"
                    ayuda = "Hoy · sin reservas"
                else:
                    prefijo = "checkin_cal_miss_"
                    ayuda = "Sin reservas"
                st.button(
                    f"{numero}·{llegadas}" if llegadas else str(numero),
                    key=f"{prefijo}{dia:%Y%m%d}",
                    help=ayuda,
                    use_container_width=True,
                    on_click=_checkin_set_day,
                    args=(dia,),
                )


@st.dialog("✅ Check-in del día", width="large")
def checkin_dia_dialog() -> None:
    """Marca los check-ins de las reservas que llegan en la fecha elegida."""
    if not checkin_column_available():
        st.warning(
            "Check-in del día necesita una columna booleana en la tabla `huespedes` "
            "para guardar las marcas de forma permanente."
        )
        st.code(
            "ALTER TABLE public.huespedes "
            "ADD COLUMN IF NOT EXISTS checked_in boolean NOT NULL DEFAULT false;",
            language="sql",
        )
        return

    hoy = ahora_cr().date()
    # Solo una vez por día y sesión: si se corriera en cada rerun, desmarcaría
    # de inmediato lo que el usuario marca en fechas pasadas.
    if st.session_state.get("checkin_limpieza_dia") != hoy.isoformat():
        try:
            limpiar_checkins_pasados()
        except Exception:
            st.warning("No se pudieron limpiar los check-ins de días anteriores.")
        st.session_state["checkin_limpieza_dia"] = hoy.isoformat()
    df = cargar_reservaciones()
    counts: dict = {}
    if not df.empty and "check_in" in df.columns:
        for valor in df["check_in"].tolist():
            dia_res = _solo_fecha(valor)
            if dia_res:
                counts[dia_res] = counts.get(dia_res, 0) + 1

    fecha = st.session_state.get("checkin_dia_fecha")
    if not isinstance(fecha, date):
        fecha = hoy
    st.session_state["checkin_dia_fecha"] = fecha

    st.markdown(
        "<div style='color:#8ca4ba;font-size:10px;font-weight:800;letter-spacing:1.2px;"
        "text-align:center;margin-bottom:8px;'>FECHAS CON CHECK-IN · HAZ CLIC EN UN DÍA "
        "PARA VER SUS RESERVAS</div>",
        unsafe_allow_html=True,
    )
    _render_checkin_calendar(counts, fecha, hoy)
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

    if df.empty or "check_in" not in df.columns:
        rows = df.iloc[0:0]
    else:
        rows = df[df["check_in"].map(_solo_fecha) == fecha]
    if CHECKIN_COLUMN not in rows.columns:
        rows = rows.assign(**{CHECKIN_COLUMN: False})

    if rows.empty:
        etiqueta = "Today" if fecha == hoy else fecha.strftime("%d %b %Y")
        st.info(f"No Check-ins for {etiqueta}")
        return

    error_message = st.session_state.get("checkin_dia_error")
    if error_message:
        st.warning(error_message)

    total = len(rows)
    llegados = int(rows[CHECKIN_COLUMN].map(is_recognition_marked).sum())
    pendientes = total - llegados
    pct_llegados = llegados * 100 / total
    pct_pendientes = pendientes * 100 / total

    st.markdown(
        "<div style='display:flex;gap:10px;margin-bottom:12px'>"
        "<div style='flex:1;text-align:center;border:1px solid #1e1e1e;border-radius:8px;padding:8px'>"
        "<div style='color:#8ca4ba;font-size:10px;font-weight:800;letter-spacing:.7px'>RESERVAS</div>"
        f"<div style='color:#dffcff;font-size:22px;font-weight:900'>{total}</div></div>"
        "<div style='flex:1;text-align:center;border:1px solid #00e5ff;border-radius:8px;padding:8px'>"
        "<div style='color:#8ca4ba;font-size:10px;font-weight:800;letter-spacing:.7px'>CON CHECK-IN</div>"
        f"<div style='color:#00e5ff;font-size:22px;font-weight:900'>{pct_llegados:.1f}% ({llegados})</div></div>"
        "<div style='flex:1;text-align:center;border:1px solid #f472b6;border-radius:8px;padding:8px'>"
        "<div style='color:#8ca4ba;font-size:10px;font-weight:800;letter-spacing:.7px'>PENDIENTES</div>"
        f"<div style='color:#f472b6;font-size:22px;font-weight:900'>{pct_pendientes:.1f}% ({pendientes})</div></div>"
        "</div>",
        unsafe_allow_html=True,
    )

    ratios = [0.6, 2.4, 1.0, 0.7, 1.0, 1.4]
    encabezados = ["✔", "NAME", "ROOM", "QTY", "ETA", "RES #"]
    for col, texto in zip(st.columns(ratios), encabezados):
        col.markdown(
            f"<div style='color:#71879a;font-size:10px;font-weight:800;letter-spacing:.7px'>{texto}</div>",
            unsafe_allow_html=True,
        )

    for _, row in rows.iterrows():
        rid = row["id"]
        key = f"checkin_chk_{rid}"
        st.session_state[key] = is_recognition_marked(row.get(CHECKIN_COLUMN, False))
        cols = st.columns(ratios)
        cols[0].checkbox(
            "Check-in",
            key=key,
            on_change=_toggle_checkin,
            args=(rid,),
            label_visibility="collapsed",
        )
        cols[1].markdown(safe_text(row.get("name", "")))
        cols[2].markdown(safe_text(row.get("room", "")))
        cols[3].markdown(safe_text(row.get("qty", "")))
        cols[4].markdown(safe_text(row.get("eta", "")))
        cols[5].markdown(safe_text(row.get("res_number", "")))


@st.dialog("Recognition", width="large")
def recognition_dialog() -> None:
    """Muestra las reservas que están marcadas como huéspedes memorables."""
    if not recognition_column_available():
        st.warning(
            "Recognition necesita una columna booleana en la tabla `huespedes` "
            "para guardar las marcas de forma permanente."
        )
        st.code(
            "ALTER TABLE public.huespedes "
            "ADD COLUMN IF NOT EXISTS recognition boolean NOT NULL DEFAULT false;",
            language="sql",
        )
        st.caption(
            "Ejecuta esta instrucción una sola vez en el SQL Editor de Supabase. "
            "Después de aplicarla, verifica el campo aquí."
        )
        if st.button(
            "🔄 Verificar columna",
            use_container_width=True,
            key="retry_recognition_schema",
        ):
            recognition_column_available.clear()
            cargar_reservaciones.clear()
            st.rerun()
    else:
        reservations = cargar_reservaciones()
        total_count = len(reservations)
        if reservations.empty:
            recognized = reservations
        else:
            recognized = reservations[
                reservations[RECOGNITION_COLUMN].map(is_recognition_marked)
            ]

        recognized_count = len(recognized)
        percentage_label = recognition_percentage_label(
            recognized_count, total_count
        )
        count_column, percentage_column, _ = st.columns([1.2, 0.8, 1.2])
        count_column.caption(
            f"{recognized_count} de {total_count} reservaciones marcadas como Recognition."
        )
        percentage_column.markdown(
            f"""
            <div style="display:flex;justify-content:center;margin:0 auto 8px;">
              <div style="box-sizing:border-box;min-width:154px;height:60px;padding:8px 16px;
                          border:4px solid #08bff4;border-radius:12px;background:#10151c;
                          color:#20c8ff;text-align:center;font:800 24px/1.3 'Segoe UI',sans-serif;
                          box-shadow:0 0 14px rgba(0,191,255,.38);">
                {percentage_label}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if reservations.empty:
            st.info("Todavía no hay reservaciones registradas.")
        else:
            if recognized.empty:
                st.info(
                    "Todavía no hay reservas marcadas. Abre una reserva, activa "
                    "Recognition y guarda los cambios."
                )
            else:
                visible_columns = [
                    ("eta", "ETA"),
                    ("name", "NOMBRE"),
                    ("room", "HABITACIÓN"),
                    ("check_in", "CHECK-IN"),
                    ("check_out", "CHECK-OUT"),
                    ("res_number", "RESERVA"),
                    ("phone", "TELÉFONO"),
                    ("email", "EMAIL"),
                    ("info", "INFORMACIÓN"),
                ]
                view = recognized[
                    [key for key, _ in visible_columns if key in recognized.columns]
                ].rename(
                    columns={
                        key: label
                        for key, label in visible_columns
                        if key in recognized.columns
                    }
                )
                st.dataframe(view, use_container_width=True, hide_index=True)

    if st.button("Cerrar", use_container_width=True, key="close_recognition_dialog"):
        st.rerun()


# -----------------------------------------------------------------------------
# VIP ALERT — popup de captura (no guarda en base) + exportación a Word
# -----------------------------------------------------------------------------

VIP_ALERT_MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

# Cada sección del Word: (título de la banda gris, [(clave, etiqueta)]).
VIP_ALERT_SECTIONS = [
    (
        "BASIC INFORMATION",
        [
            ("client_name", "CLIENT NAME"),
            ("location", "LOCATION"),
            ("arrival", "ARRIVAL"),
            ("departure", "DEPARTURE"),
            ("company", "COMPANY"),
            ("media_agency", "MEDIA | AGENCY"),
            ("concierge", "PERSONAL CONCIERGE IN CHARGE"),
            ("transportation", "TRANSPORTATION"),
            ("pax", "PAX. NUMBER"),
            ("allergies", "ALLERGIES"),
            ("special_requests", "SPECIAL REQUESTS"),
            ("welcome_amenity", "WELCOME AMENITY"),
        ],
    ),
    ("GUEST PREFERENCES", [("notes", "NOTES")]),
    ("RELEVANT INFORMATION", [("perfil", "PERFIL")]),
]


def vip_alert_docx_available() -> bool:
    """Verifica que `python-docx` esté instalado en el entorno de la app."""
    try:
        import docx  # noqa: F401
    except ImportError:
        return False
    return True


def _vip_alert_date_label(value: object) -> str:
    """Devuelve la fecha en el formato corto del formato oficial: `13 Oct`."""
    parsed = value if isinstance(value, (date, datetime)) else parse_fecha(value)
    if isinstance(parsed, datetime):
        parsed = parsed.date()
    if isinstance(parsed, date):
        return f"{parsed.day} {VIP_ALERT_MONTHS[parsed.month - 1]}"
    return str(value or "").strip()


def _vip_alert_prefill(reservation: object) -> dict:
    """Toma lo que ya sabemos de la reserva seleccionada como punto de partida."""
    reservation = reservation if isinstance(reservation, dict) else {}
    qty_raw = pd.to_numeric(reservation.get("qty", 0), errors="coerce")
    qty_label = ""
    if not pd.isna(qty_raw) and float(qty_raw) != 0:
        qty_label = str(int(round(float(qty_raw))))
    return {
        "client_name": str(reservation.get("name", "") or ""),
        "arrival": parse_fecha(reservation.get("check_in")) or ahora_cr(),
        "departure": parse_fecha(reservation.get("check_out")) or ahora_cr() + timedelta(days=1),
        "pax": qty_label,
        "transportation": str(reservation.get("trans", "") or ""),
        "room": str(reservation.get("room", "") or ""),
        "reservation_id": reservation.get("id"),
    }


def build_vip_alert_docx(payload: dict) -> bytes:
    """Arma el documento Word del VIP Alert con el mismo formato de plantilla.

    Estructura: título `VIP ALERT <cliente>`, la línea de Details en negrita,
    el rango de fechas centrado y una tabla de dos columnas con las bandas
    grises de sección (BASIC INFORMATION / GUEST PREFERENCES / RELEVANT
    INFORMATION), igual que el formato que ya usan.
    """
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    LABEL_WIDTH = Inches(2.0)
    VALUE_WIDTH = Inches(4.8)
    GRIS_BANDA = "D9D9D9"

    def sombrear(celda, color: str) -> None:
        tc_pr = celda._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), color)
        tc_pr.append(shd)

    def escribir(celda, texto: object, bold: bool = False, centrado: bool = False) -> None:
        celda.text = ""
        parrafo = celda.paragraphs[0]
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER if centrado else WD_ALIGN_PARAGRAPH.LEFT
        parrafo.paragraph_format.space_after = Pt(2)
        parrafo.paragraph_format.space_before = Pt(2)
        run = parrafo.add_run("" if texto is None else str(texto))
        run.bold = bold
        run.font.name = "Calibri"
        run.font.size = Pt(10.5)

    def linea_centrada(texto: str, size: float, bold: bool, space_after: float) -> None:
        parrafo = document.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        parrafo.paragraph_format.space_after = Pt(space_after)
        parrafo.paragraph_format.space_before = Pt(0)
        run = parrafo.add_run(texto)
        run.bold = bold
        run.font.name = "Calibri"
        run.font.size = Pt(size)

    document = Document()
    seccion = document.sections[0]
    seccion.top_margin = Inches(0.7)
    seccion.bottom_margin = Inches(0.7)
    seccion.left_margin = Inches(0.7)
    seccion.right_margin = Inches(0.7)

    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(0)

    client_name = str(payload.get("client_name", "") or "").strip()
    details = str(payload.get("details", "") or "").strip()
    arrival_label = _vip_alert_date_label(payload.get("arrival"))
    departure_label = _vip_alert_date_label(payload.get("departure"))

    titulo = document.add_paragraph()
    titulo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    titulo.paragraph_format.space_after = Pt(4)
    run_titulo = titulo.add_run("VIP ALERT" + (f" {client_name}" if client_name else ""))
    run_titulo.bold = True
    run_titulo.font.name = "Calibri"
    run_titulo.font.size = Pt(16)

    if details:
        linea_centrada(details, 11.5, True, 12)

    rango = " – ".join(parte for parte in (arrival_label, departure_label) if parte)
    if rango:
        linea_centrada(rango, 11.5, False, 12)

    # Las fechas se muestran en formato corto ("13 Oct") también dentro de la
    # tabla, no como fecha ISO.
    valores = dict(payload)
    valores["arrival"] = arrival_label
    valores["departure"] = departure_label

    filas: list = []
    for titulo_seccion, campos in VIP_ALERT_SECTIONS:
        filas.append(("banda", titulo_seccion))
        for clave, etiqueta in campos:
            filas.append(("campo", etiqueta, valores.get(clave, "")))

    tabla = document.add_table(rows=0, cols=2)
    tabla.style = "Table Grid"
    tabla.alignment = WD_TABLE_ALIGNMENT.CENTER
    tabla.autofit = False

    for fila_def in filas:
        fila = tabla.add_row()
        if fila_def[0] == "banda":
            celda = fila.cells[0].merge(fila.cells[1])
            sombrear(celda, GRIS_BANDA)
            escribir(celda, fila_def[1], bold=True, centrado=True)
        else:
            escribir(fila.cells[0], fila_def[1], bold=True)
            escribir(fila.cells[1], fila_def[2])
        for indice, celda in enumerate(fila.cells):
            celda.width = LABEL_WIDTH if indice == 0 else VALUE_WIDTH
            celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _app_rerun() -> None:
    """Rerun completo de la app.

    Necesario para cambiar de un popup a otro: un `st.rerun()` dentro de un
    dialog solo re-ejecuta el fragmento y el popup nuevo nunca se abriría.
    """
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()


def _fragment_rerun() -> None:
    """Rerun solo del popup actual, sin cerrarlo.

    Un `st.rerun()` normal vuelve a ejecutar toda la app; como la bandera que
    abre el popup ya se consumio, el popup se cerraria. Con scope="fragment"
    se vuelve a dibujar unicamente el contenido del popup y este sigue abierto.

    Si por alguna razon se llama fuera de un fragmento, Streamlit lanza una
    excepcion; en ese caso se cae al rerun normal para no romper la pantalla.
    """
    try:
        st.rerun(scope="fragment")
    except (TypeError, st.errors.StreamlitAPIException):
        st.rerun()


@st.dialog("🚨 VIP Alert", width="large")
def vip_alert_dialog() -> None:
    """Popup para llenar el VIP Alert y descargarlo en Word.

    No guarda nada en Supabase: solo captura los datos y genera el .docx.
    """
    prefill = st.session_state.get("vip_alert_prefill") or {}
    nonce = str(prefill.get("reservation_id", "new"))

    st.markdown(
        "<div style='color:#D4AF37;font:800 12px/1.2 Segoe UI,sans-serif;letter-spacing:1.4px;"
        "text-transform:uppercase;margin-bottom:10px;'>"
        f'VIP ALERT &nbsp;·&nbsp; {safe_text(prefill.get("client_name", "")) or "Nuevo"}'
        f' &nbsp;·&nbsp; Room {safe_text(prefill.get("room", "")) or "—"}</div>',
        unsafe_allow_html=True,
    )

    if not vip_alert_docx_available():
        st.error(
            "Falta la dependencia `python-docx` para generar el Word. "
            "Ejecuta `pip install python-docx` y agrégalo a tu requirements."
        )

    with st.form("vip_alert_form"):
        fila1 = st.columns([1.2, 1.8])
        client_name = fila1[0].text_input(
            "CLIENT NAME *",
            value=str(prefill.get("client_name", "") or ""),
            key=f"vip_client_{nonce}",
        )
        details = fila1[1].text_input(
            "DETAILS (línea bajo el título)",
            value="",
            key=f"vip_details_{nonce}",
            placeholder="Ej: Director of Sponsorship & Activation at Resorts World Las Vegas",
        )

        fila2 = st.columns(2)
        arrival = fila2[0].date_input(
            "ARRIVAL",
            value=(prefill.get("arrival") or ahora_cr()).date()
            if isinstance(prefill.get("arrival"), datetime)
            else (prefill.get("arrival") or ahora_cr().date()),
            key=f"vip_arrival_{nonce}",
        )
        departure = fila2[1].date_input(
            "DEPARTURE",
            value=(prefill.get("departure") or ahora_cr() + timedelta(days=1)).date()
            if isinstance(prefill.get("departure"), datetime)
            else (prefill.get("departure") or ahora_cr().date() + timedelta(days=1)),
            key=f"vip_departure_{nonce}",
        )

        fila3 = st.columns(3)
        location = fila3[0].text_input("LOCATION", value="", key=f"vip_location_{nonce}")
        company = fila3[1].text_input("COMPANY", value="", key=f"vip_company_{nonce}")
        media_agency = fila3[2].text_input("MEDIA | AGENCY", value="", key=f"vip_media_{nonce}")

        fila4 = st.columns(3)
        concierge = fila4[0].text_input(
            "PERSONAL CONCIERGE IN CHARGE", value="", key=f"vip_concierge_{nonce}"
        )
        transportation = fila4[1].text_input(
            "TRANSPORTATION",
            value=str(prefill.get("transportation", "") or ""),
            key=f"vip_transport_{nonce}",
        )
        pax = fila4[2].text_input(
            "PAX. NUMBER",
            value=str(prefill.get("pax", "") or ""),
            key=f"vip_pax_{nonce}",
        )

        fila5 = st.columns(2)
        allergies = fila5[0].text_input("ALLERGIES", value="", key=f"vip_allergies_{nonce}")
        welcome_amenity = fila5[1].text_input(
            "WELCOME AMENITY", value="", key=f"vip_amenity_{nonce}"
        )

        special_requests = st.text_area(
            "SPECIAL REQUESTS", value="", height=70, key=f"vip_requests_{nonce}"
        )
        notes = st.text_area("NOTES", value="", height=70, key=f"vip_notes_{nonce}")
        perfil = st.text_area("PERFIL", value="", height=100, key=f"vip_perfil_{nonce}")

        generado = st.form_submit_button(
            "📄 GENERAR DOCUMENTO WORD", type="primary", use_container_width=True
        )

    if generado:
        if not str(client_name).strip():
            st.error("El CLIENT NAME es obligatorio: es el nombre que va en el título.")
        else:
            payload = {
                "client_name": str(client_name).strip(),
                "details": details,
                "arrival": arrival,
                "departure": departure,
                "location": location,
                "company": company,
                "media_agency": media_agency,
                "concierge": concierge,
                "transportation": transportation,
                "pax": pax,
                "allergies": allergies,
                "special_requests": special_requests,
                "welcome_amenity": welcome_amenity,
                "notes": notes,
                "perfil": perfil,
            }
            try:
                st.session_state["vip_alert_doc"] = build_vip_alert_docx(payload)
                st.session_state["vip_alert_doc_name"] = (
                    f"VIP ALERT {payload['client_name']}.docx"
                )
            except ImportError:
                st.session_state.pop("vip_alert_doc", None)
                st.error(
                    "No se pudo generar el Word: falta `python-docx`. "
                    "Ejecuta `pip install python-docx` en el entorno de la app."
                )
            except Exception as exc:  # noqa: BLE001 - se muestra al usuario
                st.session_state.pop("vip_alert_doc", None)
                st.error(f"No se pudo generar el documento: {exc}")

    if st.session_state.get("vip_alert_doc"):
        st.success("Documento listo. Ábrelo o guárdalo con el botón de abajo.")
        st.download_button(
            "⬇️ DESCARGAR WORD",
            data=st.session_state["vip_alert_doc"],
            file_name=st.session_state.get("vip_alert_doc_name", "VIP ALERT.docx"),
            mime=(
                "application/vnd.openxmlformats-officedocument"
                ".wordprocessingml.document"
            ),
            type="primary",
            use_container_width=True,
            key=f"vip_alert_download_{nonce}",
        )

    volver_col, cerrar_col = st.columns(2)
    if volver_col.button(
        "← Volver a Editar", use_container_width=True, key=f"vip_back_{nonce}"
    ):
        st.session_state.pop("vip_alert_doc", None)
        st.session_state["open_editar"] = True
        _app_rerun()
    if cerrar_col.button("Cerrar", use_container_width=True, key=f"vip_close_{nonce}"):
        st.session_state.pop("vip_alert_doc", None)
        _app_rerun()


# -----------------------------------------------------------------------------
# P. DINNING  (formulario en Word · no guarda nada en Supabase)
# -----------------------------------------------------------------------------

# Logo Waldorf Astoria Costa Rica · Punta Cacique (blanco sobre azul marino).
# Va embebido para que la app siga siendo un solo archivo .py.
PDINNING_LOGO_B64 = (
    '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'
)

# Estructura de la tabla del formulario. Cada fila es una lista de celdas
# (cuantas columnas ocupa, texto, negrita). La plantilla tiene 10 columnas
# iguales; los "span" reproducen las celdas combinadas de la imagen.
PDINNING_COLUMNAS = 10


def pdinning_row_specs(payload: dict) -> list:
    """Devuelve las 10 filas del formulario con los datos ya colocados."""
    fecha = payload.get("fecha")
    if isinstance(fecha, datetime):
        fecha = fecha.date()
    fecha_label = fecha.strftime("%d/%m/%Y") if isinstance(fecha, date) else str(fecha or "")

    return [
        [
            (1, "Familia:", True), (3, payload.get("familia", ""), False),
            (1, "Room:", True), (2, payload.get("room", ""), False),
            (1, "Fecha:", True), (2, fecha_label, False),
        ],
        [
            (1, "No. Pax:", True), (2, payload.get("pax", ""), False),
            (1, "Hora:", True), (2, payload.get("hora", ""), False),
            (1, "Ubicación:", True), (3, payload.get("ubicacion", ""), False),
        ],
        [(2, "Tipo de menú:", True), (8, payload.get("tipo_menu", ""), False)],
        [(3, "Alergias o restricciones:", True), (7, payload.get("alergias", ""), False)],
        [(2, "Preferencias:", True), (8, payload.get("preferencias", ""), False)],
        [
            (2, "Set Up solicitado:", True), (6, payload.get("setup", ""), False),
            (1, "N/A", False), (1, "", False),
        ],
        [
            (2, "Tipo de flores:", True), (6, payload.get("flores", ""), False),
            (1, "N/A", False), (1, "", False),
        ],
        [(2, "Ocasión especial:", True), (8, payload.get("ocasion", ""), False)],
        [(2, "Bebidas solicitadas:", True), (8, payload.get("bebidas", ""), False)],
        [(2, "Adicionales:", True), (8, payload.get("adicionales", ""), False)],
    ]


def build_pdinning_docx(payload: dict) -> bytes:
    """Arma el formulario P. Dinning en Word con el formato de la plantilla.

    Hoja horizontal, el logo arriba centrado y una tabla de 10 columnas con
    las celdas combinadas igual que en la plantilla en papel.
    """
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import (
        WD_ALIGN_VERTICAL,
        WD_ROW_HEIGHT_RULE,
        WD_TABLE_ALIGNMENT,
    )
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    ALTO_FILA = Inches(0.43)
    ALTO_ULTIMA = Inches(1.75)
    ANCHO_TABLA = Inches(9.60)
    # Division entera: Emu es un int, y una division normal devolveria
    # un float que python-docx rechaza al asignar el ancho de la celda.
    ANCHO_COLUMNA = ANCHO_TABLA // PDINNING_COLUMNAS
    TAMANO_FUENTE = Pt(9)

    document = Document()
    seccion = document.sections[0]
    ancho_pagina, alto_pagina = seccion.page_width, seccion.page_height
    seccion.orientation = WD_ORIENT.LANDSCAPE
    if ancho_pagina < alto_pagina:
        seccion.page_width, seccion.page_height = alto_pagina, ancho_pagina
    seccion.top_margin = Inches(0.45)
    seccion.bottom_margin = Inches(0.45)
    seccion.left_margin = Inches(0.70)
    seccion.right_margin = Inches(0.70)

    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = TAMANO_FUENTE
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.space_before = Pt(0)

    # ── Logo centrado ──
    logo = document.add_paragraph()
    logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    logo.paragraph_format.space_before = Pt(0)
    logo.paragraph_format.space_after = Pt(8)
    if PDINNING_LOGO_B64:
        try:
            logo.add_run().add_picture(
                BytesIO(base64.b64decode(PDINNING_LOGO_B64)), width=Inches(3.60)
            )
        except Exception:  # noqa: BLE001 - si el logo falla, el formulario sigue
            pass

    def escribir(celda, texto: object, negrita: bool, centrado: bool = False) -> None:
        celda.text = ""
        parrafo = celda.paragraphs[0]
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER if centrado else WD_ALIGN_PARAGRAPH.LEFT
        parrafo.paragraph_format.space_before = Pt(0)
        parrafo.paragraph_format.space_after = Pt(0)
        run = parrafo.add_run("" if texto is None else str(texto))
        run.bold = negrita
        run.font.name = "Calibri"
        run.font.size = TAMANO_FUENTE
        celda.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

    filas = pdinning_row_specs(payload)
    tabla = document.add_table(rows=len(filas), cols=PDINNING_COLUMNAS)
    tabla.style = "Table Grid"
    tabla.autofit = False
    tabla.alignment = WD_TABLE_ALIGNMENT.CENTER

    for columna in tabla.columns:
        columna.width = ANCHO_COLUMNA

    for indice, fila in enumerate(filas):
        es_ultima = indice == len(filas) - 1
        fila_docx = tabla.rows[indice]
        fila_docx.height = ALTO_ULTIMA if es_ultima else ALTO_FILA
        fila_docx.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

        columna = 0
        for span, texto, negrita in fila:
            celda = tabla.cell(indice, columna)
            if span > 1:
                celda = celda.merge(tabla.cell(indice, columna + span - 1))
            celda.width = ANCHO_COLUMNA * span
            escribir(celda, texto, negrita)
            columna += span

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdinning_file_name(payload: dict) -> str:
    """Nombre del archivo: `P DINNING <familia> <dd-mm-yyyy>.docx`."""
    partes = ["P DINNING"]
    familia = str(payload.get("familia", "") or "").strip()
    if familia:
        partes.append(familia)
    fecha = payload.get("fecha")
    if isinstance(fecha, datetime):
        fecha = fecha.date()
    if isinstance(fecha, date):
        partes.append(fecha.strftime("%d-%m-%Y"))
    return " ".join(partes) + ".docx"


@st.dialog("🍽️ P. Dinning", width="large")
def pdinning_dialog() -> None:
    """Popup para llenar el formulario P. Dinning y descargarlo en Word.

    No guarda nada en Supabase: solo captura los datos y genera el .docx.
    """
    st.markdown(
        "<div style='color:#D4AF37;font:800 12px/1.2 Segoe UI,sans-serif;letter-spacing:1.4px;"
        "text-transform:uppercase;margin-bottom:4px;'>P. DINNING &nbsp;·&nbsp; "
        "WALDORF ASTORIA COSTA RICA · PUNTA CACIQUE</div>"
        "<div style='color:#8ca4ba;font-size:11px;margin-bottom:12px;'>"
        "Llena el formulario y genera el Word. No se guarda nada en la base de datos.</div>",
        unsafe_allow_html=True,
    )

    if not vip_alert_docx_available():
        st.error(
            "Falta la dependencia `python-docx` para generar el Word. "
            "Ejecuta `pip install python-docx` y agrégalo a tu requirements."
        )

    with st.form("pdinning_form"):
        fila1 = st.columns(3)
        familia = fila1[0].text_input(
            "FAMILIA", value="", key="pdin_familia", placeholder="Ej: Familia Schwartz"
        )
        room = fila1[1].text_input("ROOM", value="", key="pdin_room", placeholder="Ej: 811")
        fecha = fila1[2].date_input("FECHA", value=ahora_cr().date(), key="pdin_fecha")

        fila2 = st.columns(3)
        pax = fila2[0].text_input("NO. PAX", value="", key="pdin_pax", placeholder="Ej: 4")
        hora = fila2[1].text_input("HORA", value="", key="pdin_hora", placeholder="Ej: 7:00 PM")
        ubicacion = fila2[2].text_input(
            "UBICACIÓN", value="", key="pdin_ubicacion", placeholder="Ej: Villa 3"
        )

        fila3 = st.columns(2)
        tipo_menu = fila3[0].text_input(
            "TIPO DE MENÚ", value="", key="pdin_tipo_menu", placeholder="Ej: Cena privada 4 tiempos"
        )
        alergias = fila3[1].text_input(
            "ALERGIAS O RESTRICCIONES", value="", key="pdin_alergias", placeholder="Ej: Sin gluten"
        )

        preferencias = st.text_input(
            "PREFERENCIAS", value="", key="pdin_preferencias", placeholder="Ej: Mesa en la terraza"
        )

        fila4 = st.columns(2)
        setup = fila4[0].text_input(
            "SET UP SOLICITADO", value="", key="pdin_setup", placeholder="Ej: Mesa redonda para 4"
        )
        flores = fila4[1].text_input(
            "TIPO DE FLORES", value="", key="pdin_flores", placeholder="Ej: Orquídeas blancas"
        )

        fila5 = st.columns(2)
        ocasion = fila5[0].text_input(
            "OCASIÓN ESPECIAL", value="", key="pdin_ocasion", placeholder="Ej: Aniversario"
        )
        bebidas = fila5[1].text_input(
            "BEBIDAS SOLICITADAS", value="", key="pdin_bebidas", placeholder="Ej: Vino blanco"
        )

        adicionales = st.text_area(
            "ADICIONALES", value="", height=90, key="pdin_adicionales",
            placeholder="Cualquier detalle extra que deba quedar por escrito.",
        )

        generado = st.form_submit_button(
            "📄 GENERAR DOCUMENTO WORD", type="primary", use_container_width=True
        )

    if generado:
        if not str(familia).strip():
            st.error("El campo FAMILIA es obligatorio: es el nombre que va en el formulario.")
        else:
            payload = {
                "familia": str(familia).strip(),
                "room": room,
                "fecha": fecha,
                "pax": pax,
                "hora": hora,
                "ubicacion": ubicacion,
                "tipo_menu": tipo_menu,
                "alergias": alergias,
                "preferencias": preferencias,
                "setup": setup,
                "flores": flores,
                "ocasion": ocasion,
                "bebidas": bebidas,
                "adicionales": adicionales,
            }
            try:
                st.session_state["pdinning_doc"] = build_pdinning_docx(payload)
                st.session_state["pdinning_doc_name"] = _pdinning_file_name(payload)
            except ImportError:
                st.session_state.pop("pdinning_doc", None)
                st.error(
                    "No se pudo generar el Word: falta `python-docx`. "
                    "Ejecuta `pip install python-docx` en el entorno de la app."
                )
            except Exception as exc:  # noqa: BLE001 - se muestra al usuario
                st.session_state.pop("pdinning_doc", None)
                st.error(f"No se pudo generar el documento: {exc}")

    if st.session_state.get("pdinning_doc"):
        st.success("Documento listo. Ábrelo o guárdalo con el botón de abajo.")
        st.download_button(
            "⬇️ DESCARGAR WORD",
            data=st.session_state["pdinning_doc"],
            file_name=st.session_state.get("pdinning_doc_name", "P DINNING.docx"),
            mime=(
                "application/vnd.openxmlformats-officedocument"
                ".wordprocessingml.document"
            ),
            type="primary",
            use_container_width=True,
            key="pdinning_download",
        )

    cerrar_col, limpiar_col = st.columns(2)
    if cerrar_col.button("Cerrar", use_container_width=True, key="pdinning_close"):
        st.session_state.pop("pdinning_doc", None)
        _app_rerun()
    if limpiar_col.button(
        "🧹 Limpiar formulario", use_container_width=True, key="pdinning_reset"
    ):
        st.session_state.pop("pdinning_doc", None)
        for clave in (
            "pdin_familia", "pdin_room", "pdin_pax", "pdin_hora", "pdin_ubicacion",
            "pdin_tipo_menu", "pdin_alergias", "pdin_preferencias", "pdin_setup",
            "pdin_flores", "pdin_ocasion", "pdin_bebidas", "pdin_adicionales",
        ):
            st.session_state.pop(clave, None)
        _fragment_rerun()

def _import_body(context: str = "page") -> None:
    """Importador de Excel, reutilizable en pagina o en popup."""
    st.info("Columnas requeridas: " + ", ".join(IMPORT_COLUMNS))
    uploaded = st.file_uploader("Archivo Excel", type=["xlsx", "xls"], key=f"import_uploader_{context}")
    if not uploaded:
        return

    try:
        frame = pd.read_excel(uploaded)
    except Exception as exc:
        st.error(f"No se pudo leer el archivo: {exc}")
        return

    frame.columns = [str(column).strip().lower() for column in frame.columns]
    missing = [column for column in IMPORT_COLUMNS if column not in frame.columns]
    if missing:
        st.error("Faltan estas columnas: " + ", ".join(missing))
        return

    preview = frame[IMPORT_COLUMNS].copy()
    preview["check_in"] = preview["check_in"].map(normalizar_fecha)
    preview["check_out"] = preview["check_out"].map(normalizar_fecha)
    # ETA: acepta "11:00 AM", "09:00 AM", "03:00 PM" (con o sin cero a la
    # izquierda) tal cual vienen en Plantilla_Importar.xlsx, y las deja en
    # el mismo formato que usa el selector de horas del formulario.
    preview["eta"] = preview["eta"].map(normalizar_eta)
    # ROOM: quitar el ".0" que Excel agrega a las celdas numéricas (811.0 -> 811).
    preview["room"] = preview["room"].map(normalizar_room)
    # RATE: dejar siempre el símbolo $, haya venido o no en el archivo.
    preview["rate"] = preview["rate"].map(normalizar_rate)
    # Reemplazar NaN/None por cadena vacia (o 0 para qty) para visualizacion limpia
    for col in preview.columns:
        if col == "qty":
            # CORRECCIÓN: antes se truncaba a entero con int(float(x)), lo
            # que perdía el decimal que indica niños (2.1 -> 2, perdiendo el
            # "+1"). Ahora se conserva 1 decimal para que la tabla lo pueda
            # mostrar como "2+1" (ver `format_qty`).
            preview[col] = preview[col].apply(lambda x: 0.0 if pd.isna(x) or str(x).lower() in ("nan", "none", "null", "") else round(float(x), 1))
        elif col == "eta":
            continue
        else:
            preview[col] = preview[col].apply(lambda x: "" if pd.isna(x) or str(x).lower() in ("nan", "none", "null") else x)
    st.success(f"Archivo válido: {len(preview)} reservaciones detectadas.")
    st.dataframe(preview, use_container_width=True, hide_index=True, height=300)

    if st.button("IMPORTAR A BASE DE DATOS", type="primary", use_container_width=True, key=f"do_import_{context}"):
        records: list[dict] = []
        for _, row in preview.iterrows():
            record = {}
            for column in IMPORT_COLUMNS:
                value = row[column]
                if column == "eta":
                    # Ya viene normalizado arriba; puede ser "" legítimamente.
                    value = "" if pd.isna(value) else str(value).strip()
                elif pd.isna(value) or str(value).lower() in ("nan", "none", "null"):
                    value = ""
                elif column == "qty":
                    # Igual que en el preview: conservar el decimal (2.1),
                    # no truncar a entero.
                    value = round(float(pd.to_numeric(value, errors="coerce") or 0), 1)
                elif column == "room":
                    # Excel entrega la habitación como número (811.0): se
                    # guarda limpia, sin el ".0".
                    value = normalizar_room(value)
                elif column == "rate":
                    # Se guarda con el símbolo $ siempre, así la tabla lo
                    # muestra sin importar cómo venga el archivo.
                    value = normalizar_rate(value)
                else:
                    value = str(value).strip()
                record[column] = value
            records.append(record)
        try:
            insertar_lote(records)
            st.success(f"{len(records)} reservaciones importadas correctamente.")
        except Exception as exc:
            st.error(f"No se completó la importación: {exc}")


@st.dialog("⬆ Importar Reservaciones", width="large")
def import_dialog() -> None:
    """Popup flotante para importar un Excel sin salir del dashboard."""
    _import_body("dialog")
    if st.button("Cerrar", use_container_width=True, key="close_import_dialog"):
        st.rerun()


def render_import() -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Importar reservaciones desde Excel")
    render_back_link()
    _import_body("page")


def _export_body(df: pd.DataFrame, context: str = "page") -> None:
    """Exportador a Excel, reutilizable en pagina o en popup."""
    filtered, _ = apply_filters(df)
    st.info(f"Se exportarán {len(filtered)} reservaciones, organizadas por categoría.")
    st.dataframe(filtered[DISPLAY_COLUMNS], use_container_width=True, hide_index=True, height=300)

    def _build_excel(data: pd.DataFrame) -> BytesIO:
        """Generador de Excel AUTOCONTENIDO: usa solo dicts de Python, sin acceso por etiquetas de pandas."""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        export_columns = [
            ("eta", "ETA"), ("name", "NAME"), ("qty", "QTY"),
            ("room", "ROOM"), ("email", "EMAIL"), ("check_in", "CHECK IN"),
            ("check_out", "CHECK OUT"), ("nights", "NIGHTS"),
            ("res_number", "RESERVATION"), ("phone", "PHONE"), ("info", "INFORMATION"),
            ("ird", "IRD"), ("hsk", "HSK"), ("rate", "RATE"), ("trans", "TRANSPORTATION"),
        ]
        export_keys = [key for key, _ in export_columns]

        def _clean(value):
            if value is None:
                return ""
            try:
                if pd.isna(value):
                    return ""
            except Exception:
                pass
            if isinstance(value, (str, int, float, bool)) or hasattr(value, "isoformat"):
                return value
            return str(value)

        # Extraer filas como dicts de Python puros (sin acceso por etiqueta de pandas)
        try:
            raw_records = data.to_dict("records")
        except Exception:
            try:
                normalized = [str(column).strip().lower() for column in data.columns]
                raw_records = [dict(zip(normalized, values)) for values in data.values.tolist()]
            except Exception:
                raw_records = []

        rows = []
        for record in raw_records:
            lowered = {}
            for label, value in record.items():
                try:
                    lowered[str(label).strip().lower()] = value
                except Exception:
                    pass
            row = {}
            for key in export_keys:
                try:
                    row[key] = _clean(lowered.get(key, ""))
                except Exception:
                    row[key] = ""
            try:
                row["_info_upper"] = str(row.get("info") or "").upper()
            except Exception:
                row["_info_upper"] = ""
            rows.append(row)

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Arrivals"

        fill_section = PatternFill("solid", fgColor="FCD5B4")
        fill_header = PatternFill("solid", fgColor="4BACC6")
        fill_data = PatternFill("solid", fgColor="F4F7F9")
        section_font = Font(name="Calibri", size=10, bold=True, color="000000")
        header_font = Font(name="Calibri", size=10, bold=True, color="000000")
        black_font = Font(name="Calibri", size=10, color="000000")
        center = Alignment(horizontal="center", vertical="center", wrap_text=True)
        left = Alignment(horizontal="left", vertical="center", wrap_text=True)
        border = Border(*(Side(style="thin", color="D6DEE4") for _ in range(4)))

        groups = [
            ("CUMPLEAÑOS", ("BIRTHDAY", "CUMPLE", "BDAY")),
            ("VIP", ("VIP",)),
            ("HONEYMOON", ("HONEYMOON", "LUNA DE MIEL")),
            ("ANNIVERSARY", ("ANNIVERSARY", "ANIVERSARIO")),
            ("BABYMOON", ("BABYMOON",)),
            ("TEAM MEMBER", ("TEAM MEMBER", "STAFF", "EMPLOYEE")),
            ("GENERAL", ()),
        ]

        row_number = 1
        for title, keywords in groups:
            if keywords:
                selected = [row for row in rows if any(keyword in row["_info_upper"] for keyword in keywords)]
                chosen = {id(row) for row in selected}
                rows = [row for row in rows if id(row) not in chosen]
            else:
                selected = rows
                rows = []
            if not selected:
                continue
            sheet.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=len(export_columns))
            cell = sheet.cell(row=row_number, column=1, value=title)
            cell.fill, cell.font, cell.alignment = fill_section, section_font, center
            row_number += 1
            for column_index, (_, heading) in enumerate(export_columns, 1):
                cell = sheet.cell(row=row_number, column=column_index, value=heading)
                cell.fill, cell.font, cell.alignment, cell.border = fill_header, header_font, center, border
            row_number += 1
            for row in selected:
                for column_index, (key, _) in enumerate(export_columns, 1):
                    cell = sheet.cell(row=row_number, column=column_index, value=row[key])
                    cell.fill, cell.font, cell.alignment, cell.border = fill_data, black_font, left, border
                row_number += 1
            row_number += 1

        widths = [11, 24, 7, 10, 28, 17, 17, 9, 17, 18, 28, 18, 18, 10, 22]
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[chr(64 + index)].width = width
        sheet.freeze_panes = "A3"

        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return output

    if not filtered.empty:
        try:
            excel_data = _build_excel(filtered)
        except Exception as exc:
            st.error(f"No se pudo generar el Excel: {exc!r}")
            st.caption("Columnas detectadas: " + ", ".join(map(str, filtered.columns)))
            return
        st.download_button(
            "DESCARGAR EXCEL",
            data=excel_data,
            file_name=f"Arrivals_{ahora_cr():%Y%m%d_%H%M}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=f"download_export_{context}",
        )


@st.dialog("⬇ Exportar Reservaciones", width="large")
def export_dialog() -> None:
    """Popup flotante para exportar el Excel de llegadas."""
    _export_body(cargar_reservaciones(), "dialog")
    if st.button("Cerrar", use_container_width=True, key="close_export_dialog"):
        st.rerun()


def render_export(df: pd.DataFrame) -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Exportar reservaciones a Excel")
    render_back_link()
    _export_body(df, "page")


def _agenda_body(df: pd.DataFrame, context: str = "page") -> None:
    """Agenda de llegadas/salidas por fecha, reutilizable en pagina o popup."""
    selected_date = st.date_input("Fecha", value=ahora_cr().date(), key=f"agenda_date_{context}")
    formatted = selected_date.strftime("%B %d, %Y")
    arrivals = df[df["check_in"] == formatted]
    departures = df[df["check_out"] == formatted]
    c1, c2, c3 = st.columns(3)
    c1.metric("Llegan", len(arrivals))
    c2.metric("Salen", len(departures))
    c3.metric("Total en base", len(df))
    arrivals_tab, departures_tab = st.tabs(["Llegadas", "Salidas"])
    agenda_widths = {
        "eta": 56, "name": 140, "qty": 46, "room": 56, "check_in": 124, "check_out": 124,
        "nights": 62, "res_number": 104, "phone": 130, "email": 180, "info": 170,
        "ird": 96, "hsk": 56, "rate": 74, "trans": 140,
    }
    agenda_config = {
        column: st.column_config.Column(width=width)
        for column, width in agenda_widths.items()
    }
    with arrivals_tab:
        st.dataframe(
            arrivals[[column for column in DISPLAY_COLUMNS if column in arrivals]],
            use_container_width=True, hide_index=True, height=560, column_config=agenda_config,
        )
    with departures_tab:
        st.dataframe(
            departures[[column for column in DISPLAY_COLUMNS if column in departures]],
            use_container_width=True, hide_index=True, height=560, column_config=agenda_config,
        )


@st.dialog("📅 Agenda de Reservaciones", width="large")
def agenda_dialog() -> None:
    """Popup flotante con llegadas y salidas de una fecha."""
    st.markdown(
        """
        <span class='agenda-marker'></span>
        <style>
        div[data-testid="stDialog"]:has(.agenda-marker) > div {
            width: 96vw !important;
            max-width: 96vw !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    _agenda_body(cargar_reservaciones(), "dialog")
    if st.button("Cerrar", use_container_width=True, key="close_agenda_dialog"):
        st.rerun()


def render_agenda(df: pd.DataFrame) -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Agenda de reservaciones")
    render_back_link()
    _agenda_body(df, "page")


def _report_body(df: pd.DataFrame, context: str = "page") -> None:
    """Reporte de ocupacion diario, reutilizable en pagina o popup."""
    today = ahora_cr()
    tomorrow = today + timedelta(days=1)
    today_label, tomorrow_label = today.strftime("%B %d, %Y"), tomorrow.strftime("%B %d, %Y")

    parsed_check_in = df["check_in"].map(parse_fecha)
    parsed_check_out = df["check_out"].map(parse_fecha)
    in_house = df[(parsed_check_in <= today) & (parsed_check_out > today)]
    departures_today = df[df["check_out"] == today_label]
    arrivals_today = df[df["check_in"] == today_label]
    departures_tomorrow = df[df["check_out"] == tomorrow_label]
    arrivals_tomorrow = df[df["check_in"] == tomorrow_label]

    report_data = {
        "En casa": in_house,
        "Salen hoy": departures_today,
        "Salen mañana": departures_tomorrow,
        "Llegan hoy": arrivals_today,
        "Llegan mañana": arrivals_tomorrow,
    }
    metrics = st.columns(5)
    for column, (label, frame) in zip(metrics, report_data.items()):
        column.metric(label, len(frame))
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    report_rows = []
    for label, frame in report_data.items():
        guest_chips = []
        for _, guest in frame.iterrows():
            room_value = guest.get("room", "")
            name_value = guest.get("name", "")
            room = "" if room_value is None or pd.isna(room_value) else str(room_value).strip()
            name = "" if name_value is None or pd.isna(name_value) else str(name_value).strip()
            room_label = safe_text(room or "SIN ROOM")
            name_label = safe_text(name or "SIN NOMBRE")
            guest_chips.append(
                f"<div class='report-guest-chip'>"
                f"<span class='report-room-label'>ROOM {room_label}</span>"
                f"<span class='report-name-label'>{name_label}</span>"
                f"</div>"
            )
        guests_html = "".join(guest_chips) or (
            "<span class='report-empty'>No hay huéspedes en esta categoría</span>"
        )
        report_rows.append(
            f"<div class='report-data-row'>"
            f"<div class='report-category'>{safe_text(label)}</div>"
            f"<div class='report-count'>{len(frame)}</div>"
            f"<div class='report-guest-list'>{guests_html}</div>"
            f"</div>"
        )

    st.markdown(
        """
        <style>
        .occupancy-report-table {
            border:1px solid #252a35; border-radius:9px; overflow:hidden;
            background:#0b0d12; margin-bottom:10px;
        }
        .report-header-row, .report-data-row {
            display:grid; grid-template-columns:1.05fr .55fr 3.25fr;
            align-items:center; column-gap:12px;
        }
        .report-header-row {
            padding:8px 11px; background:#171a22; color:#8ca4ba;
            font-size:10px; font-weight:900; letter-spacing:.55px; text-transform:uppercase;
        }
        .report-data-row {
            min-height:48px; padding:8px 11px; border-top:1px solid #1a1d25;
        }
        .report-category { color:#e6f7ff; font-size:12px; font-weight:800; }
        .report-count { color:#00e5ff; font-size:14px; font-weight:900; text-align:center; }
        .report-guest-list { display:flex; flex-wrap:wrap; gap:5px; min-width:0; }
        .report-guest-chip {
            display:inline-flex; align-items:center; gap:6px; max-width:100%;
            padding:4px 8px; border:1px solid #263342; border-radius:6px;
            background:#101722; color:#dfeff8; font-size:11px; line-height:1.2;
        }
        .report-room-label {
            color:#00e5ff; font-size:9px; font-weight:900; letter-spacing:.35px;
            white-space:nowrap;
        }
        .report-name-label {
            overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
        }
        .report-empty { color:#657789; font-size:11px; font-style:italic; }
        @media (max-width: 760px) {
            .report-header-row, .report-data-row {
                grid-template-columns:.95fr .45fr 2fr; column-gap:7px; padding-left:7px; padding-right:7px;
            }
            .report-guest-chip { display:flex; width:100%; }
        }
        </style>
        <div class="occupancy-report-table">
            <div class="report-header-row">
                <div>Categoría</div><div>Reservas</div><div>Guests / Habitaciones</div>
            </div>
        """
        + "".join(report_rows)
        + "</div>",
        unsafe_allow_html=True,
    )
    st.download_button(
        "DESCARGAR REPORTE EXCEL",
        data=exportar_reporte_excel(report_data, today),
        file_name=f"Reporte_Ocupacion_{today:%Y%m%d_%H%M}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
        key=f"download_report_{context}",
    )


@st.dialog("📊 Reporte de Ocupación", width="large")
def report_dialog() -> None:
    """Popup flotante con el reporte de ocupacion diario."""
    _report_body(cargar_reservaciones(), "dialog")
    if st.button("Cerrar", use_container_width=True, key="close_report_dialog"):
        st.rerun()


def render_report(df: pd.DataFrame) -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Reporte de ocupación diario")
    render_back_link()
    _report_body(df, "page")


CALCULATOR_HTML = """
<!doctype html>
<html>
<head>
<style>
body{margin:0;background:#000000;font-family:Segoe UI,sans-serif;display:grid;place-items:center;padding:8px;color:#eafaff}
.calculator{width:280px;padding:14px;background:#0d0d0d;border:1px solid #222222;border-radius:16px;box-shadow:0 12px 35px #0008}
#display{background:#000000;border:1px solid #00e5ff;border-radius:10px;color:#00e5ff;font:700 28px monospace;padding:12px;text-align:right;overflow:hidden;margin-bottom:10px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
button{border:0;border-radius:8px;padding:12px 4px;background:#1a1a1a;color:#eafaff;font-weight:800;font-size:15px;cursor:pointer}
button:hover{filter:brightness(1.2)}
button:active{transform:scale(0.96)}
.op{background:#7c3aed}
.equal{background:#00c6df;color:#01171d}
.clear{background:#e11d48}
.hint{color:#8ca4ba;font-size:10px;text-align:center;margin-top:8px}
</style>
</head>
<body tabindex="0">
<div class="calculator">
<div id="display">0</div>
<div class="grid">
<button class="clear" onclick="clearAll()">C</button>
<button onclick="backspace()">⌫</button>
<button class="op" onclick="add('/')">÷</button>
<button class="op" onclick="add('*')">×</button>
<button onclick="add('7')">7</button>
<button onclick="add('8')">8</button>
<button onclick="add('9')">9</button>
<button class="op" onclick="add('-')">−</button>
<button onclick="add('4')">4</button>
<button onclick="add('5')">5</button>
<button onclick="add('6')">6</button>
<button class="op" onclick="add('+')">+</button>
<button onclick="add('1')">1</button>
<button onclick="add('2')">2</button>
<button onclick="add('3')">3</button>
<button onclick="add('.')">.</button>
<button onclick="add('0')">0</button>
<button onclick="add('%')">%</button>
<button onclick="toggleSign()">±</button>
<button class="equal" onclick="calculate()">=</button>
</div>
<div class="hint">⌨️ Teclado activo — usa números, + − × ÷, Enter y Esc</div>
</div>
<script>
let value='';
const out=document.getElementById('display');
function draw(){out.textContent=value||'0'}
function add(v){if('0123456789.'.includes(v)&&out.textContent==='Error')value='';value+=v;draw()}
function clearAll(){value='';draw()}
function backspace(){value=value.slice(0,-1);draw()}
function toggleSign(){value=value.startsWith('-')?value.slice(1):'-'+value;draw()}
function calculate(){
    try{
        let expr=value.replace(/%/g,'/100');
        if(!/^[0-9+*/.() -]+$/.test(expr))throw Error();
        value=String(Function('return ('+expr+')')());
        draw();
    }catch(e){
        value='';
        out.textContent='Error';
    }
}

const KEY_MAP = {
    'Numpad0':'0','Numpad1':'1','Numpad2':'2','Numpad3':'3',
    'Numpad4':'4','Numpad5':'5','Numpad6':'6','Numpad7':'7',
    'Numpad8':'8','Numpad9':'9','NumpadDecimal':'.',
    'NumpadAdd':'+','NumpadSubtract':'-','NumpadMultiply':'*',
    'NumpadDivide':'/','NumpadEnter':'Enter',
    'Digit0':'0','Digit1':'1','Digit2':'2','Digit3':'3',
    'Digit4':'4','Digit5':'5','Digit6':'6','Digit7':'7',
    'Digit8':'8','Digit9':'9',
    'Period':'.','Comma':'.',
    'Slash':'/','Minus':'-','Equal':'+',
};

document.addEventListener('keydown', function(e){
    const mapped = KEY_MAP[e.code] || e.key;
    if('0123456789.+-*/%'.includes(mapped)){
        e.preventDefault();
        e.stopPropagation();
        add(mapped);
    } else if(mapped==='Enter' || e.key==='Enter'){
        e.preventDefault();
        e.stopPropagation();
        calculate();
    } else if(e.key==='Backspace'){
        e.preventDefault();
        e.stopPropagation();
        backspace();
    } else if(e.key==='Escape'){
        e.preventDefault();
        e.stopPropagation();
        clearAll();
    }
});

setTimeout(()=>{ document.body.focus(); }, 300);
</script>
</body>
</html>
"""


@st.dialog("🧮 Calculadora", width="small")
def calculator_dialog() -> None:
    """Muestra la calculadora como un modal flotante sobre el dashboard."""
    st.components.v1.html(CALCULATOR_HTML, height=430, scrolling=False)


CALENDAR_HTML = """
<!doctype html>
<html>
<head>
<style>
body{margin:0;background:#000000;font-family:Segoe UI,sans-serif;display:grid;place-items:center;padding:8px;color:#eafaff}
.calendar-box{width:340px;padding:16px;background:#0d0d0d;border:1px solid #222222;border-radius:16px;box-shadow:0 12px 35px #0008}
.cal-header{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}
.cal-title{color:#00e5ff;font:800 16px/1.2 "Segoe UI",sans-serif;text-transform:uppercase;letter-spacing:1px}
.cal-nav{display:flex;gap:6px}
.cal-nav button{width:32px;height:32px;border:0;border-radius:8px;background:#1a1a1a;color:#eafaff;font-weight:800;font-size:16px;cursor:pointer}
.cal-nav button:hover{filter:brightness(1.3)}
.cal-nav button:active{transform:scale(0.95)}
.cal-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;text-align:center}
.cal-day-label{color:#8ca4ba;font-size:10px;font-weight:800;text-transform:uppercase;padding:6px 0}
.cal-day{aspect-ratio:1;display:flex;align-items:center;justify-content:center;border-radius:8px;font-size:13px;font-weight:700;cursor:pointer;transition:all .12s}
.cal-day:hover{background:#1a1a1a}
.cal-day.other{color:#4a5a6a}
.cal-day.today{background:#00e5ff;color:#00151d;font-weight:900}
.cal-day.selected{background:#D4AF37;color:#1C1300;font-weight:900}
.cal-footer{margin-top:14px;padding-top:12px;border-top:1px solid #1a1a1a;text-align:center;color:#8ca4ba;font-size:11px}
.cal-footer b{color:#00e5ff;font-size:13px}
</style>
</head>
<body>
<div class="calendar-box">
<div class="cal-header">
  <div class="cal-title" id="cal-month">Loading...</div>
  <div class="cal-nav">
    <button onclick="changeMonth(-1)">&#9664;</button>
    <button onclick="goToday()">&#9679;</button>
    <button onclick="changeMonth(1)">&#9654;</button>
  </div>
</div>
<div class="cal-grid" id="cal-grid"></div>
<div class="cal-footer" id="cal-footer">Selecciona una fecha</div>
</div>
<script>
const MONTHS = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'];
const DAYS = ['Dom','Lun','Mar','Mié','Jue','Vie','Sáb'];
let current = new Date();
let selected = null;

function renderCalendar(){
  const year = current.getFullYear();
  const month = current.getMonth();
  document.getElementById('cal-month').textContent = MONTHS[month] + ' ' + year;

  const grid = document.getElementById('cal-grid');
  grid.innerHTML = '';

  DAYS.forEach(d => {
    const el = document.createElement('div');
    el.className = 'cal-day-label';
    el.textContent = d;
    grid.appendChild(el);
  });

  const firstDay = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const daysInPrev = new Date(year, month, 0).getDate();

  for(let i = firstDay - 1; i >= 0; i--){
    const el = document.createElement('div');
    el.className = 'cal-day other';
    el.textContent = daysInPrev - i;
    grid.appendChild(el);
  }

  const today = new Date();
  for(let d = 1; d <= daysInMonth; d++){
    const el = document.createElement('div');
    el.className = 'cal-day';
    el.textContent = d;
    if(year === today.getFullYear() && month === today.getMonth() && d === today.getDate()){
      el.classList.add('today');
    }
    if(selected && year === selected.getFullYear() && month === selected.getMonth() && d === selected.getDate()){
      el.classList.add('selected');
    }
    el.onclick = function(){
      selected = new Date(year, month, d);
      renderCalendar();
      const opts = { weekday:'long', year:'numeric', month:'long', day:'numeric' };
      document.getElementById('cal-footer').innerHTML = 'Seleccionado: <b>' + selected.toLocaleDateString('es-ES', opts) + '</b>';
    };
    grid.appendChild(el);
  }

  const remaining = (7 - ((firstDay + daysInMonth) % 7)) % 7;
  for(let d = 1; d <= remaining; d++){
    const el = document.createElement('div');
    el.className = 'cal-day other';
    el.textContent = d;
    grid.appendChild(el);
  }
}

function changeMonth(dir){
  current.setMonth(current.getMonth() + dir);
  renderCalendar();
}
function goToday(){
  current = new Date();
  renderCalendar();
}

renderCalendar();
</script>
</body>
</html>
"""


@st.dialog("📅 Almanaque", width="small")
def calendar_dialog() -> None:
    """Muestra el calendario como un modal flotante sobre el dashboard."""
    st.components.v1.html(CALENDAR_HTML, height=460, scrolling=False)


LOGO_FILENAMES = ("fred_wayne.png", "fredwayne.png", "logo_fred_wayne.png", "logo.png")


def _find_logo_path() -> str | None:
    """Devuelve la ruta del archivo de logo si existe junto a la app."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for filename in LOGO_FILENAMES:
        candidate = os.path.join(base_dir, filename)
        if os.path.exists(candidate):
            return candidate
    return None


@st.dialog("🏷️ Fred Wayne", width="small")
def logo_dialog() -> None:
    """Muestra el logo de Fred Wayne como un modal flotante sobre el dashboard."""
    logo_path = _find_logo_path()
    if logo_path:
        encoded = base64.b64encode(open(logo_path, "rb").read()).decode("utf-8")
        st.markdown(
            '<div style="display:flex;flex-direction:column;align-items:center;gap:14px;'
            'padding:18px 10px;background:#0d0d0d;border:1px solid #222222;border-radius:16px;">'
            f'<img src="data:image/png;base64,{encoded}" alt="Fred Wayne" '
            'style="max-width:100%;max-height:420px;object-fit:contain;border-radius:12px;">'
            '<div style="color:#D4AF37;font:800 13px/1.2 \'Segoe UI\',sans-serif;'
            'letter-spacing:1.5px;text-transform:uppercase;">Fred Wayne</div>'
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.warning(
            "No se encontro el archivo del logo. Sube `fred_wayne.png` a tu repositorio "
            "junto a este archivo (tambien se aceptan `fredwayne.png`, "
            "`logo_fred_wayne.png` o `logo.png`)."
        )

    if st.button("Cerrar", use_container_width=True, key="close_logo_dialog"):
        st.rerun()


QRCODE_FILENAMES = ("QRCODE.png", "qrcode.png", "QrCode.png", "qr_code.png")


def _find_qrcode_path() -> str | None:
    """Devuelve la ruta del archivo QRCODE.png si existe junto a la app."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for filename in QRCODE_FILENAMES:
        candidate = os.path.join(base_dir, filename)
        if os.path.exists(candidate):
            return candidate
    return None


def _qrcode_card_body() -> None:
    """Muestra QRCODE.png como un modal flotante, igual que el popup de Fred Wayne."""
    qr_path = _find_qrcode_path()
    if qr_path:
        encoded = base64.b64encode(open(qr_path, "rb").read()).decode("utf-8")
        st.markdown(
            '<div style="display:flex;flex-direction:column;align-items:center;gap:14px;'
            'padding:18px 10px;background:#0d0d0d;border:1px solid #222222;border-radius:16px;">'
            f'<img src="data:image/png;base64,{encoded}" alt="QR Code" '
            'style="width:100%;height:auto;max-height:78vh;object-fit:contain;border-radius:12px;">'
            '<div style="color:#22D3EE;font:800 13px/1.2 \'Segoe UI\',sans-serif;'
            'letter-spacing:1.5px;text-transform:uppercase;">QR Code</div>'
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.warning(
            "No se encontro el archivo `QRCODE.png`. Sube `QRCODE.png` a tu repositorio "
            "junto a este archivo (tambien se aceptan `qrcode.png`, `QrCode.png` o "
            "`qr_code.png`)."
        )

    st.button("Cerrar", use_container_width=True, key="close_qrcode_dialog",
              on_click=_close_card, args=("qrcode_flipped",))


def _arrival_dates_summary() -> list[tuple[datetime, str, int]]:
    """Devuelve (fecha, etiqueta, cantidad de reservas) por cada check-in existente.

    Toma la columna `check_in` de todas las reservas, la convierte a fecha real
    (con `parse_fecha`, que soporta texto y Timestamp), elimina duplicados y
    ordena cronologicamente de la mas antigua a la mas reciente.
    """
    df = cargar_reservaciones()
    if df.empty or "check_in" not in df.columns:
        return []

    counts: dict[datetime, int] = {}
    for value in df["check_in"].tolist():
        parsed = parse_fecha(value)
        if not parsed:
            continue
        key = datetime(parsed.year, parsed.month, parsed.day)
        counts[key] = counts.get(key, 0) + 1

    return [
        (day, day.strftime("%B %d, %Y"), counts[day])
        for day in sorted(counts)
    ]


def _apply_arrival_date(day: datetime) -> None:
    """Aplica el filtro de check-in de la tabla y vuelve al dashboard."""
    st.query_params["fecha_date"] = day.strftime("%Y-%m-%d")
    st.query_params["skip_splash"] = "1"
    if "action" in st.query_params:
        del st.query_params["action"]
    clear_selection()
    st.session_state["arrivals_flipped"] = False
    st.rerun()


ARRIVALS_VIEWS = ("lista", "almanaque")

ARRIVALS_CALENDAR_CSS = """
<style>
/* Estilos de las celdas del almanaque de llegadas. Van de lo general a lo
   específico: el último selector con la misma especificidad gana, así que la
   regla base va primero y las variantes (con llegadas / sin llegadas / hoy /
   seleccionado) después. */
[class*="st-key-arrival_cal_"] button {
    min-height:34px !important; padding:2px 0 !important;
    font-size:11px !important; border-radius:8px !important;
}
/* Día CON llegadas: dorado, cursor de mano y hover marcado. */
[class*="st-key-arrival_cal_hit_"] button {
    background:#3a2c00 !important; border:1px solid #D4AF37 !important;
    color:#FFD24A !important; font-weight:800 !important;
}
[class*="st-key-arrival_cal_hit_"] button:hover {
    background:#D4AF37 !important; border-color:#FFE9A8 !important;
    color:#1C1300 !important; transform:scale(1.06);
}
/* Día SIN llegadas: apagado. */
[class*="st-key-arrival_cal_miss_"] button {
    background:#0d0d0d !important; border:1px solid #1c1c1c !important;
    color:#5f7286 !important; font-weight:600 !important;
}
[class*="st-key-arrival_cal_miss_"] button:hover {
    border-color:#2c3a48 !important; color:#8ca4ba !important;
}
/* Hoy (sin llegadas): contorno cian. */
[class*="st-key-arrival_cal_today_"] button {
    background:#06171c !important; border:1px solid #00e5ff !important;
    color:#00e5ff !important; font-weight:800 !important;
}
/* Día ya aplicado como filtro en la tabla. */
[class*="st-key-arrival_cal_sel_"] button {
    background:#00e5ff !important; border:1px solid #00e5ff !important;
    color:#00151d !important; font-weight:900 !important;
}
/* Vista activa en el conmutador Lista / Almanaque: el boton lleva la clave
   terminada en _sel, asi que se puede resaltar sin tocar el HTML de Streamlit. */
[class*="st-key-arrivals_view_list_sel"] button,
[class*="st-key-arrivals_view_cal_sel"] button {
    background:#D4AF37 !important; border:1px solid #FFE9A8 !important;
    color:#1C1300 !important; font-weight:900 !important;
}
.arrivals-cal-head {
    box-sizing:border-box; min-height:30px; display:flex;
    align-items:center; justify-content:center;
    text-align:center; color:#c9e4ef; font-size:11px; font-weight:900;
    text-transform:uppercase; letter-spacing:0.9px; line-height:1.2;
    padding:4px 0 10px; margin-bottom:4px;
}
.arrivals-cal-pad { height:34px; }
</style>
"""


def _arrivals_default_month(dates: list, active: datetime | None) -> str:
    """Mes que se muestra al abrir el almanaque (YYYY-MM).

    Prioridad: el mes del filtro activo; el mes actual si tiene llegadas; el
    mes de la próxima llegada; y si no hay ninguna por delante, el de la
    última registrada. Así nunca se abre en un mes vacío sin motivo.
    """
    today = ahora_cr()
    if active:
        return active.strftime("%Y-%m")
    if any(day.strftime("%Y-%m") == today.strftime("%Y-%m") for day, _, _ in dates):
        return today.strftime("%Y-%m")
    hoy = datetime(today.year, today.month, today.day)
    proximas = [day for day, _, _ in dates if day >= hoy]
    if proximas:
        return proximas[0].strftime("%Y-%m")
    return dates[-1][0].strftime("%Y-%m")


def _render_arrivals_calendar(dates: list, active: datetime | None) -> None:
    """Almanaque mensual con las fechas de llegada resaltadas.

    Un día con llegadas se pinta en dorado y al hacer clic filtra la tabla
    principal (mismo `_apply_arrival_date` que usa la lista). Un día sin
    llegadas muestra "Sin coincidencias" al pasar el mouse y, al hacer clic,
    avisa que no hay reservas para esa fecha.
    """
    counts = {day.strftime("%Y-%m-%d"): count for day, _, count in dates}
    active_key = datetime(active.year, active.month, active.day) if active else None
    now = ahora_cr()
    today_key = datetime(now.year, now.month, now.day)

    month_key = st.session_state.get("arrivals_cal_month") or _arrivals_default_month(dates, active)
    try:
        month_start = datetime.strptime(month_key, "%Y-%m")
    except (TypeError, ValueError):
        month_start = today_key
    month_start = month_start.replace(day=1)
    st.session_state["arrivals_cal_month"] = month_start.strftime("%Y-%m")

    st.markdown(ARRIVALS_CALENDAR_CSS, unsafe_allow_html=True)

    # ── Navegación de mes ──
    nav_title, nav_prev, nav_today, nav_next = st.columns([3, 1, 1, 1])
    nav_title.markdown(
        "<div style='color:#D4AF37;font:800 15px/2.1 Segoe UI,sans-serif;"
        "letter-spacing:1px;text-transform:uppercase;'>"
        f"{month_start.strftime('%B %Y')}</div>",
        unsafe_allow_html=True,
    )
    if nav_prev.button("◀", key="arrivals_cal_prev", use_container_width=True, help="Mes anterior"):
        anterior = (month_start - timedelta(days=1)).replace(day=1)
        st.session_state["arrivals_cal_month"] = anterior.strftime("%Y-%m")
        st.session_state.pop("arrivals_cal_msg", None)
        _fragment_rerun()
    if nav_today.button("●", key="arrivals_cal_go_today", use_container_width=True, help="Mes actual"):
        st.session_state["arrivals_cal_month"] = today_key.strftime("%Y-%m")
        st.session_state.pop("arrivals_cal_msg", None)
        _fragment_rerun()
    if nav_next.button("▶", key="arrivals_cal_next", use_container_width=True, help="Mes siguiente"):
        siguiente = (month_start + timedelta(days=32)).replace(day=1)
        st.session_state["arrivals_cal_month"] = siguiente.strftime("%Y-%m")
        st.session_state.pop("arrivals_cal_msg", None)
        _fragment_rerun()

    # ── Cuadrícula ──
    for columna, etiqueta in zip(
        st.columns(7), ("Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb")
    ):
        columna.markdown(
            f"<div class='arrivals-cal-head'>{etiqueta}</div>", unsafe_allow_html=True
        )

    dias_del_mes = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    desplazamiento = (month_start.weekday() + 1) % 7  # domingo = columna 0
    semanas = math.ceil((desplazamiento + dias_del_mes.day) / 7)

    for semana in range(semanas):
        columnas = st.columns(7)
        for posicion, columna in enumerate(columnas):
            numero = semana * 7 + posicion - desplazamiento + 1
            with columna:
                if numero < 1 or numero > dias_del_mes.day:
                    st.markdown("<div class='arrivals-cal-pad'></div>", unsafe_allow_html=True)
                    continue

                dia = month_start.replace(day=numero)
                fecha_iso = dia.strftime("%Y-%m-%d")
                llegadas = counts.get(fecha_iso, 0)
                es_hoy = dia == today_key
                es_activo = active_key is not None and dia == active_key
                etiqueta_dia = f"{numero}·{llegadas}" if llegadas else str(numero)

                if es_activo:
                    prefijo = "arrival_cal_sel_"
                    ayuda = f"{llegadas} llegada(s) · este día ya está filtrado en la tabla"
                elif llegadas:
                    prefijo = "arrival_cal_hit_"
                    ayuda = (
                        f"{llegadas} llegada{'s' if llegadas != 1 else ''}"
                        " · clic para ver la tabla"
                    )
                elif es_hoy:
                    prefijo = "arrival_cal_today_"
                    ayuda = "Hoy · sin coincidencias"
                else:
                    prefijo = "arrival_cal_miss_"
                    ayuda = "Sin coincidencias"

                if st.button(
                    etiqueta_dia,
                    key=f"{prefijo}{fecha_iso.replace('-', '')}",
                    help=ayuda,
                    use_container_width=True,
                ):
                    if llegadas:
                        st.session_state.pop("arrivals_cal_msg", None)
                        _apply_arrival_date(dia)
                    else:
                        st.session_state["arrivals_cal_msg"] = (
                            f"No hay reservas para {dia.strftime('%B %d, %Y')}."
                        )

    if not any(clave.startswith(month_start.strftime("%Y-%m")) for clave in counts):
        st.caption("Este mes no tiene llegadas registradas. Usa ◀ ▶ para moverte a otro mes.")

    mensaje = st.session_state.pop("arrivals_cal_msg", "")
    if mensaje:
        st.warning(mensaje)


def _arrivals_card_body() -> None:
    """Popup con todas las fechas de check-in; al hacer clic filtra la tabla."""
    # ── Total de reservas en la esquina superior derecha del popup ──
    # Es el mismo dato que el badge "TOTAL RESERVAS" del tablero: si hay un
    # filtro activo (check-out, fecha de llegada o busqueda) pasa a
    # "RESERVAS FILTRADAS" con la cantidad que quedo visible.
    _df_total = cargar_reservaciones()
    _prev_total, _filtros_total = apply_filters(_df_total)
    total_display = len(_prev_total) if _filtros_total else len(_df_total)
    total_label = "RESERVAS FILTRADAS" if _filtros_total else "TOTAL RESERVAS"

    st.markdown(
        """
        <style>
        /* El popup ya es position:relative, asi que el badge se ancla a su
           esquina superior derecha, a la izquierda de la X de cerrar. */
        .st-key-arrivals_total_badge {
            position: relative !important;
            top: auto; right: auto;
            align-self: flex-end;
            width: auto !important;
            max-width: none !important;
            margin: 0 0 6px 0;
            z-index: 5;
        }
        .arrivals-total-pill {
            display: inline-flex; align-items: center; gap: 8px;
            background: #080808; border: 1px solid #1e1e1e; border-radius: 999px;
            padding: 4px 11px; white-space: nowrap;
        }
        .arrivals-total-pill .atp-label {
            color: #71879a; font-size: 9px; font-weight: 800;
            letter-spacing: .7px; text-transform: uppercase;
        }
        .arrivals-total-pill .atp-value {
            color: #00e5ff; font-size: 14px; font-weight: 900; line-height: 1;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container(key="arrivals_total_badge"):
        st.markdown(
            f'<div class="arrivals-total-pill"><span class="atp-label">{total_label}</span>'
            f'<span class="atp-value">{total_display}</span></div>',
            unsafe_allow_html=True,
        )

    dates = _arrival_dates_summary()

    if not dates:
        st.info("No hay fechas de check-in registradas todavia.")
        st.button("Cerrar", use_container_width=True, key="close_arrivals_empty",
                  on_click=_close_card, args=("arrivals_flipped",))
        return

    active = date_from_filter(str(st.query_params.get("fecha_date", "")))
    active_key = datetime(active.year, active.month, active.day) if active else None

    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;font-weight:700;letter-spacing:1px;"
        "text-transform:uppercase;text-align:center;margin-bottom:10px;'>"
        f"{len(dates)} fechas de llegada · haz clic para ver las reservas de ese dia</div>",
        unsafe_allow_html=True,
    )

    # ── Selector de vista: lista (como antes) o almanaque ──
    vista = st.session_state.get("arrivals_view", "lista")
    if vista not in ARRIVALS_VIEWS:
        vista = "lista"
    # La clave cambia con la vista activa para que el CSS pueda resaltarla.
    vista_cols = st.columns(2)
    if vista_cols[0].button(
        "📋 Lista",
        key="arrivals_view_list_sel" if vista == "lista" else "arrivals_view_list",
        use_container_width=True,
        help="Ver las fechas como lista",
    ):
        st.session_state["arrivals_view"] = "lista"
        st.session_state.pop("arrivals_cal_msg", None)
    if vista_cols[1].button(
        "📅 Almanaque",
        key="arrivals_view_cal_sel" if vista == "almanaque" else "arrivals_view_calendar",
        use_container_width=True,
        help="Ver las fechas en un calendario mensual",
    ):
        st.session_state["arrivals_view"] = "almanaque"
        st.session_state.pop("arrivals_cal_msg", None)
    vista = st.session_state.get("arrivals_view", "lista")

    if vista == "almanaque":
        _render_arrivals_calendar(dates, active)
    else:
        query = st.text_input(
            "Buscar fecha",
            key="arrivals_date_search",
            placeholder="Ej: March, 2026, 21…",
            label_visibility="collapsed",
        ).strip().lower()

        if query:
            dates = [item for item in dates if query in item[1].lower()]
            if not dates:
                st.warning("Ninguna fecha coincide con la busqueda.")

        st.markdown(
            """
            <style>
            .st-key-arrivals_list button {
                justify-content:flex-start !important;
                text-align:left !important;
                background:#0a0a0a !important;
                border:1px solid #1e1e1e !important;
                color:#eafaff !important;
                font: 600 13px/1.2 'Segoe UI', sans-serif !important;
                padding:7px 12px !important;
                border-radius:8px !important;
            }
            .st-key-arrivals_list button:hover {
                border-color:#00e5ff !important;
                color:#00e5ff !important;
                background:#06171c !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        with st.container(key="arrivals_list", height=380):
            current_month = ""
            for day, label, count in dates:
                month_label = day.strftime("%B %Y").upper()
                if month_label != current_month:
                    current_month = month_label
                    st.markdown(
                        "<div style='color:#D4AF37;font-size:10px;font-weight:800;letter-spacing:1.4px;"
                        "margin:10px 0 6px;border-left:3px solid #D4AF37;padding-left:8px;'>"
                        f"{month_label}</div>",
                        unsafe_allow_html=True,
                    )

                is_active = active_key is not None and day == active_key
                prefix = "▸ " if is_active else ""
                if st.button(
                    f"{prefix}{label}   ·   {count} reserva{'s' if count != 1 else ''}",
                    key=f"arrival_date_{day.strftime('%Y%m%d')}",
                    use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    _apply_arrival_date(day)

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    left, right = st.columns(2)
    if left.button("🧹 Ver todas", use_container_width=True, key="clear_arrivals_filter"):
        if "fecha_date" in st.query_params:
            del st.query_params["fecha_date"]
        st.query_params["skip_splash"] = "1"
        st.session_state.pop("arrivals_cal_msg", None)
        st.session_state["arrivals_flipped"] = False
        st.rerun()
    right.button("Cerrar", use_container_width=True, key="close_arrivals_dialog",
                 on_click=_close_card, args=("arrivals_flipped",))


REMINDER_SLOTS = 10


def _reminder_display_date(value: object) -> str:
    parsed = parse_fecha(value)
    return parsed.strftime("%B %d, %Y") if parsed else "—"


def _reminder_input_date(value: object) -> date:
    """Convierte lo que venga de Supabase (string ISO, Timestamp, None) a `date`."""
    parsed = parse_fecha(value)
    if parsed:
        return parsed.date() if isinstance(parsed, datetime) else parsed
    return ahora_cr().date()


def _reminders_card_body() -> None:
    """Popup con la lista de recordatorios (Activity / Active Date / Due Date).

    Un clic sobre la actividad la pone en modo edicion en la misma fila (sin
    tener que abrir el popup EDIT de 10 filas). Streamlit no distingue doble
    clic de clic simple, asi que un solo clic ya activa la edicion inline.
    """
    df = cargar_reminders()
    editing_id = st.session_state.get("reminder_inline_edit_id")

    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;font-weight:700;letter-spacing:1px;"
        "text-transform:uppercase;text-align:center;margin-bottom:10px;'>"
        "Avisos y restricciones vigentes · clic en la actividad para editarla</div>",
        unsafe_allow_html=True,
    )

    if df.empty:
        st.info("No hay reminders registrados todavia. Usa EDITAR para agregar el primero.")
    else:
        st.markdown(
            """
            <style>
            .reminder-row {
                display:grid;
                grid-template-columns: 2.2fr 1fr 1fr;
                gap:10px;
                padding:9px 12px;
                border:1px solid #2a2205;
                border-radius:8px;
                background:#120e02;
                margin-bottom:6px;
            }
            .reminder-row.head {
                background:transparent;
                border:none;
                color:#D97706;
                font-size:10px;
                font-weight:800;
                letter-spacing:1.2px;
                text-transform:uppercase;
                padding:0 12px;
            }
            .reminder-row .date-cell { color:#eafaff; font-size:13px; font-weight:600; }
            .st-key-reminders_list .st-key-reminder_activity_btn_container button,
            [class*="st-key-reminder_activity_btn_"] button {
                background:transparent !important;
                border:none !important;
                color:#FACC15 !important;
                font-weight:700 !important;
                font-size:13px !important;
                text-align:left !important;
                justify-content:flex-start !important;
                padding:0 !important;
                width:100% !important;
            }
            [class*="st-key-reminder_activity_btn_"] button:hover {
                color:#FFE580 !important;
                text-decoration:underline !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div class='reminder-row head'><div>ACTIVITY</div><div>ACTIVE DATE</div>"
            "<div>DUE DATE</div></div>",
            unsafe_allow_html=True,
        )
        with st.container(height=420, key="reminders_list"):
            for _, row in df.iterrows():
                row_id = row.get("id")
                if editing_id is not None and row_id == editing_id:
                    _reminder_inline_edit_row(row)
                    continue

                activity = str(row.get("activity", "")).strip() or "—"
                active_date = _reminder_display_date(row.get("active_date"))
                due_date = _reminder_display_date(row.get("due_date"))
                c1, c2, c3 = st.columns([2.2, 1, 1])
                with c1:
                    if st.button(
                        activity, key=f"reminder_activity_btn_{row_id}",
                        use_container_width=True,
                    ):
                        st.session_state["reminder_inline_edit_id"] = row_id
                        st.session_state["reminders_flipped"] = True
                        st.rerun()
                c2.markdown(f"<div class='date-cell'>{active_date}</div>", unsafe_allow_html=True)
                c3.markdown(f"<div class='date-cell'>{due_date}</div>", unsafe_allow_html=True)

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    left, right = st.columns(2)
    if left.button("✏️ EDIT", use_container_width=True, key="open_reminders_edit_btn"):
        st.session_state["reminders_flipped"] = False
        st.session_state["open_reminders_edit"] = True
        st.rerun()
    if right.button("Cerrar", use_container_width=True, key="close_reminders_dialog"):
        st.session_state.pop("reminder_inline_edit_id", None)
        st.session_state["reminders_flipped"] = False
        st.rerun()


def _reminder_inline_edit_row(row: dict) -> None:
    """Renderiza la fila `row` en modo edicion inline dentro de reminders_dialog."""
    row_id = row.get("id")
    c1, c2, c3 = st.columns([2.2, 1, 1])
    activity = c1.text_input(
        "Activity", value=str(row.get("activity", "") or ""),
        key=f"reminder_inline_activity_{row_id}", label_visibility="collapsed",
    )
    active_date = c2.date_input(
        "Active Date", value=_reminder_input_date(row.get("active_date")),
        key=f"reminder_inline_active_{row_id}", label_visibility="collapsed",
    )
    due_date = c3.date_input(
        "Due Date", value=_reminder_input_date(row.get("due_date")),
        key=f"reminder_inline_due_{row_id}", label_visibility="collapsed",
    )
    s1, s2, s3 = st.columns(3)
    if s1.button("💾 Guardar", key=f"reminder_inline_save_{row_id}", use_container_width=True):
        activity = (activity or "").strip()
        if activity:
            actualizar_reminder(row_id, activity, active_date, due_date)
        else:
            eliminar_reminder(row_id)
        st.session_state.pop("reminder_inline_edit_id", None)
        st.session_state["reminders_flipped"] = True
        st.rerun()
    if s2.button("🗑️ Borrar", key=f"reminder_inline_delete_{row_id}", use_container_width=True):
        eliminar_reminder(row_id)
        st.session_state.pop("reminder_inline_edit_id", None)
        st.session_state["reminders_flipped"] = True
        st.rerun()
    if s3.button("Cancelar", key=f"reminder_inline_cancel_{row_id}", use_container_width=True):
        st.session_state.pop("reminder_inline_edit_id", None)
        st.session_state["reminders_flipped"] = True
        st.rerun()
    st.markdown("<hr style='border-color:#2a2205;margin:8px 0;'>", unsafe_allow_html=True)


@st.dialog("✏️ Editar Reminders", width="large")
def reminder_edit_dialog() -> None:
    """Formulario con hasta 10 filas para crear/editar/borrar reminders."""
    df = cargar_reminders()
    existing = df.to_dict("records") if not df.empty else []

    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;font-weight:700;letter-spacing:1px;"
        "text-transform:uppercase;text-align:center;margin-bottom:10px;'>"
        "Completa la actividad para guardar la fila · borra el texto para eliminarla</div>",
        unsafe_allow_html=True,
    )

    with st.form("reminder_edit_form"):
        slots = []
        for i in range(REMINDER_SLOTS):
            row = existing[i] if i < len(existing) else {}
            row_id = row.get("id")
            st.markdown(f"**Fila {i + 1}**")
            c1, c2, c3 = st.columns([2, 1, 1])
            activity = c1.text_input(
                "Activity", value=str(row.get("activity", "") or ""),
                key=f"rem_activity_{i}", label_visibility="collapsed",
                placeholder="Ej: La Finca restaurant cerrado",
            )
            active_date = c2.date_input(
                "Active Date", value=_reminder_input_date(row.get("active_date")),
                key=f"rem_active_{i}",
            )
            due_date = c3.date_input(
                "Due Date", value=_reminder_input_date(row.get("due_date")),
                key=f"rem_due_{i}",
            )
            slots.append((row_id, activity, active_date, due_date))

        submitted = st.form_submit_button("💾 Guardar", use_container_width=True)

    if submitted:
        for row_id, activity, active_date, due_date in slots:
            activity = (activity or "").strip()
            if activity:
                if row_id is not None:
                    actualizar_reminder(row_id, activity, active_date, due_date)
                else:
                    insertar_reminder(activity, active_date, due_date)
            elif row_id is not None:
                eliminar_reminder(row_id)
        st.session_state["reminders_flipped"] = True
        st.rerun()

    if st.button("Cerrar sin guardar", use_container_width=True, key="close_reminder_edit_dialog"):
        st.session_state["reminders_flipped"] = True
        st.rerun()


# -----------------------------------------------------------------------------
# Directorio Telefónico — popups
# -----------------------------------------------------------------------------

def _directorio_inline_edit_row(row: dict) -> None:
    """Renderiza `row` en modo edición inline dentro de directorio_dialog()."""
    row_id = row.get("id")
    c1, c2 = st.columns(2)
    colaborador = c1.text_input(
        "Colaborador", value=str(row.get("colaborador", "") or ""),
        key=f"dir_inline_colaborador_{row_id}",
    )
    departamento = c2.text_input(
        "Departamento *", value=str(row.get("departamento", "") or ""),
        key=f"dir_inline_departamento_{row_id}",
    )
    nombre_puesto = st.text_input(
        "Nombre / Puesto *", value=str(row.get("nombre_puesto", "") or ""),
        key=f"dir_inline_puesto_{row_id}",
    )
    c3, c4, c5 = st.columns(3)
    correo = c3.text_input(
        "Correo Electrónico", value=str(row.get("correo_electronico", "") or ""),
        key=f"dir_inline_correo_{row_id}",
    )
    extension = c4.text_input(
        "Extensión", value=str(row.get("extension", "") or ""),
        key=f"dir_inline_ext_{row_id}",
    )
    telefono = c5.text_input(
        "Teléfono de Contacto", value=str(row.get("telefono_contacto", "") or ""),
        key=f"dir_inline_tel_{row_id}",
    )
    s1, s2, s3 = st.columns(3)
    if s1.button("💾 Guardar", key=f"dir_inline_save_{row_id}", use_container_width=True):
        if not departamento.strip() or not nombre_puesto.strip():
            st.error("Departamento y Nombre / Puesto son obligatorios.")
        else:
            actualizar_colaborador(row_id, {
                "colaborador": colaborador.strip(),
                "departamento": departamento.strip(),
                "nombre_puesto": nombre_puesto.strip(),
                "correo_electronico": correo.strip(),
                "extension": extension.strip(),
                "telefono_contacto": telefono.strip(),
            })
            st.session_state.pop("directorio_inline_edit_id", None)
            st.session_state["open_directorio"] = True
            st.rerun()
    if s2.button("🗑️ Borrar", key=f"dir_inline_delete_{row_id}", use_container_width=True):
        eliminar_colaborador(row_id)
        st.session_state.pop("directorio_inline_edit_id", None)
        st.session_state["open_directorio"] = True
        st.rerun()
    if s3.button("Cancelar", key=f"dir_inline_cancel_{row_id}", use_container_width=True):
        st.session_state.pop("directorio_inline_edit_id", None)
        st.session_state["open_directorio"] = True
        st.rerun()
    st.markdown("<hr style='border-color:#1a1a1a;margin:8px 0;'>", unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# Notas (bloc de notas con links, guardado en Supabase)
# -----------------------------------------------------------------------------
NOTAS_TABLE = "notas"
NOTAS_COLORES = {
    "Cian": "#00e5ff",
    "Dorado": "#d4af37",
    "Verde": "#4ade80",
    "Rojo": "#f87171",
    "Morado": "#a78bfa",
    "Naranja": "#fb923c",
    "Rosa": "#f472b6",
    "Azul": "#60a5fa",
}
NOTAS_SQL = """create table if not exists public.notas (
  id bigint generated always as identity primary key,
  titulo text not null default '',
  texto text not null default '',
  categoria text not null default '',
  color text not null default '#00e5ff',
  links jsonb not null default '[]'::jsonb,
  fijada boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);"""

NOTAS_CSS = """
<style>
div[data-testid="stDialog"]:has(.notas-root), div[data-testid="stDialog"]:has(.notas-root) > div, div[data-testid="stDialog"]:has(.notas-root) > div > div, div[role="dialog"]:has(.notas-root) { background:#080D12 !important; }
.notas-hero { display:flex; justify-content:space-between; align-items:flex-end; gap:16px; flex-wrap:wrap; border-bottom:1px solid rgba(0,229,255,.16); padding-bottom:12px; margin-bottom:14px; }
.notes-kicker { color:#00e5ff; font-size:10px; letter-spacing:3px; font-weight:700; }
.notes-title { color:#ffffff; font-size:24px; font-weight:800; letter-spacing:2px; line-height:1.15; }
.notes-sub { color:#6b8196; font-size:11px; letter-spacing:.5px; margin-top:2px; }
.notes-stats { display:flex; gap:22px; }
.notes-stat b { color:#ffffff; font-size:22px; font-weight:800; display:block; line-height:1; }
.notes-stat span { color:#6b8196; font-size:9px; letter-spacing:1.5px; text-transform:uppercase; }
.notes-section { color:#8fa3b5; font-size:11px; font-weight:700; letter-spacing:2px; margin:16px 0 8px 0; display:flex; gap:8px; align-items:center; }
.notes-section::after { content:""; flex:1; height:1px; background:linear-gradient(90deg, rgba(0,229,255,.28), transparent); }
.notes-count { color:#4a5a6a; font-size:11px; margin:8px 0 4px 0; }
html body [class*="st-key-nota_card_"] { background:#0D1821 !important; border:1px solid rgba(0,229,255,.14) !important; border-radius:14px !important; box-shadow:0 0 8px rgba(0,229,255,.05) !important; }
html body [class*="st-key-nota_card_"] button { min-height:30px !important; padding:2px 6px !important; font-size:11px !important; font-weight:600 !important; letter-spacing:.3px !important; background:transparent !important; border:1px solid rgba(0,229,255,.2) !important; border-radius:8px !important; color:#9fb3c4 !important; box-shadow:none !important; }
html body [class*="st-key-nota_card_"] button:hover { border-color:rgba(0,229,255,.5) !important; color:#eafaff !important; }
.nota-card { display:flex; flex-direction:column; gap:6px; }
.nota-accent { height:2px; border-radius:2px; margin-bottom:2px; opacity:.85; }
.nota-meta { display:flex; justify-content:space-between; align-items:center; gap:6px; min-height:20px; }
.nota-cat { font-size:9px; font-weight:700; letter-spacing:1px; text-transform:uppercase; border:1px solid; border-radius:999px; padding:2px 8px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:70%; }
.nota-pin { color:#fbbf24; font-size:9px; font-weight:800; letter-spacing:1px; white-space:nowrap; }
.nota-title { color:#ffffff; font-weight:700; font-size:15px; line-height:1.3; height:39px; overflow:hidden; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; word-break:break-word; }
.nota-text { color:#8fa3b5; font-size:12px; line-height:1.5; height:72px; overflow:hidden; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; word-break:break-word; }
.nota-foot { color:#4f6375; font-size:10px; line-height:1.4; }
.nota-view-text { color:#c9d6e2; font-size:14px; line-height:1.65; white-space:pre-wrap; word-break:break-word; margin:10px 0; }
.nota-links { margin:8px 0; display:flex; flex-wrap:wrap; gap:6px; }
.nota-links a { font-size:11px; font-weight:700; color:#38bdf8 !important; text-decoration:none !important; border:1px solid #1e3a4a; background:#06121a; padding:4px 9px; border-radius:7px; }
.nota-links a:hover { border-color:#00e5ff; }
div[data-testid="stDialog"]:has(.notas-root) h1, div[data-testid="stDialog"]:has(.notas-root) h2, div[data-testid="stDialog"]:has(.notas-root) h3 { color:#ffffff !important; }
div[data-testid="stDialog"]:has(.notas-root) [data-baseweb="select"] > div, div[data-testid="stDialog"]:has(.notas-root) [data-baseweb="input"], div[data-testid="stDialog"]:has(.notas-root) [data-baseweb="base-input"] { background:#0D1821 !important; border-color:rgba(0,229,255,.18) !important; color:#e6f1f8 !important; }
div[data-testid="stDialog"]:has(.notas-root) input { color:#e6f1f8 !important; -webkit-text-fill-color:#e6f1f8 !important; }
div[data-testid="stDialog"]:has(.notas-root) [data-baseweb="select"] span, div[data-testid="stDialog"]:has(.notas-root) [data-baseweb="select"] svg { color:#c9d6e2 !important; fill:#c9d6e2 !important; }
html body [class*="st-key-nota_card_"] [data-testid="stHorizontalBlock"] { margin-top:12px !important; }
div[data-testid="stDialog"]:has(.notas-root) [data-testid="stSelectbox"] div[role="group"] { background:#0D1821 !important; border:1px solid rgba(0,229,255,.18) !important; border-radius:10px !important; }
div[data-testid="stDialog"]:has(.notas-root) [data-testid="stSelectbox"] input[role="combobox"] { color:#e6f1f8 !important; -webkit-text-fill-color:#e6f1f8 !important; }
.nota-foot { margin-bottom:12px; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]), [data-testid="stPopoverBody"]:has([class*="st-key-nota_dup_"]) { background:#0D1821 !important; border:1px solid rgba(0,229,255,.25) !important; border-radius:12px !important; box-shadow:0 8px 24px rgba(0,0,0,.6) !important; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) p, div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) label { color:#8fa3b5 !important; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) [class*="st-key-nota_"] button { background:transparent !important; border:1px solid rgba(0,229,255,.2) !important; border-radius:8px !important; color:#c9d6e2 !important; font-size:12px !important; font-weight:600 !important; min-height:32px !important; box-shadow:none !important; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) [class*="st-key-nota_del_"] button { border-color:rgba(248,113,113,.45) !important; color:#fca5a5 !important; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) [class*="st-key-nota_"] button:hover { border-color:rgba(0,229,255,.5) !important; color:#ffffff !important; }
div[data-baseweb="popover"]:has([class*="st-key-nota_dup_"]) input { color:#e6f1f8 !important; background:#0D1821 !important; }
</style>
"""


def _nota_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw
    return raw


def _nota_host(url: str) -> str:
    return url.split("//", 1)[-1].split("/")[0]


@st.cache_data(ttl=60, show_spinner=False)
def cargar_notas() -> list[dict]:
    response = (
        supabase.table(NOTAS_TABLE)
        .select("*")
        .order("fijada", desc=True)
        .order("updated_at", desc=True)
        .execute()
    )
    return response.data or []


def guardar_nota(data: dict, nota_id: object | None = None) -> None:
    payload = {**data, "updated_at": datetime.now().astimezone().isoformat()}
    if nota_id is None:
        supabase.table(NOTAS_TABLE).insert(payload).execute()
    else:
        supabase.table(NOTAS_TABLE).update(payload).eq("id", nota_id).execute()
    st.cache_data.clear()


def eliminar_nota(nota_id: object) -> None:
    supabase.table(NOTAS_TABLE).delete().eq("id", nota_id).execute()
    st.cache_data.clear()


def _nota_fecha(valor: object) -> str:
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def _nota_fechas_txt(nota: dict) -> str:
    creada = _nota_fecha(nota.get("created_at"))
    actualizada = _nota_fecha(nota.get("updated_at"))
    partes = []
    if creada:
        partes.append(f"Creada {creada}")
    if actualizada:
        partes.append(f"Actualizada {actualizada}")
    return " · ".join(partes)


def _nota_cat_html(nota: dict) -> str:
    color = nota.get("color") or "#00e5ff"
    categoria = (nota.get("categoria") or "").strip()
    if not categoria:
        return ""
    return (
        f'<span class="nota-cat" style="color:{color};border-color:{color};">'
        f"{html.escape(categoria)}</span>"
    )


def _nota_card_html(nota: dict) -> str:
    color = nota.get("color") or "#00e5ff"
    titulo = html.escape(nota.get("titulo") or "(sin título)")
    texto = html.escape(nota.get("texto") or "").replace("\n", "<br>")
    pin = '<span class="nota-pin">📌 PINNED</span>' if nota.get("fijada") else ""
    n_links = len([lk for lk in (nota.get("links") or []) if _nota_url(lk.get("url", ""))])
    links_txt = f"🔗 {n_links} link{'s' if n_links != 1 else ''}" if n_links else "&nbsp;"
    return (
        '<div class="nota-card">'
        f'<div class="nota-accent" style="background:{color};"></div>'
        f'<div class="nota-meta">{_nota_cat_html(nota)}{pin}</div>'
        f'<div class="nota-title">{titulo}</div>'
        f'<div class="nota-text">{texto}</div>'
        f'<div class="nota-foot">{links_txt}</div>'
        f'<div class="nota-foot">{_nota_fechas_txt(nota)}</div>'
        "</div>"
    )


def _nota_ver_html(nota: dict) -> str:
    color = nota.get("color") or "#00e5ff"
    titulo = html.escape(nota.get("titulo") or "(sin título)")
    texto = html.escape(nota.get("texto") or "")
    pin = '<span class="nota-pin">📌 PINNED</span>' if nota.get("fijada") else ""
    links_html = ""
    for lk in nota.get("links") or []:
        url = _nota_url(lk.get("url", ""))
        if not url:
            continue
        nombre = (lk.get("nombre") or "").strip() or _nota_host(url)
        links_html += (
            f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">'
            f"🔗 {html.escape(nombre)}</a>"
        )
    fechas = _nota_fechas_txt(nota)
    return (
        f'<div class="nota-accent" style="background:{color};"></div>'
        f'<div class="nota-meta">{_nota_cat_html(nota)}{pin}</div>'
        f'<div style="color:#ffffff;font-weight:800;font-size:22px;line-height:1.25;margin-top:6px;">{titulo}</div>'
        + (f'<div class="nota-view-text">{texto}</div>' if texto else "")
        + (f'<div class="nota-links">{links_html}</div>' if links_html else "")
        + (f'<div class="nota-foot">{fechas}</div>' if fechas else "")
    )


def _render_nota_card(nota: dict, confirmar_id: object) -> None:
    nid = nota["id"]
    fijada = bool(nota.get("fijada"))
    with st.container(key=f"nota_card_{nid}", height=300, border=True):
        st.markdown(_nota_card_html(nota), unsafe_allow_html=True)
        if confirmar_id == nid:
            st.markdown(
                "<div style='color:#f87171;font-size:12px;font-weight:700;margin-top:4px;'>¿Borrar esta nota?</div>",
                unsafe_allow_html=True,
            )
            s1, s2 = st.columns(2)
            if s1.button("Sí, borrar", key=f"nota_si_{nid}", use_container_width=True):
                try:
                    eliminar_nota(nid)
                except Exception as e:
                    st.error(f"No se pudo borrar: {e}")
                st.session_state.pop("notas_confirmar_borrar", None)
                st.rerun(scope="fragment")
            if s2.button("No", key=f"nota_no_{nid}", use_container_width=True):
                st.session_state.pop("notas_confirmar_borrar", None)
                st.rerun(scope="fragment")
            return
        a1, a2, a3, a4 = st.columns([1, 1, 1.25, 0.6], gap="small")
        if a1.button("Abrir", key=f"nota_ab_{nid}", use_container_width=True):
            st.session_state["notas_modo"] = "ver"
            st.session_state["notas_ver_id"] = nid
            st.rerun(scope="fragment")
        if a2.button("Editar", key=f"nota_ed_{nid}", use_container_width=True):
            st.session_state["notas_modo"] = "editar"
            st.session_state["notas_editando"] = nota
            st.session_state["notas_nonce"] = st.session_state.get("notas_nonce", 0) + 1
            st.rerun(scope="fragment")
        if a3.button("Quitar pin" if fijada else "Fijar", key=f"nota_pin_{nid}", use_container_width=True):
            try:
                guardar_nota({"fijada": not fijada}, nid)
            except Exception as e:
                st.error(f"No se pudo fijar: {e}")
            st.rerun(scope="fragment")
        with a4.popover("⋯", key=f"nota_mas_{nid}", use_container_width=True):
            if st.button("Duplicar", key=f"nota_dup_{nid}", use_container_width=True):
                try:
                    guardar_nota({
                        "titulo": (nota.get("titulo") or "").strip() + " (copia)",
                        "texto": nota.get("texto") or "",
                        "categoria": nota.get("categoria") or "",
                        "color": nota.get("color") or "#00e5ff",
                        "links": nota.get("links") or [],
                        "fijada": False,
                    })
                except Exception as e:
                    st.error(f"No se pudo duplicar: {e}")
                st.rerun(scope="fragment")
            nueva_cat = st.text_input(
                "Categoría", value=nota.get("categoria") or "", max_chars=40,
                key=f"nota_catchg_{nid}", placeholder="Nueva categoría",
            )
            if st.button("Cambiar categoría", key=f"nota_catok_{nid}", use_container_width=True):
                try:
                    guardar_nota({"categoria": nueva_cat.strip()}, nid)
                except Exception as e:
                    st.error(f"No se pudo cambiar: {e}")
                st.rerun(scope="fragment")
            if st.button("Eliminar", key=f"nota_del_{nid}", use_container_width=True):
                st.session_state["notas_confirmar_borrar"] = nid
                st.rerun(scope="fragment")


def _notas_grid(items: list[dict], confirmar_id: object) -> None:
    for i in range(0, len(items), 3):
        cols = st.columns(3, gap="medium")
        for col, nota in zip(cols, items[i:i + 3]):
            with col:
                _render_nota_card(nota, confirmar_id)


def _notas_ver(notas: list[dict]) -> None:
    """Vista ampliada de una nota."""
    nid = st.session_state.get("notas_ver_id")
    nota = next((x for x in notas if x.get("id") == nid), None)
    if nota is None:
        st.session_state["notas_modo"] = None
        st.rerun(scope="fragment")
    if st.button("← Volver a las notas", key=f"nota_volver_v_{nid}"):
        st.session_state["notas_modo"] = None
        st.session_state.pop("notas_ver_id", None)
        st.rerun(scope="fragment")
    st.markdown(_nota_ver_html(nota), unsafe_allow_html=True)
    v1, v2 = st.columns(2)
    if v1.button("✏️ Editar", key=f"nota_ed_v_{nid}", use_container_width=True):
        st.session_state["notas_modo"] = "editar"
        st.session_state["notas_editando"] = nota
        st.session_state["notas_nonce"] = st.session_state.get("notas_nonce", 0) + 1
        st.rerun(scope="fragment")
    if v2.button("Quitar pin" if nota.get("fijada") else "📌 Fijar", key=f"nota_pin_v_{nid}", use_container_width=True):
        try:
            guardar_nota({"fijada": not bool(nota.get("fijada"))}, nid)
        except Exception as e:
            st.error(f"No se pudo fijar: {e}")
        st.rerun(scope="fragment")


def _notas_editor() -> None:
    """Formulario para crear o editar una nota (dentro del mismo popup)."""
    nota = st.session_state.get("notas_editando")
    n = st.session_state.get("notas_nonce", 0)
    es_edicion = nota is not None

    if st.button("← Volver a las notas", key=f"nota_volver_{n}"):
        st.session_state["notas_modo"] = None
        st.rerun(scope="fragment")

    st.markdown(
        "<div style='color:#d4af37;font-size:13px;font-weight:800;letter-spacing:1.2px;margin:6px 0 10px 0;'>"
        + ("✏️ EDITAR NOTA" if es_edicion else "➕ NUEVA NOTA")
        + "</div>",
        unsafe_allow_html=True,
    )
    titulo = st.text_input("Título", value=(nota or {}).get("titulo", ""), max_chars=120, key=f"nota_tit_{n}")
    c1, c2 = st.columns([2, 1])
    categoria = c1.text_input(
        "Categoría / etiqueta", value=(nota or {}).get("categoria", ""), max_chars=40,
        placeholder="Ej. Restaurantes, Proveedores, Contactos", key=f"nota_cat_{n}",
    )
    nombres_color = list(NOTAS_COLORES.keys())
    color_actual = (nota or {}).get("color", "#00e5ff")
    idx_color = next((i for i, k in enumerate(nombres_color) if NOTAS_COLORES[k] == color_actual), 0)
    nombre_color = c2.selectbox("Color", nombres_color, index=idx_color, key=f"nota_col_{n}")
    texto = st.text_area("Texto", value=(nota or {}).get("texto", ""), height=150, key=f"nota_txt_{n}")

    # Cada fila de link tiene un id propio para que las claves de los widgets no se mezclen al quitar filas
    links_key = f"nota_links_{n}"
    if links_key not in st.session_state:
        iniciales = (nota or {}).get("links") or []
        filas = [
            {"rid": i, "nombre": lk.get("nombre", ""), "url": lk.get("url", "")}
            for i, lk in enumerate(iniciales)
        ] or [{"rid": 0, "nombre": "", "url": ""}]
        st.session_state[links_key] = filas
        st.session_state[f"{links_key}_next"] = len(filas)

    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;font-weight:800;letter-spacing:1px;margin-top:6px;'>LINKS</div>",
        unsafe_allow_html=True,
    )
    for fila in st.session_state[links_key]:
        rid = fila["rid"]
        l1, l2, l3 = st.columns([2, 4, 0.7])
        l1.text_input("Nombre", value=fila["nombre"], key=f"nota_ln_{n}_{rid}",
                      placeholder="Nombre (opcional)", label_visibility="collapsed")
        l2.text_input("URL", value=fila["url"], key=f"nota_lu_{n}_{rid}",
                      placeholder="https://...", label_visibility="collapsed")
        if l3.button("✖", key=f"nota_ld_{n}_{rid}", help="Quitar link"):
            st.session_state[links_key] = [f for f in st.session_state[links_key] if f["rid"] != rid]
            st.rerun(scope="fragment")
    if st.button("＋ Agregar link", key=f"nota_addlink_{n}"):
        nuevo = st.session_state[f"{links_key}_next"]
        st.session_state[f"{links_key}_next"] = nuevo + 1
        st.session_state[links_key].append({"rid": nuevo, "nombre": "", "url": ""})
        st.rerun(scope="fragment")

    b1, b2 = st.columns(2)
    if b1.button("💾 GUARDAR NOTA", use_container_width=True, type="primary", key=f"nota_guardar_{n}"):
        if not titulo.strip():
            st.error("Ponle un título a la nota.")
            return
        links = []
        for fila in st.session_state[links_key]:
            rid = fila["rid"]
            url = _nota_url(st.session_state.get(f"nota_lu_{n}_{rid}", ""))
            if not url:
                continue
            nombre = st.session_state.get(f"nota_ln_{n}_{rid}", "").strip()
            links.append({"nombre": nombre or _nota_host(url), "url": url})
        data = {
            "titulo": titulo.strip(),
            "texto": texto,
            "categoria": categoria.strip(),
            "color": NOTAS_COLORES[nombre_color],
            "links": links,
        }
        try:
            if es_edicion:
                guardar_nota(data, nota["id"])
            else:
                guardar_nota({**data, "fijada": False})
        except Exception as e:
            st.error(f"No se pudo guardar la nota: {e}")
            return
        st.session_state["notas_modo"] = None
        st.session_state.pop("notas_editando", None)
        st.rerun(scope="fragment")
    if b2.button("Cancelar", use_container_width=True, key=f"nota_cancelar_{n}"):
        st.session_state["notas_modo"] = None
        st.session_state.pop("notas_editando", None)
        st.rerun(scope="fragment")


@st.dialog("📝 Notes Center", width="large")
def notas_dialog() -> None:
    """Notes Center: crear, editar, fijar, duplicar, cambiar categoría, borrar y buscar."""
    st.markdown(NOTAS_CSS, unsafe_allow_html=True)
    st.markdown('<div class="notas-root"></div>', unsafe_allow_html=True)

    if st.session_state.get("notas_modo") in ("nueva", "editar"):
        _notas_editor()
        return

    try:
        notas = cargar_notas()
    except Exception as e:
        st.error(
            "No se pudieron leer las notas. Revisa que exista la tabla `notas` en Supabase "
            f"(SQL abajo). Detalle: {e}"
        )
        st.code(NOTAS_SQL, language="sql")
        return

    if st.session_state.get("notas_modo") == "ver":
        _notas_ver(notas)
        return

    total = len(notas)
    pinned_n = sum(1 for x in notas if x.get("fijada"))
    categorias = sorted({(x.get("categoria") or "").strip() for x in notas} - {""})

    st.markdown(
        '<div class="notas-hero">'
        "<div>"
        '<div class="notes-kicker">CONCIERGE MASTER · LUXURY EDITION</div>'
        '<div class="notes-title">NOTES CENTER</div>'
        '<div class="notes-sub">Intelligent Knowledge &amp; Information Management · '
        '<span style="color:#00e5ff;">● ACTIVE</span> · Your Knowledge Center</div>'
        "</div>"
        '<div class="notes-stats">'
        f'<div class="notes-stat"><b>{total:02d}</b><span>All Notes</span></div>'
        f'<div class="notes-stat"><b>{pinned_n:02d}</b><span>Pinned</span></div>'
        f'<div class="notes-stat"><b>{len(categorias):02d}</b><span>Categories</span></div>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    todas = "Todas las categorías"
    t1, t2, t3, t4, t5 = st.columns([3.2, 1.9, 1.7, 1.1, 1.5], gap="small", vertical_alignment="center")
    busqueda = t1.text_input(
        "Buscar", placeholder="Buscar por título, texto, categoría o link...",
        key="notas_busqueda", label_visibility="collapsed",
    )
    filtro_cat = t2.selectbox(
        "Categoría", [todas] + categorias, key="notas_filtro_cat", label_visibility="collapsed",
    )
    orden = t3.selectbox(
        "Ordenar", ["Más reciente", "Título A-Z", "Categoría"], key="notas_orden", label_visibility="collapsed",
    )
    solo_fijadas = t4.toggle("Fijadas", key="notas_solo_fijadas")
    if t5.button("➕ NUEVA NOTA", use_container_width=True, key="notas_btn_nueva"):
        st.session_state["notas_modo"] = "nueva"
        st.session_state["notas_editando"] = None
        st.session_state["notas_nonce"] = st.session_state.get("notas_nonce", 0) + 1
        st.rerun(scope="fragment")

    q = busqueda.strip().lower()
    visibles = []
    for nota in notas:
        if solo_fijadas and not nota.get("fijada"):
            continue
        if filtro_cat != todas and (nota.get("categoria") or "").strip() != filtro_cat:
            continue
        if q:
            bolsa = " ".join(
                [nota.get("titulo") or "", nota.get("texto") or "", nota.get("categoria") or ""]
                + [(lk.get("nombre") or "") + " " + (lk.get("url") or "") for lk in (nota.get("links") or [])]
            ).lower()
            if q not in bolsa:
                continue
        visibles.append(nota)
    if orden == "Título A-Z":
        visibles.sort(key=lambda x: (x.get("titulo") or "").lower())
    elif orden == "Categoría":
        visibles.sort(key=lambda x: ((x.get("categoria") or "").lower(), (x.get("titulo") or "").lower()))

    st.markdown(f'<div class="notes-count">{len(visibles)} de {total} notas</div>', unsafe_allow_html=True)
    if not visibles:
        st.info("No hay notas con este filtro. Usa ➕ NUEVA NOTA para crear una.")
        return

    confirmar_id = st.session_state.get("notas_confirmar_borrar")
    fijadas = [x for x in visibles if x.get("fijada")]
    resto = [x for x in visibles if not x.get("fijada")]
    if fijadas:
        st.markdown(f'<div class="notes-section">📌 PINNED · {len(fijadas):02d}</div>', unsafe_allow_html=True)
        _notas_grid(fijadas, confirmar_id)
    if resto:
        st.markdown(f'<div class="notes-section">ALL NOTES · {len(resto):02d}</div>', unsafe_allow_html=True)
        _notas_grid(resto, confirmar_id)


@st.dialog("📇 Directorio Telefónico", width="large")
def directorio_dialog() -> None:
    """Popup con el directorio de personal: ver, buscar, editar y agregar."""
    df = cargar_directorio()
    editing_id = st.session_state.get("directorio_inline_edit_id")

    # Ensanchar SOLO este popup. Streamlit monta el dialogo como
    # div[data-testid="stDialog"] (capa a pantalla completa) y la caja real es
    # su primer hijo: ahi va el ancho. Como los dialogs son exclusivos (solo
    # uno montado a la vez), este CSS aplica únicamente con el Directorio
    # abierto.
    st.markdown(
        """
        <style>
        div[data-testid="stDialog"] > div {
            width: 96vw !important;
            max-width: 1500px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;font-weight:700;letter-spacing:1px;"
        "text-transform:uppercase;text-align:center;margin-bottom:10px;'>"
        "Directorio telefónico y de contactos del personal · clic en un nombre para editarlo</div>",
        unsafe_allow_html=True,
    )

    top1, top2, top3 = st.columns([2.4, 1, 1])
    search = top1.text_input(
        "Buscar", key="directorio_search", label_visibility="collapsed",
        placeholder="🔍 Buscar por nombre, departamento, puesto, correo, extensión o teléfono...",
    )
    if top2.button("➕ NUEVO", use_container_width=True, key="open_directorio_new_btn"):
        st.session_state["open_directorio_new"] = True
        st.rerun()
    if top3.button("⬆ IMPORTAR", use_container_width=True, key="open_directorio_import_btn"):
        st.session_state["open_directorio_import"] = True
        st.rerun()

    view = df
    if search and search.strip():
        text = search.strip().lower()
        view = df[df.astype(str).apply(
            lambda row: row.str.lower().str.contains(text, na=False).any(), axis=1
        )]

    count_col, export_xlsx_col, export_pdf_col = st.columns([2.6, 1, 1])
    count_col.markdown(f"<div style='color:#4a5a6a;font-size:10px;margin:4px 0 8px;'>{len(view)} de {len(df)} registros</div>", unsafe_allow_html=True)
    # Exportar EXACTAMENTE lo que se está viendo en la tabla (respeta la
    # búsqueda activa), con los encabezados "bonitos" en español.
    export_headers = {v: k for k, v in DIRECTORIO_EXCEL_HEADERS.items()}
    export_view = view[[c for c in DIRECTORIO_COLUMNS if c in view.columns]] if not view.empty else view
    export_xlsx_col.download_button(
        "⬇ EXCEL", data=exportar_excel_bytes(export_view, headers=export_headers, sheet_name="Directorio"),
        file_name="directorio_telefonico.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True, disabled=view.empty, key="directorio_export_xlsx",
    )
    export_pdf_col.download_button(
        "⬇ PDF", data=exportar_pdf_bytes(export_view, headers=export_headers, title="Directorio Telefónico - Waldorf Astoria"),
        file_name="directorio_telefonico.pdf", mime="application/pdf",
        use_container_width=True, disabled=view.empty, key="directorio_export_pdf",
    )

    if df.empty:
        st.info("No hay colaboradores registrados todavía. Usa ➕ NUEVO o ⬆ IMPORTAR para cargar el directorio.")
    elif view.empty:
        st.warning("Ningún colaborador coincide con la búsqueda.")
    else:
        st.markdown(
            """
            <style>
            /* El encabezado usa las mismas columnas que las filas (antes era
               un grid aparte y los titulos no quedaban sobre su columna). */
            .dir-head {
                color:#00e5ff; font-size:9px; font-weight:800; letter-spacing:1px;
                text-transform:uppercase; padding:4px 0 6px;
            }
            /* Celdas: el texto largo (puesto, correo, extension) se ve completo.
               Si no cabe, baja de linea; ya no se recorta con puntos suspensivos. */
            .dir-cell {
                color:#dfeff8; font-size:12px; line-height:1.35;
                overflow-wrap:anywhere; padding:2px 0;
            }
            .dir-cell.dept { color:#8ca4ba; font-size:11px; }
            [class*="st-key-dir_name_btn_"] button {
                background:transparent !important; border:none !important; color:#00e5ff !important;
                font-weight:700 !important; font-size:12px !important; text-align:left !important;
                justify-content:flex-start !important; padding:0 !important; width:100% !important;
            }
            [class*="st-key-dir_name_btn_"] button:hover { color:#7cf3ff !important; text-decoration:underline !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        head_cols = st.columns(DIRECTORIO_ROW_RATIOS)
        for head_col, titulo in zip(head_cols, DIRECTORIO_HEADERS):
            head_col.markdown(f"<div class='dir-head'>{titulo}</div>", unsafe_allow_html=True)
        st.markdown(
            "<div style='height:1px;background:#1a1a1a;margin:0 0 4px;'></div>",
            unsafe_allow_html=True,
        )
        with st.container(height=430, key="directorio_list"):
            for _, row in view.iterrows():
                row_id = row.get("id")
                if editing_id is not None and row_id == editing_id:
                    _directorio_inline_edit_row(row)
                    continue
                c1, c2, c3, c4, c5, c6 = st.columns(DIRECTORIO_ROW_RATIOS)
                with c1:
                    if st.button(
                        str(row.get("colaborador", "") or "—"),
                        key=f"dir_name_btn_{row_id}", use_container_width=True,
                    ):
                        st.session_state["directorio_inline_edit_id"] = row_id
                        st.session_state["open_directorio"] = True
                        st.rerun()
                c2.markdown(f"<div class='dir-cell dept'>{safe_text(row.get('departamento', ''))}</div>", unsafe_allow_html=True)
                c3.markdown(f"<div class='dir-cell'>{safe_text(row.get('nombre_puesto', ''))}</div>", unsafe_allow_html=True)
                c4.markdown(f"<div class='dir-cell'>{safe_text(row.get('correo_electronico', ''))}</div>", unsafe_allow_html=True)
                c5.markdown(f"<div class='dir-cell'>{safe_text(row.get('extension', ''))}</div>", unsafe_allow_html=True)
                c6.markdown(f"<div class='dir-cell'>{safe_text(row.get('telefono_contacto', ''))}</div>", unsafe_allow_html=True)

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if st.button("Cerrar", use_container_width=True, key="close_directorio_dialog"):
        st.session_state.pop("directorio_inline_edit_id", None)
        st.rerun()


@st.dialog("➕ Nuevo Colaborador", width="large")
def directorio_new_dialog() -> None:
    """Popup para agregar un colaborador nuevo al directorio."""
    with st.form("directorio_new_form"):
        c1, c2 = st.columns(2)
        colaborador = c1.text_input("Colaborador", placeholder="Nombre del colaborador")
        departamento = c2.text_input("Departamento *", placeholder="Ej: Human Resources")
        nombre_puesto = st.text_input("Nombre / Puesto *", placeholder="Ej: HR Coordinator")
        c3, c4, c5 = st.columns(3)
        correo = c3.text_input("Correo Electrónico", placeholder="nombre.apellido@waldorfastoria.com")
        extension = c4.text_input("Extensión", placeholder="7210")
        telefono = c5.text_input("Teléfono de Contacto", placeholder="506 8888-8888")
        submitted = st.form_submit_button("💾 GUARDAR", use_container_width=True, type="primary")

    if submitted:
        if not departamento.strip() or not nombre_puesto.strip():
            st.error("Departamento y Nombre / Puesto son obligatorios.")
        else:
            insertar_colaborador({
                "colaborador": colaborador.strip(),
                "departamento": departamento.strip(),
                "nombre_puesto": nombre_puesto.strip(),
                "correo_electronico": correo.strip(),
                "extension": extension.strip(),
                "telefono_contacto": telefono.strip(),
            })
            st.success("Colaborador agregado correctamente.")
            st.session_state["open_directorio"] = True
            st.rerun()

    if st.button("Cerrar sin guardar", use_container_width=True, key="close_directorio_new_dialog"):
        st.session_state["open_directorio"] = True
        st.rerun()


@st.dialog("⬆ Importar Directorio desde Excel", width="large")
def directorio_import_dialog() -> None:
    """Popup para cargar el archivo `Directorio Telefonico.xlsx` (u otro con las
    mismas columnas) directamente a Supabase. Cada importación AGREGA filas
    nuevas; no reemplaza ni actualiza registros existentes."""
    st.markdown(
        "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>"
        "Sube un archivo .xlsx con las columnas: Colaborador, Departamento, "
        "Nombre / Puesto, Correo Electrónico, Extensión, Teléfono de Contacto "
        "(o sus equivalentes en snake_case). Cada fila se agrega como un registro nuevo.</div>",
        unsafe_allow_html=True,
    )
    uploaded = st.file_uploader("Archivo Excel", type=["xlsx", "xls"], key="directorio_import_file")

    if uploaded is not None:
        try:
            raw = pd.read_excel(uploaded)
        except Exception as exc:
            st.error(f"No se pudo leer el archivo: {exc}")
            return

        # Normaliza encabezados: acepta tanto los del Excel original
        # ("Colaborador", "Nombre / Puesto", ...) como snake_case.
        rename_map = {}
        for col in raw.columns:
            key = str(col).strip()
            if key in DIRECTORIO_EXCEL_HEADERS:
                rename_map[col] = DIRECTORIO_EXCEL_HEADERS[key]
            else:
                normalized = key.strip().lower().replace(" ", "_")
                if normalized in DIRECTORIO_COLUMNS:
                    rename_map[col] = normalized
        raw = raw.rename(columns=rename_map)

        missing = [c for c in ("departamento", "nombre_puesto") if c not in raw.columns]
        if missing:
            st.error(f"Al archivo le faltan columnas obligatorias: {', '.join(missing)}.")
            return

        for column in DIRECTORIO_COLUMNS:
            if column not in raw.columns:
                raw[column] = ""

        preview = raw[DIRECTORIO_COLUMNS].copy()
        preview = preview.dropna(subset=["departamento", "nombre_puesto"], how="all")
        for column in DIRECTORIO_COLUMNS:
            preview[column] = preview[column].apply(lambda v: "" if pd.isna(v) else str(v).strip())
        preview = preview[(preview["departamento"] != "") | (preview["nombre_puesto"] != "")]

        st.markdown(f"<div style='color:#00e5ff;font-size:11px;margin:6px 0;'>{len(preview)} filas listas para importar:</div>", unsafe_allow_html=True)
        st.dataframe(preview, use_container_width=True, height=280)

        if st.button(f"⬆ IMPORTAR {len(preview)} REGISTROS", use_container_width=True, type="primary", key="confirm_directorio_import"):
            records = preview.to_dict("records")
            insertar_colaboradores_lote(records)
            st.success(f"{len(records)} colaboradores importados correctamente.")
            st.session_state["open_directorio"] = True
            st.rerun()

    if st.button("Cerrar", use_container_width=True, key="close_directorio_import_dialog"):
        st.session_state["open_directorio"] = True
        st.rerun()


@st.dialog("👥 Huéspedes", width="large")
def guests_dialog() -> None:
    """Popup: lista los nombres de huéspedes que aparecen actualmente en la
    tabla principal (respeta los filtros de fecha/checkout/búsqueda que
    estén activos en ese momento). Clic en un nombre abre su ficha de
    contacto extra (teléfono + detalles), guardada en la tabla `guests`."""
    limpiar_guests_checkout()
    df = cargar_reservaciones()
    filtered, filters = apply_filters(df)

    if filters:
        captions = []
        if "checkout" in filters:
            captions.append("Check-out: " + safe_text(filters["checkout"]))
        if "arrival" in filters:
            captions.append("Check-in: " + safe_text(filters["arrival"]))
        if "search" in filters:
            captions.append("Búsqueda: " + safe_text(filters["search"]))
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Mostrando huéspedes de las reservas "
            "filtradas — " + " | ".join(captions) + "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Mostrando TODOS los huéspedes "
            "(no hay filtro de fecha/checkout/búsqueda activo).</div>",
            unsafe_allow_html=True,
        )

    # Un mismo nombre puede tener varias reservas en el filtro actual; si
    # AL MENOS una ya hizo checkout, se marca con el mismo icono 🏃 que usa
    # la tabla principal.
    status_by_name: dict[str, bool] = {}
    reservation_count_by_name: dict[str, int] = {}
    for _, row in filtered.iterrows():
        raw_name = row.get("name", "")
        if raw_name is None or pd.isna(raw_name):
            continue
        nombre = str(raw_name).strip()
        if not nombre or nombre.lower() in {"nan", "none", "null"}:
            continue
        checked_out = es_checkout_pasado(row.get("check_out"))
        status_by_name[nombre] = status_by_name.get(nombre, False) or checked_out
        reservation_count_by_name[nombre] = reservation_count_by_name.get(nombre, 0) + 1

    names = sorted(status_by_name.keys())
    total_reservations = len(filtered)
    unique_named_reservations = sum(reservation_count_by_name.values())
    repeated_name_reservations = max(unique_named_reservations - len(status_by_name), 0)
    unnamed_reservations = max(total_reservations - unique_named_reservations, 0)

    search = st.text_input(
        "Buscar", key="guests_list_search", label_visibility="collapsed",
        placeholder="🔍 Buscar por nombre...",
    )
    has_name_search = bool(search and search.strip())
    if has_name_search:
        text = search.strip().lower()
        names = [n for n in names if text in n.lower()]

    if has_name_search:
        reservations_for_names = sum(reservation_count_by_name.get(name, 0) for name in names)
        count_label = (
            f"Búsqueda: {reservations_for_names} reservaciones · "
            f"{len(names)} huésped(es) único(s)"
        )
    else:
        count_label = (
            f"{total_reservations} reservaciones · "
            f"{len(status_by_name)} huésped(es) con nombre único"
        )
        if repeated_name_reservations:
            count_label += f" · {repeated_name_reservations} reservaciones adicionales de nombres repetidos"
        if unnamed_reservations:
            count_label += f" · {unnamed_reservations} sin nombre"
        count_label += " · Cada huésped aparece una sola vez en la lista."
    st.markdown(
        f"<div style='color:#00e5ff;font-size:12px;font-weight:800;margin:6px 0 10px;'>{safe_text(count_label)}</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <style>
        [class*="st-key-guest_name_btn_"] button {
            background:transparent !important; border:none !important; color:#dfeff8 !important;
            font-weight:600 !important; font-size:13px !important; text-align:left !important;
            justify-content:flex-start !important; padding:7px 4px !important; width:100% !important;
            border-bottom:1px solid #141414 !important; border-radius:0 !important;
        }
        [class*="st-key-guest_name_btn_"] button:hover { color:#00e5ff !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Info (columnas INFORMATION + IRD) por nombre, tomada de las reservas
    # filtradas actuales. Un mismo nombre puede tener varias reservas; se
    # juntan las combinaciones únicas.
    info_by_name: dict[str, str] = {}
    for _, row in filtered.iterrows():
        nombre = str(row.get("name", "")).strip()
        if not nombre:
            continue
        info_txt = str(row.get("info", "") or "").strip()
        ird_txt = str(row.get("ird", "") or "").strip()
        combo = " | ".join(part for part in [info_txt, ird_txt] if part)
        if not combo:
            continue
        existentes = info_by_name.setdefault(nombre, "")
        if combo not in existentes:
            info_by_name[nombre] = (existentes + " || " + combo).strip(" |") if existentes else combo

    info_abiertos: set[str] = st.session_state.setdefault("guests_info_open", set())

    st.markdown(
        """
        <style>
        [class*="st-key-guest_info_btn_"] button {
            background:#1a2733 !important; border:1px solid #00e5ff55 !important; color:#00e5ff !important;
            padding:2px 0 !important; font-size:13px !important; min-height:34px !important;
        }
        [class*="st-key-guest_info_btn_"] button:hover { background:#00e5ff !important; color:#04070d !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if not names:
        st.info("No hay huéspedes para mostrar con el filtro actual.")
    else:
        with st.container(height=430, key="guests_list_container"):
            for idx, name in enumerate(names):
                label = name
                if reservation_count_by_name.get(name, 0) > 1:
                    label += f"  ({reservation_count_by_name[name]} reservas)"
                if status_by_name.get(name):
                    label += "  🏃"
                col_name, col_info = st.columns([8, 1])
                with col_name:
                    if st.button(label, key=f"guest_name_btn_{idx}", use_container_width=True):
                        st.session_state["guests_selected_name"] = name
                        st.session_state["guest_detail_edit_mode"] = False
                        st.session_state["open_guests_detail"] = True
                        st.rerun()
                with col_info:
                    if st.button(
                        "ℹ️",
                        key=f"guest_info_btn_{idx}",
                        use_container_width=True,
                        help="Ver información de las reservas de este huésped",
                    ):
                        if name in info_abiertos:
                            info_abiertos.discard(name)
                        else:
                            info_abiertos.add(name)
                        st.session_state["guests_info_open"] = info_abiertos

                if name in info_abiertos:
                    info_text = info_by_name.get(name)
                    if info_text:
                        st.markdown(
                            f"<div style='background:#0a0a0a;border:1px solid #00e5ff55;border-radius:6px;"
                            f"padding:10px 12px;margin:2px 0 8px;color:#dfeff8;font-size:12.5px;font-weight:700;"
                            f"white-space:pre-wrap;'>{safe_text(info_text)}</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        st.caption("Este huésped no tiene información adicional en las reservas.")

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if st.button("Cerrar", use_container_width=True, key="close_guests_dialog"):
        st.session_state["guests_info_open"] = set()
        st.rerun()


@st.dialog("📇 Ficha de Huésped", width="large")
def guests_detail_dialog() -> None:
    """Popup con los datos extra (teléfono + detalles) de un huésped puntual,
    guardados en la tabla `guests` de Supabase, ligados por nombre a la fila
    correspondiente de la tabla principal."""
    name = st.session_state.get("guests_selected_name", "")
    guests_df = cargar_guests()
    existing = buscar_guest_por_nombre(name, guests_df)

    st.markdown(
        f"<div style='color:#00e5ff;font-size:16px;font-weight:800;margin-bottom:14px;'>{safe_text(name)}</div>",
        unsafe_allow_html=True,
    )

    telefono = st.text_input(
        "Teléfono",
        value=str(existing.get("telefono", "") or "") if existing else "",
        placeholder="Ej: 506 8888-8888",
        key="guest_detail_telefono",
    )
    detalles = st.text_area(
        "Detalles",
        value=str(existing.get("detalles", "") or "") if existing else "",
        placeholder="Preferencias, notas, alergias, ocasiones especiales, etc.",
        height=180,
        key="guest_detail_detalles",
    )

    c1, c2, c3 = st.columns(3)
    if c1.button("🗑 ELIMINAR", use_container_width=True, disabled=existing is None, key="guest_detail_delete"):
        eliminar_guest(existing["id"])
        st.success("Registro eliminado.")
        st.session_state["open_guests"] = True
        st.rerun()

    if c2.button("💾 GUARDAR", use_container_width=True, type="primary", key="guest_detail_save"):
        data = {"nombre": name.strip(), "telefono": telefono.strip(), "detalles": detalles.strip()}
        if existing is not None:
            actualizar_guest(existing["id"], data)
        else:
            insertar_guest(data)
        st.success("Guardado correctamente.")
        st.session_state["open_guests_detail"] = True
        st.rerun()

    if c3.button("CERRAR", use_container_width=True, key="guest_detail_close"):
        st.rerun()

    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if st.button("« Volver a la lista de huéspedes", use_container_width=True, key="guest_detail_back_to_list"):
        st.session_state["open_guests"] = True
        st.rerun()


PENDING_ACCENTS = ["#00e5ff", "#ff2d7a", "#d4af37", "#7c5cff", "#1affc8", "#ff8a3d"]


@st.dialog("📌 Pending", width="large")
def pending_dialog() -> None:
    """Popup Pending: cada nota se guarda en `block_notas` (Supabase) al
    agregarla y aparece como tarjeta. Máximo 15 (PENDING_LINES)."""
    data = cargar_pending()
    usados = sorted(
        n for n, v in data.items()
        if 1 <= n <= PENDING_LINES and (v.get("contenido") or "").strip()
    )
    total = len(usados)
    lleno = total >= PENDING_LINES

    segs = "".join(
        "<div style='flex:1;height:8px;border-radius:4px;background:"
        + ("#d4af37;box-shadow:0 0 8px rgba(212,175,55,.8)" if i < total else "#1d2140")
        + ";'></div>"
        for i in range(PENDING_LINES)
    )
    st.markdown(
        """
        <style>
        .pend-card {
            display:flex; align-items:center; gap:14px; margin:0 0 10px 0; padding:12px 18px;
            background:linear-gradient(90deg, rgba(255,255,255,.05), rgba(255,255,255,.01)), #0d1024;
            border:1px solid #232a55; border-radius:10px; box-shadow:0 4px 14px rgba(0,0,0,.45);
        }
        .pend-num { font-family:'Cinzel',Georgia,serif; font-weight:800; font-size:15px; min-width:34px; }
        .pend-txt { color:#e8f0ff; font-size:16px; line-height:1.35; word-break:break-word; }
        [class*="st-key-pending_del_"] button {
            background:#3a1a1a !important; border:1px solid #E11D48 !important; color:#ff6b81 !important;
            min-height:44px !important; padding:0 !important;
        }
        [class*="st-key-pending_del_"] button:hover { background:#E11D48 !important; color:#fff !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
        <div style="display:flex;justify-content:space-between;align-items:flex-end;margin:0 0 8px 0;">
          <span style="font-family:'Cinzel',Georgia,serif;color:#ece3c8;font-size:20px;letter-spacing:2px;">NOTAS PENDIENTES</span>
          <span style="color:{'#ff1744' if total else '#00e5ff'};font-weight:800;font-size:15px;">{total} / {PENDING_LINES}</span>
        </div>
        <div style="display:flex;gap:4px;margin:0 0 18px 0;">{segs}</div>
        """,
        unsafe_allow_html=True,
    )

    if lleno:
        st.info("Pending lleno: 15 de 15 guardados. Borra una nota para agregar otra.")
    else:
        with st.form("pending_add_form", clear_on_submit=True):
            nueva = st.text_input(
                "Nueva nota", key="pending_new_text", max_chars=300,
                label_visibility="collapsed", placeholder="Escribe una nota y presiona AGREGAR o Enter",
            )
            agregar = st.form_submit_button("➕ AGREGAR", type="primary", use_container_width=True)
        if agregar:
            texto = (nueva or "").strip()
            if not texto:
                st.warning("Escribe algo antes de agregar.")
            else:
                libres = [n for n in range(1, PENDING_LINES + 1) if n not in usados]
                try:
                    guardar_pending_linea(libres[0], texto)
                except Exception as exc:
                    st.error(f"No se pudo guardar: {exc}")
                st.session_state["open_pending"] = True
                st.rerun()

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)

    if not usados:
        st.markdown(
            "<div style='color:#8a8fb0;text-align:center;padding:24px 0;font-size:14px;'>Aún no hay notas guardadas.</div>",
            unsafe_allow_html=True,
        )
    for n in usados:
        acento = PENDING_ACCENTS[(n - 1) % len(PENDING_ACCENTS)]
        texto = html.escape(data[n]["contenido"])
        col_card, col_del = st.columns([12, 1], vertical_alignment="center")
        with col_card:
            st.markdown(
                f"<div class='pend-card' style='border-left:4px solid {acento};'>"
                f"<span class='pend-num' style='color:{acento};'>{n:02d}</span>"
                f"<span class='pend-txt'>{texto}</span></div>",
                unsafe_allow_html=True,
            )
        with col_del:
            if st.button("🗑", key=f"pending_del_{n}", use_container_width=True):
                try:
                    eliminar_pending_linea(n)
                except Exception as exc:
                    st.error(f"No se pudo borrar la nota {n}: {exc}")
                st.session_state["open_pending"] = True
                st.rerun()

    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)

    if st.session_state.get("pending_confirm_delete_all"):
        st.warning(f"Se borrarán permanentemente las {total} notas del Pending. Ingresa la clave de autorización para confirmar.")
        with st.form("pending_delete_all_form"):
            pending_password = st.text_input("Clave de autorización", type="password", key="pending_delete_all_password")
            fc1, fc2 = st.columns(2)
            confirmar = fc1.form_submit_button("CONFIRMAR Y BORRAR", type="primary", use_container_width=True)
            cancelar = fc2.form_submit_button("Cancelar", use_container_width=True)
        if confirmar:
            expected_password = st.secrets.get("DELETE_PASSWORD", "")
            if not expected_password:
                st.error("Configura `DELETE_PASSWORD` en los Secrets antes de habilitar el borrado.")
            elif pending_password != expected_password:
                st.error("Clave incorrecta.")
            else:
                try:
                    eliminar_pending_todo()
                    st.session_state.pop("pending_confirm_delete_all", None)
                except Exception as exc:
                    st.error(f"No se pudo vaciar: {exc}")
                st.session_state["open_pending"] = True
                st.rerun()
        if cancelar:
            st.session_state.pop("pending_confirm_delete_all", None)
            st.session_state["open_pending"] = True
            st.rerun()
    else:
        c1, c2 = st.columns(2)
        if c1.button("🗑 BORRAR TODO", use_container_width=True, key="pending_delete_all", disabled=total == 0):
            st.session_state["pending_confirm_delete_all"] = True
            st.session_state["open_pending"] = True
            st.rerun()
        if c2.button("CERRAR", use_container_width=True, key="pending_close"):
            st.rerun()


def render_calculator() -> None:
    """Vista legacy de calculadora (redirige al dialog)."""
    st.subheader("Calculadora")
    render_back_link()
    calculator_dialog()


def _letter_body(reservation: dict) -> None:
    """Genera la carta de despedida; reutilizable en pagina o en popup."""
    guest_name = str(reservation.get("name", "")).strip()
    if not guest_name:
        st.error("La reserva seleccionada no tiene un nombre de huesped.")
        return

    # Buscar la plantilla en varios nombres posibles
    base_dir = os.path.dirname(os.path.abspath(__file__))
    possible_names = ["plantilla_despedida.docx", "plantilla_despedida(1).docx"]
    template_path = None
    for name in possible_names:
        path = os.path.join(base_dir, name)
        if os.path.exists(path):
            template_path = path
            break

    if not template_path:
        st.error("No se encontro la plantilla Word.")
        st.info(
            "Asegurate de subir `plantilla_despedida.docx` a tu repositorio de GitHub "
            "en la misma carpeta que `concierge_master_app.py`."
        )
        return

    try:
        from docx import Document
    except ImportError:
        st.error("Falta `python-docx`. Instalalo con el archivo requirements_streamlit.txt actualizado.")
        return

    try:
        document = Document(template_path)
        replacements = 0

        def replace_paragraph(paragraph) -> None:
            nonlocal replacements
            if "{{NAME}}" not in paragraph.text:
                return
            text = paragraph.text.replace("{{NAME}}", guest_name)
            for run in paragraph.runs:
                run.text = ""
            if paragraph.runs:
                paragraph.runs[0].text = text
            else:
                paragraph.add_run(text)
            replacements += 1

        for paragraph in document.paragraphs:
            replace_paragraph(paragraph)
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        replace_paragraph(paragraph)

        # Tamaño A5 (148 x 210 mm) para que Word imprima en A5 por defecto
        from docx.enum.section import WD_ORIENT
        from docx.shared import Mm
        for seccion_a5 in document.sections:
            seccion_a5.orientation = WD_ORIENT.PORTRAIT
            seccion_a5.page_width = Mm(148)
            seccion_a5.page_height = Mm(210)

        output = BytesIO()
        document.save(output)
        output.seek(0)
        safe_name = "".join(char if char.isalnum() or char in "_-" else "_" for char in guest_name)
        st.success(f"Carta preparada para {guest_name}. Placeholders sustituidos: {replacements}.")
        st.download_button(
            "DESCARGAR CARTA DE DESPEDIDA",
            data=output,
            file_name=f"Carta_Despedida_{safe_name}_{ahora_cr():%Y%m%d_%H%M}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )
    except Exception as exc:
        st.error(f"No se pudo generar la carta: {exc}")


@st.dialog("💌 Carta de Despedida", width="small")
def letter_dialog() -> None:
    """Popup flotante con la carta de despedida lista para descargar."""
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva de la tabla antes de crear la carta.")
    else:
        st.markdown(
            '<div style="color:#D4AF37;font:800 12px/1.2 \'Segoe UI\',sans-serif;letter-spacing:1.4px;'
            'text-transform:uppercase;margin-bottom:10px;">'
            f'{safe_text(reservation.get("name", ""))} &nbsp;·&nbsp; Room {safe_text(reservation.get("room", "—"))}</div>',
            unsafe_allow_html=True,
        )
        _letter_body(reservation)

    if st.button("Cerrar", use_container_width=True, key="close_letter_dialog"):
        st.rerun()


def render_letter() -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Carta de despedida")
    render_back_link()
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva de la tabla antes de crear la carta.")
        return
    _letter_body(reservation)


# -----------------------------------------------------------------------------
# Bonus / Aguinaldo
# -----------------------------------------------------------------------------

def render_bonus() -> None:
    st.subheader("Registro Mensual de Valores")
    render_back_link()

    # -------------------------------------------------------------------------
    # Autenticación de acceso a la sección BONUS
    # -------------------------------------------------------------------------
    if not st.session_state.get("bonus_authenticated", False):
        st.markdown(
            """
            <style>
            .bonus-login-box {
                background: #0a0a0a;
                border: 1px solid #1a1a1a;
                border-radius: 12px;
                padding: 28px 24px;
                max-width: 420px;
                margin: 40px auto;
                text-align: center;
            }
            .bonus-login-box h3 {
                color: #D4AF37;
                font-size: 16px;
                letter-spacing: 1.5px;
                margin-bottom: 18px;
            }
            .bonus-login-box p {
                color: #8ca4ba;
                font-size: 12px;
                margin-bottom: 20px;
            }
            </style>
            <div class="bonus-login-box">
                <h3>🔒 ACCESO RESTRINGIDO</h3>
                <p>Esta sección requiere autorización.<br>Ingresa la clave de administrador para continuar.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.form("bonus_login_form", clear_on_submit=True):
            login_pwd = st.text_input(
                "Clave de acceso",
                type="password",
                placeholder="Ingresa la clave de admin",
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button("INGRESAR", type="primary", use_container_width=True)
            if submitted:
                expected = st.secrets.get("DELETE_PASSWORD", "")
                if not expected:
                    st.error("Configura DELETE_PASSWORD en los Secrets de Streamlit.")
                elif login_pwd != expected:
                    st.error("Clave incorrecta. Acceso denegado.")
                else:
                    st.session_state["bonus_authenticated"] = True
                    st.rerun()
        return

    # Si llegó aquí, está autenticado
    logout_col, _ = st.columns([1, 4])
    with logout_col:
        if st.button("🔒 CERRAR SESIÓN", use_container_width=True):
            st.session_state["bonus_authenticated"] = False
            st.rerun()

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    year = st.selectbox("Año", options=list(range(2024, 2030)), index=list(range(2024, 2030)).index(ahora_cr().year), key="bonus_year_select")

    # Cargar desde Supabase (o session_state como cache local)
    cache_key = f"bonus_loaded_{year}"
    if cache_key not in st.session_state:
        st.session_state[f"bonus_{year}"] = cargar_bonus(year)
        st.session_state[cache_key] = True

    data = st.session_state[f"bonus_{year}"]
    months = [
        "DECEMBER", "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY",
        "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER"
    ]

    st.markdown(
        """
        <style>
        .bonus-month { background:#0a0a0a; border:1px solid #1a1a1a; border-radius:10px; padding:12px; }
        .bonus-month h4 { color:#D4AF37; font-size:11px; text-align:center; margin:0 0 8px; letter-spacing:1px; }
        .bonus-input { width:100%; background:#0d0d0d; border:1px solid #222222; color:#effaff;
                       border-radius:6px; padding:6px 8px; font-size:13px; margin-bottom:6px; }
        .bonus-input:focus { border-color:#00e5ff; outline:none; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    total_sum = 0.0
    cols = st.columns(6)
    for idx, month_name in enumerate(months):
        c = cols[idx % 6]
        with c:
            st.markdown(f'<div class="bonus-month"><h4>{month_name} {year}</h4>', unsafe_allow_html=True)
            v1 = st.text_input(f"M{idx}_1", value=str(data[idx][0]), label_visibility="collapsed", key=f"b_{year}_{idx}_1")
            v2 = st.text_input(f"M{idx}_2", value=str(data[idx][1]), label_visibility="collapsed", key=f"b_{year}_{idx}_2")
            st.markdown('</div>', unsafe_allow_html=True)
            for v in (v1, v2):
                try:
                    total_sum += float(v.replace(",", "").replace("$", "").strip()) if v.strip() else 0
                except ValueError:
                    pass
            data[idx] = [v1, v2]

    aguinaldo = total_sum / 12.0 if total_sum > 0 else 0.0

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    c1, c2, c3, c4, c5 = st.columns([2, 1.2, 1.2, 1.5, 1.5])
    with c1:
        user_name = st.secrets.get("USER_NAME", "CONCIERGE")
        st.markdown(f'<div style="color:#8ca4ba;font-size:11px">USERNAME: <span style="color:#fff;font-weight:700">{user_name}</span></div>', unsafe_allow_html=True)
    with c2:
        if st.button("GUARDAR", type="primary", use_container_width=True):
            guardar_bonus(year, data)
            st.session_state[f"bonus_{year}"] = data
            st.success("✅ Datos guardados en Supabase correctamente.")
    with c3:
        if st.button("BORRAR", use_container_width=True):
            borrar_bonus(year)
            st.session_state[f"bonus_{year}"] = {m: ["", ""] for m in range(12)}
            st.success("🗑️ Todos los datos del año fueron eliminados de Supabase.")
            st.rerun()
    with c4:
        st.markdown(f'<div style="background:#D4AF37;color:#1C1300;padding:8px 12px;border-radius:8px;text-align:center;font-weight:800;font-size:12px">TOTAL SUM<br><span style="font-size:16px">{total_sum:,.2f}</span></div>', unsafe_allow_html=True)
    with c5:
        st.markdown(f'<div style="background:#4ADE80;color:#0a0a0a;padding:8px 12px;border-radius:8px;text-align:center;font-weight:800;font-size:12px">AGUINALDO<br><span style="font-size:16px">{aguinaldo:,.2f}</span></div>', unsafe_allow_html=True)


def _delete_form(reservation: dict, context: str = "page") -> None:
    """Confirmacion de borrado, reutilizable en pagina o en popup."""
    st.warning(f"Se eliminará permanentemente la reserva de {reservation.get('name', 'este huésped')}.")
    with st.form(f"delete_reservation_{context}"):
        password = st.text_input("Clave de autorización", type="password")
        confirmed = st.form_submit_button("CONFIRMAR Y BORRAR", type="primary", use_container_width=True)
    if confirmed:
        expected_password = st.secrets.get("DELETE_PASSWORD", "")
        if not expected_password:
            st.error("Configura `DELETE_PASSWORD` en los Secrets antes de habilitar el borrado.")
        elif password != expected_password:
            st.error("Clave incorrecta.")
        else:
            eliminar_reserva(reservation["id"])
            st.success("Reserva eliminada correctamente.")
            clear_page()


@st.dialog("🗑️ Eliminar Reservación", width="small")
def delete_reservation_dialog() -> None:
    """Popup flotante de borrado sobre el dashboard."""
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva antes de solicitar el borrado.")
    else:
        st.markdown(
            '<div style="color:#ff6b6b;font:800 12px/1.2 \'Segoe UI\',sans-serif;letter-spacing:1.4px;'
            'text-transform:uppercase;margin-bottom:10px;">'
            f'{safe_text(reservation.get("name", ""))} &nbsp;·&nbsp; Room {safe_text(reservation.get("room", "—"))}</div>',
            unsafe_allow_html=True,
        )
        _delete_form(reservation, "dialog")

    if st.button("Cancelar", use_container_width=True, key="close_delete_dialog"):
        st.rerun()


def render_delete() -> None:
    """Vista legacy en pagina completa (se conserva por compatibilidad)."""
    st.subheader("Eliminar reservación")
    render_back_link()
    reservation = get_selected_reservation(cargar_reservaciones())
    if not reservation:
        st.error("Selecciona una reserva antes de solicitar el borrado.")
        return
    _delete_form(reservation, "page")


# -----------------------------------------------------------------------------
# Tabla AG Grid
# -----------------------------------------------------------------------------

CATEGORY_CELL_MATCHERS = [
    ("BLUE", "BLUE"),
    ("GOLD", "GOLD"),
    ("SILVER", "SILVER"),
    ("DIAMOND", "DIAMOND"),
    ("VIP", "VIP"),
    ("BIRTHDAY", "BIRTHDAY"),
    ("CUMPLEANOS", "BIRTHDAY"),
    ("CUMPLE", "BIRTHDAY"),
    ("HONEYMOON", "HONEYMOON"),
    ("LUNA DE MIEL", "HONEYMOON"),
    ("BABYMOON", "BABYMOON"),
    ("ANNIVERSARY", "ANNIVERSARY"),
    ("ANIVERSARIO", "ANNIVERSARY"),
    ("TEAM MEMBER", "TEAM MEMBER"),
    ("STAFF", "TEAM MEMBER"),
    ("EMPLOYEE", "TEAM MEMBER"),
    ("EXPEDIA", "EXPEDIA"),
    ("RELAXURY", "RELAXURY"),
    ("LEISURE", "LEISURE"),
]
CATEGORY_CELL_MATCHES = [
    (keyword, CATEGORY_COLORS[category])
    for keyword, category in CATEGORY_CELL_MATCHERS
]

CATEGORY_CELL_STYLE = JsCode(
    """
function(params) {
  const rawValue = params && params.value != null ? String(params.value).trim() : '';
  if (!rawValue || /^(nan|none|null|undefined)$/i.test(rawValue)) return null;

  // Clasifica solamente el contenido de esta celda: INFORMATION e IRD
  // pueden contener categorías distintas para una misma reservación.
  const normalized = rawValue.toUpperCase()
    .normalize('NFD')
    .replace(/[\\u0300-\\u036f]/g, '')
    .replace(/[^A-Z0-9]+/g, ' ')
    .trim();
  const padded = ' ' + normalized + ' ';
  const categories = __CATEGORY_CELL_MATCHES__;
  let bestMatch = null;

  for (const [keyword, color] of categories) {
    const position = padded.indexOf(' ' + keyword + ' ');
    if (position >= 0 && (
      bestMatch === null ||
      position < bestMatch.position ||
      (position === bestMatch.position && keyword.length > bestMatch.keyword.length)
    )) {
      bestMatch = { keyword, color, position };
    }
  }

  if (bestMatch === null) return null;
  return {
    color: bestMatch.color,
    fontWeight: '800'
  };
}
""".replace("__CATEGORY_CELL_MATCHES__", json.dumps(CATEGORY_CELL_MATCHES))
)

TRANS_CELL_STYLE = JsCode(
    """
function(params) {
  const val = String(params.value || '');
  if (!val || val === 'nan' || val === 'None' || val === 'null') return null;
  if (val.toUpperCase().includes('RELAXURY')) {
    return { color: '#F472B6', fontWeight: '700' };
  }
  return null;
}
"""
)

ROW_STYLE = JsCode(
    """
function(params) {
  if (params.node && params.node.selected) {
    var bg = (params.rowIndex % 2 === 0) ? '#050505' : '#0e1723';
    return {
      backgroundColor: bg,
      borderTop: '1px solid #00E5FF',
      borderBottom: '1px solid #00E5FF'
    };
  }
  if (String((params.data && params.data.info) || '').toUpperCase().includes('VIP')) {
    return { backgroundColor: '#0a1a1a', borderLeft: '3px solid #00E5FF' };
  }
  return null;
}
"""
)

ROW_CLASS_RULES = JsCode(
    """
function(params) {
  return {
    'selected-transparent': params.node && params.node.selected,
    'vip-row': String((params.data && params.data.info) || '').toUpperCase().includes('VIP')
  };
}
"""
)

QTY_RENDERER = JsCode(
    """
function(params) {
  var val = String(params.value || '');
  if (!val || val === '0') {
    if (params.eGridCell) params.eGridCell.innerHTML = '';
    return null;
  }
  var parts = val.split('+');
  if (parts.length === 1) {
    if (params.eGridCell) params.eGridCell.innerHTML = '<span style="color:#e6f3fb;font-weight:700;font-size:12px;">' + val + '</span>';
  } else {
    if (params.eGridCell) params.eGridCell.innerHTML = '<span style="color:#e6f3fb;font-weight:700;font-size:12px;">' + parts[0] + '</span><span style="color:#00e5ff;font-weight:800;font-size:12px;">+' + parts[1] + '</span>';
  }
  return null;
}
"""
)

NAVIGATE_JS = JsCode(
    """
function(params) {
  var nextCell = params.nextCellPosition;
  if (nextCell) {
    var rowNode = params.api.getDisplayedRowAtIndex(nextCell.rowIndex);
    if (rowNode) {
      rowNode.setSelected(true, true);
    }
  }
  return nextCell;
}
"""
)

GRID_CSS = {
    "html, body": {"background-color": "#050505 !important"},
    ".ag-root-wrapper": {
        "--ag-selected-row-background-color": "transparent !important",
        "--ag-range-selection-background-color": "transparent !important",
        "--ag-row-hover-color": "#111111 !important",
        "border": "1px solid #1a1a1a !important",
        "border-radius": "10px !important",
        "overflow": "hidden !important",
        "background-color": "#050505 !important",
    },
    ".ag-header": {
        "background-color": "#000000 !important",
        "border-bottom": "1px solid #1a1a1a !important",
    },
    ".ag-header-cell": {"border-right": "none !important"},
    ".ag-header-cell-label": {"color": "#00E5FF !important", "font-weight": "900 !important", "letter-spacing": ".25px"},
    ".ag-header-cell-text": {"color": "#00E5FF !important"},
    ".ag-row": {"background-color": "#050505 !important", "border-bottom": "none !important"},
    ".ag-row-odd": {"background-color": "#0e1723 !important"},
    ".ag-cell": {"border-right": "none !important", "border-bottom": "none !important", "color": "#e6f3fb", "font-size": "12px"},
    ".ag-cell-focus": {"border": "none !important", "outline": "none !important", "box-shadow": "none !important"},
    ".ag-row-hover": {"background": "#111111 !important"},
    ".vip-row": {"background-color": "#0a1a1a !important", "border-left": "3px solid #00E5FF !important"},
    ".ag-row-selected": {"background-color": "#050505 !important", "border-top": "1px solid #00E5FF !important", "border-bottom": "1px solid #00E5FF !important"},
    ".ag-row-selected.ag-row-odd": {"background-color": "#0e1723 !important", "border-top": "1px solid #00E5FF !important", "border-bottom": "1px solid #00E5FF !important"},
    ".ag-row-selected .ag-cell": {"color": "#e6f3fb !important", "font-weight": "800 !important"},
    ".selected-transparent": {"background-color": "transparent !important", "background": "transparent !important", "border-top": "1px solid #00E5FF !important", "border-bottom": "1px solid #00E5FF !important"},
    ".selected-transparent .ag-cell": {"color": "#e6f3fb !important", "font-weight": "800 !important"},

    ".ag-paging-panel": {"border-top": "none !important", "background-color": "#050505 !important", "color": "#cceaf6 !important"},
    ".ag-header-icon": {"display": "none !important"},
}


def format_qty(value) -> str:
    """Convierte 2.1 → '2+1', 3.0 → '3', 4.2 → '4+2' para mostrar en tabla."""
    if value is None or pd.isna(value):
        return ""
    try:
        x = float(value)
        if x == 0:
            return ""
        adultos = int(x)
        ninos = round((x - adultos) * 10)
        if ninos <= 0:
            return str(adultos)
        return f"{adultos}+{ninos}"
    except (ValueError, TypeError):
        return str(value)


def format_integerish(value) -> str:
    """Quita .0 de valores numéricos sin fallar con datos vacíos o inválidos."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    text = str(value).strip()
    if text.lower() in ("", "nan", "none", "null", "nat"):
        return ""

    try:
        number = float(text)
    except (ValueError, TypeError, OverflowError):
        return text

    if not math.isfinite(number):
        return text
    return str(int(number)) if number.is_integer() else text


@st.cache_data(show_spinner=False)
def _grid_logo_uri() -> str | None:
    """Logo Waldorf reducido (PNG base64) para el espacio vacío del grid."""
    b64 = _waldorf_logo_b64()
    if not b64:
        return None
    from PIL import Image
    img = Image.open(BytesIO(base64.b64decode(b64))).convert("RGBA")
    ancho = 360
    alto = max(1, round(img.height * ancho / img.width))
    img = img.resize((ancho, alto), Image.LANCZOS)
    out = BytesIO()
    img.save(out, format="PNG", optimize=True)
    return base64.b64encode(out.getvalue()).decode("utf-8")


def _grid_fit_js(logo_b64: str | None) -> str:
    """Función JS del grid: pinta el espacio vacío bajo las filas en oscuro y
    ubica el logo ahí, escalado al alto que queda libre."""
    img_tag = (
        "var img=document.createElement('img');"
        "img.src='data:image/png;base64," + logo_b64.replace('/', '\\/') + "';"
        "img.style.cssText='max-height:100%;max-width:70%;object-fit:contain;opacity:.9;';"
        "box.appendChild(img);"
    ) if logo_b64 else ""
    return (
        "function(p){"
        "var root=document.querySelector('.ag-root-wrapper');"
        "var vp=document.querySelector('.ag-body-viewport');"
        "if(!root||!vp||!p.api){return;}"
        "root.style.position='relative';"
        "var box=document.getElementById('wa-empty');"
        "if(!box){box=document.createElement('div');box.id='wa-empty';"
        "box.style.cssText='position:absolute;left:0;right:0;display:none;align-items:center;"
        "justify-content:center;pointer-events:none;background:#050505;z-index:2;overflow:hidden;';"
        + img_tag +
        "root.appendChild(box);}"
        "var rr=root.getBoundingClientRect();var vr=vp.getBoundingClientRect();"
        "var rowsEnd=(vr.top-rr.top)+p.api.getDisplayedRowCount()*34;"
        "var vpBottom=vr.bottom-rr.top;"
        "if(vpBottom-rowsEnd<30){box.style.display='none';return;}"
        "box.style.display='flex';box.style.top=rowsEnd+'px';"
        "box.style.bottom=(rr.bottom-vr.bottom)+'px';"
        "}"
    )


def render_reservations_grid(df: pd.DataFrame) -> None:
    visible = df[[column for column in DISPLAY_COLUMNS if column in df.columns]].copy()

    # Reemplazar NaN/None por cadena vacia en columnas de texto
    for col in visible.columns:
        if col not in ("qty",):
            visible[col] = visible[col].apply(lambda x: "" if pd.isna(x) or str(x).lower() in ("nan", "none", "null") else str(x))

    # Mostrar CHECK IN / CHECK OUT en formato corto ("Sep 14, 2026") solo en
    # esta tabla. Lo guardado en Supabase y lo usado por los filtros sigue
    # en formato largo ("September 14, 2026") — ver `formatear_fecha_corta`.
    if "check_in" in visible.columns:
        visible["check_in"] = visible["check_in"].apply(formatear_fecha_corta)

    # Agregar icono de checkout (🏃) solo para reservas que YA hicieron checkout
    if "check_out" in visible.columns:
        def _checkout_with_icon(val):
            if not val or pd.isna(val):
                return val
            val_str = str(val).strip()
            # Quitar todo despues del año (4 digitos) — elimina emojis/iconos guardados
            cleaned = re.sub(r"(\d{4})\s*[^\d]*$", r"\1", val_str).strip()
            corta = formatear_fecha_corta(cleaned)
            if es_checkout_pasado(cleaned):
                return corta + " 🏃"
            return corta
        visible["check_out"] = visible["check_out"].apply(_checkout_with_icon)

    # Formatear QTY como "2+1" en vez de "2.1"
    if "qty" in visible.columns:
        visible["qty"] = visible["qty"].apply(format_qty)

    # Quitar .0 en ROOM y NOCHES. ROOM usa `normalizar_room` (en vez de
    # `format_integerish`) para no perder habitaciones con cero a la
    # izquierda: 0821 se mostraba como 821 al convertirlo a número.
    if "nights" in visible.columns:
        visible["nights"] = visible["nights"].apply(format_integerish)
    if "room" in visible.columns:
        visible["room"] = visible["room"].apply(normalizar_room)

    # RATE: mostrar siempre el símbolo $ en la tabla principal, aunque el
    # valor guardado no lo traiga (reservas viejas o cargadas a mano).
    if "rate" in visible.columns:
        visible["rate"] = visible["rate"].apply(normalizar_rate)

    builder = GridOptionsBuilder.from_dataframe(visible)
    # Solo CHECK IN tiene filtro; el resto no
    builder.configure_default_column(resizable=True, sortable=True, filter=False, minWidth=80)
    builder.configure_selection(selection_mode="single", use_checkbox=False)
    builder.configure_grid_options(
        getRowStyle=ROW_STYLE,
        rowClassRules=ROW_CLASS_RULES,
        rowHeight=34,
        headerHeight=37,
        suppressCellFocus=False,
        suppressRowHoverHighlight=True,
        animateRows=True,
        navigateToNextCell=NAVIGATE_JS,
        onFirstDataRendered=JsCode(_grid_fit_js(_grid_logo_uri())),
        onModelUpdated=JsCode(_grid_fit_js(_grid_logo_uri())),
        onGridSizeChanged=JsCode(_grid_fit_js(_grid_logo_uri())),
    )

    fields = {
        # CHECK IN / CHECK OUT ahora se muestran cortos ("Sep 14, 2026"), así
        # que se les reduce el ancho y ese espacio se reparte entre ETA,
        # NAME, RESERVATION, PHONE, RATE y TRANS para que se lean mejor.
        "eta":      ("ETA",          175),
        "name":     ("NAME",         190),
        "qty":      ("QTY",          60),
        "room":     ("ROOM",         70),
        "check_in": ("CHECK IN",     130),
        "check_out":("CHECK OUT",    175),
        "nights":   ("🌙",            60),
        "res_number":("RESERVATION", 220),
        "phone":    ("PHONE",        220),
        "email":    ("EMAIL",        130),
        "info":     ("INFORMATION",  220),
        "ird":      ("IRD",          160),
        "hsk":      ("HSK",          110),
        "rate":     ("RATE",         100),
        "trans":    ("TRANS",        210),
    }
    for field, (header, width) in fields.items():
        if field not in visible.columns:
            continue
        config: dict = {"header_name": header, "width": width}
        if field in {"info", "ird"}:
            config["cellStyle"] = CATEGORY_CELL_STYLE
        if field == "trans":
            config["cellStyle"] = TRANS_CELL_STYLE
        if field == "nights":
            config["type"] = ["numericColumn"]
        if field == "qty":
            config["cellRenderer"] = QTY_RENDERER
        if field == "eta":
            # Ancho ampliado (140 -> 175) porque valores como "11:00 AM" se
            # veían cortados ("11:00 ..."); además se fuerza overflow visible
            # y sin recorte por si el ancho de columna se reduce en pantallas
            # chicas.
            config["cellStyle"] = JsCode(
                "function(params){ return { color: '#D4AF37', fontWeight: '700', "
                "overflow: 'visible', textOverflow: 'unset', whiteSpace: 'nowrap' }; }"
            )
        if field == "check_out":
            # Mismo problema que ETA: el icono de checkout "🏃" quedaba
            # recortado por el ancho fijo de la columna en algunas filas (el
            # texto + icono no calzaba en 150px) y por eso parecía aparecer
            # "a veces sí, a veces no", cuando en realidad se agregaba siempre
            # que el checkout ya pasó — solo que el recorte lo escondía.
            # Ancho ampliado (150 -> 175) y overflow forzado a visible.
            config["cellStyle"] = JsCode(
                "function(params){ return { overflow: 'visible', textOverflow: 'unset', "
                "whiteSpace: 'nowrap' }; }"
            )
        # Solo CHECK IN tiene filtro habilitado
        if field == "check_in":
            config["filter"] = True
        builder.configure_column(field, **config)

    # CORRECCIÓN (tabla en blanco tras Guardar Cambios / Borrar): el `key` de
    # AgGrid incluye ahora `grid_version`, que se incrementa en cada escritura
    # a Supabase (ver `bump_grid_version`). Esto obliga a Streamlit a destruir
    # y volver a montar el iframe del grid en el siguiente rerun, en vez de
    # reutilizar la instancia vieja (que quedaba en blanco porque su fila
    # seleccionada ya no calzaba con los datos actualizados). Antes solo una
    # recarga real de página (el link "APLICAR FECHA") lograba este mismo
    # efecto; ahora ocurre automáticamente tras cada Guardar/Borrar.
    grid_key = f"concierge_reservations_grid_{st.session_state.get('grid_version', 0)}"
    response = AgGrid(
        visible,
        gridOptions=builder.build(),
        custom_css=GRID_CSS,
        theme="alpine",
        height=625,
        fit_columns_on_grid_load=False,
        allow_unsafe_jscode=True,
        update_mode=GridUpdateMode.SELECTION_CHANGED,
        key=grid_key,
    )

    selected = response.get("selected_rows", [])
    if isinstance(selected, pd.DataFrame):
        selected = selected.to_dict("records")
    if selected:
        selected_id = selected[0].get("id")
        # AgGrid recibe una vista sin `id`; la buscamos con una combinación estable de datos.
        # CORRECCIÓN: la columna check_in que ve AgGrid ahora está en formato
        # corto ("Sep 14, 2026"), pero `df["check_in"]` sigue en formato largo
        # ("September 14, 2026") — comparar como texto crudo ya nunca calzaba
        # y la selección se perdía (no aparecía el banner EDITAR/CARTA/BORRAR).
        # Se parsea ambos lados a fecha real antes de comparar.
        selected_checkin = parse_fecha(selected[0].get("check_in", ""))
        candidate = df[
            (df["name"].astype(str) == str(selected[0].get("name", "")))
            & (df["res_number"].astype(str) == str(selected[0].get("res_number", "")))
            & (df["check_in"].map(parse_fecha) == selected_checkin)
        ]
        if not candidate.empty:
            row = candidate.iloc[0].to_dict()
            if st.session_state.get("selected_reservation_id") != row.get("id"):
                st.session_state["selected_reservation"] = row
                st.session_state["selected_reservation_id"] = row.get("id")
                st.query_params["sel_id"] = str(row.get("id"))
                st.rerun()


# -----------------------------------------------------------------------------
# Detección de posibles VIP (criterios de tarifa + palabras clave en INFO)
# -----------------------------------------------------------------------------

def _extraer_numeros_rate(rate_value: object) -> list[float]:
    """Extrae todos los números presentes en el campo `rate` (texto libre).

    Soporta formatos como "$250", "1,800", "1000-1700", "USD 900 por noche".
    """
    text = "" if rate_value is None or pd.isna(rate_value) else str(rate_value)
    raw_numbers = re.findall(r"[\d,]+(?:\.\d+)?", text)
    numbers = []
    for raw in raw_numbers:
        cleaned = raw.replace(",", "")
        try:
            numbers.append(float(cleaned))
        except ValueError:
            continue
    return numbers


def _rate_representativo(rate_value: object) -> float | None:
    """Devuelve un único valor numérico representativo de `rate` para comparar
    contra los rangos de tarifa de cada nivel VIP.

    Si el campo trae un rango ("1000-1700"), se usa el promedio; si trae un
    solo número, se usa tal cual.
    """
    numbers = _extraer_numeros_rate(rate_value)
    if not numbers:
        return None
    if len(numbers) == 1:
        return numbers[0]
    return sum(numbers[:2]) / 2


# (nivel, etiqueta, color) — nivel 1 es el más alto/exclusivo.
VIP_LEVELS = {
    1: ("VIP 1", "#FFFFFF"),
    2: ("VIP 2", "#00E5FF"),
    3: ("VIP 3", "#4ADE80"),
    4: ("VIP 4", "#FACC15"),
    5: ("VIP 5", "#F472B6"),
}

# Palabras/frases clave por nivel. Se revisan en orden de especificidad para
# que "DIAMOND RESERVE" y "LIFETIME DIAMOND" no caigan también en el genérico
# "DIAMOND" del nivel 4.
_VIP_KEYWORDS: list[tuple[int, str, tuple[str, ...]]] = [
    (1, "Owner", ("OWNER",)),
    (1, "Inspirato", ("INSPIRATO",)),
    (1, "Centurion", ("CENTURION",)),
    (2, "Diamond Reserve", ("DIAMOND RESERVE",)),
    (3, "Lifetime Diamond", ("LIFETIME DIAMOND",)),
    (3, "Amigo de dueño", ("OWNER'S FRIEND", "OWNERS FRIEND", "FRIEND OF OWNER", "AMIGO DEL DUEÑO", "AMIGO DE DUENO")),
    (3, "Welcome back", ("WELCOME BACK",)),
    (3, "Influencer / celebridad", ("INFLUENCER", "CELEBRITY", "SOCIAL MEDIA")),
    (4, "Diamond", ("DIAMOND",)),
    (4, "Solicitud de agencia de viajes", ("TRAVEL AGENT", "AGENCIA DE VIAJES", "TRAVEL AGENCY")),
    (5, "Gold client", ("GOLD",)),
    (5, "Forbes / Auditor / Amex", ("FORBES", "AUDITOR", "AMERICAN EXPRESS", "AMEX")),
    # Marca manual genérica: si alguien escribió "VIP" a mano en INFORMATION
    # sin que calce con ninguno de los criterios formales de arriba, igual
    # se debe listar como candidato (nivel 5 = el más bajo, ya que no hay
    # forma de saber a cuál nivel formal correspondía cuando se escribió a mano).
    (5, "Mención manual \"VIP\" en Information", ("VIP",)),
]

# Rangos de tarifa (USD por noche) por nivel: (mínimo inclusive, máximo inclusive o None = sin tope).
_VIP_RATE_RANGES: list[tuple[int, float, float | None]] = [
    (1, 3000.0, None),
    (2, 1800.0, 3000.0),
    (3, 1000.0, 1700.0),
    (4, 700.0, 900.0),
]


def evaluar_vip(info_value: object, rate_value: object) -> tuple[int | None, list[str]]:
    """Determina el nivel VIP (1 = más alto) que le corresponde a una reserva
    según las palabras clave del campo INFORMATION y el valor de RATE.

    Devuelve (nivel_mas_alto_o_None, lista_de_razones_detectadas).
    """
    text = "" if info_value is None or pd.isna(info_value) else str(info_value).upper()
    reasons: list[str] = []
    best_level: int | None = None

    for level, label, keywords in _VIP_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            reasons.append(f"{label} (Nivel {level})")
            if best_level is None or level < best_level:
                best_level = level

    rate_number = _rate_representativo(rate_value)
    if rate_number is not None:
        for level, low, high in _VIP_RATE_RANGES:
            if rate_number >= low and (high is None or rate_number <= high):
                reasons.append(f"Tarifa ${rate_number:,.0f}/noche (Nivel {level})")
                if best_level is None or level < best_level:
                    best_level = level
                break

    return best_level, reasons


def calcular_posibles_vip(df: pd.DataFrame) -> pd.DataFrame:
    """Devuelve las filas de `df` que califican como posible VIP, con su
    nivel y las razones detectadas, ordenadas del nivel más alto al más bajo."""
    if df.empty:
        return df.assign(vip_nivel=pd.Series(dtype="Int64"), vip_razones=pd.Series(dtype=str))

    niveles, razones = [], []
    for _, row in df.iterrows():
        nivel, motivos = evaluar_vip(row.get("info"), row.get("rate"))
        niveles.append(nivel)
        razones.append(" · ".join(motivos))

    result = df.assign(vip_nivel=niveles, vip_razones=razones)
    result = result[result["vip_nivel"].notna()]
    return result.sort_values(by=["vip_nivel", "name"], na_position="last")


@st.dialog("🌟 Posibles VIP", width="large")
def vip_candidates_dialog() -> None:
    """Popup: analiza las reservas actualmente filtradas y sugiere cuáles
    califican como VIP según tarifa y palabras clave en INFORMATION."""
    df = cargar_reservaciones()
    filtered, filters = apply_filters(df)

    if filters:
        captions = []
        if "checkout" in filters:
            captions.append("Check-out: " + safe_text(filters["checkout"]))
        if "arrival" in filters:
            captions.append("Check-in: " + safe_text(filters["arrival"]))
        if "search" in filters:
            captions.append("Búsqueda: " + safe_text(filters["search"]))
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Analizando reservas filtradas — "
            + " | ".join(captions) + "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Analizando TODAS las reservas "
            "(no hay filtro de fecha/checkout/búsqueda activo).</div>",
            unsafe_allow_html=True,
        )

    candidatos = calcular_posibles_vip(filtered)

    st.markdown(
        "<div style='color:#8ca4ba;font-size:10px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;"
        "margin-bottom:6px;'>Criterios: Owners / Diamond Reserve / Lifetime Diamond / Amigos de dueño / "
        "Welcome back / Influencers / Gold / Forbes-Auditor-Amex, y tarifa por noche "
        "(&gt;$3000 → VIP1 · $1800–3000 → VIP2 · $1000–1700 → VIP3 · $700–900 → VIP4)</div>",
        unsafe_allow_html=True,
    )

    if candidatos.empty:
        st.info("Ninguna reserva del filtro actual cumple los criterios de VIP.")
    else:
        st.markdown(
            f"<div style='color:#00e5ff;font-size:12px;font-weight:800;margin:6px 0 10px;'>"
            f"{len(candidatos)} posible(s) VIP detectado(s)</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <style>
            .vip-cand-row {
                display:grid; grid-template-columns: .8fr 1.6fr .9fr 1fr 1fr 2.6fr;
                gap:10px; padding:8px 10px; border-bottom:1px solid #141414; align-items:center;
            }
            .vip-cand-row.head {
                color:#00e5ff; font-size:9px; font-weight:800; letter-spacing:1px;
                text-transform:uppercase; border-bottom:1px solid #1a1a1a;
            }
            .vip-cand-row .cell { color:#dfeff8; font-size:12px; overflow:hidden; text-overflow:ellipsis; }
            .vip-cand-row .reasons { color:#8ca4ba; font-size:10.5px; white-space:normal; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div class='vip-cand-row head'><div>NIVEL</div><div>NOMBRE</div><div>ROOM</div>"
            "<div>CHECK-IN</div><div>RATE</div><div>RAZONES DETECTADAS</div></div>",
            unsafe_allow_html=True,
        )
        with st.container(height=420):
            for _, row in candidatos.iterrows():
                nivel = int(row["vip_nivel"])
                label, color = VIP_LEVELS.get(nivel, (f"VIP {nivel}", "#00E5FF"))
                st.markdown(
                    "<div class='vip-cand-row'>"
                    f"<div class='cell' style='color:{color};font-weight:800;'>{label}</div>"
                    f"<div class='cell'>{safe_text(row.get('name', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('room', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('check_in', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('rate', ''))}</div>"
                    f"<div class='cell reasons'>{safe_text(row.get('vip_razones', ''))}</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if st.button("Cerrar", use_container_width=True, key="close_vip_candidates_dialog"):
        st.rerun()


@st.dialog("Categoría", width="large")
def category_detail_dialog() -> None:
    """Popup: muestra las reservas de la tabla actualmente filtrada que
    pertenecen a la categoría en la que se hizo click (VIP, BIRTHDAY,
    HONEYMOON, BABYMOON, ANNIVERSARY, TEAM MEMBER, LEISURE o RELAXURY)."""
    category = st.session_state.get("category_detail_name", "")
    color = CATEGORY_CHART_COLORS.get(category, "#00E5FF")

    df = cargar_reservaciones()
    filtered, filters = apply_filters(df)

    _cat_logo = _waldorf_mini_logo_b64()
    if _cat_logo:
        _cat_title_col, _cat_logo_col = st.columns([3, 1])
    else:
        _cat_title_col, _cat_logo_col = st.container(), None
    with _cat_title_col:
        st.markdown(
            f"<div style='color:{color};font-size:16px;font-weight:900;letter-spacing:.6px;"
            f"text-transform:uppercase;margin-bottom:2px;'>{safe_text(category)}</div>",
            unsafe_allow_html=True,
        )
    if _cat_logo_col is not None:
        with _cat_logo_col:
            st.markdown(
                "<div style='text-align:right;'>"
                f"<img src='data:image/png;base64,{_cat_logo}' alt='Waldorf' "
                "style='max-height:110px;max-width:100%;object-fit:contain;"
                "filter:drop-shadow(0 0 8px rgba(212,175,55,.35));'></div>",
                unsafe_allow_html=True,
            )

    if filters:
        captions = []
        if "checkout" in filters:
            captions.append("Check-out: " + safe_text(filters["checkout"]))
        if "arrival" in filters:
            captions.append("Check-in: " + safe_text(filters["arrival"]))
        if "search" in filters:
            captions.append("Búsqueda: " + safe_text(filters["search"]))
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Reservas filtradas — "
            + " | ".join(captions) + "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div style='color:#8ca4ba;font-size:11px;margin-bottom:8px;'>Todas las reservas "
            "(no hay filtro de fecha/checkout/búsqueda activo).</div>",
            unsafe_allow_html=True,
        )

    mask = category_match_mask(filtered, category)
    rows = filtered[mask] if len(mask) else filtered.iloc[0:0]

    if rows.empty:
        st.info(f"No hay reservas de {category} en la tabla actual.")
    else:
        st.markdown(
            f"<div style='color:{color};font-size:12px;font-weight:800;margin:6px 0 10px;'>"
            f"{len(rows)} reserva(s) de {safe_text(category)}</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <style>
            .cat-det-row {
                display:grid; grid-template-columns: .8fr 1.6fr .8fr 1fr 1fr 1.3fr 2.2fr;
                gap:10px; padding:8px 10px; border-bottom:1px solid #141414; align-items:center;
            }
            .cat-det-row.head {
                color:var(--cat-color); font-size:9px; font-weight:800; letter-spacing:1px;
                text-transform:uppercase; border-bottom:1px solid #1a1a1a;
            }
            .cat-det-row .cell { color:#dfeff8; font-size:12px; overflow:hidden; text-overflow:ellipsis; }
            .cat-det-row .info { color:#8ca4ba; font-size:10.5px; white-space:normal; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            f"<div class='cat-det-row head' style='--cat-color:{color}'><div>ETA</div><div>NOMBRE</div>"
            "<div>ROOM</div><div>CHECK-IN</div><div>CHECK-OUT</div><div>PHONE</div><div>INFORMATION</div></div>",
            unsafe_allow_html=True,
        )
        with st.container(height=420):
            for _, row in rows.iterrows():
                st.markdown(
                    "<div class='cat-det-row'>"
                    f"<div class='cell'>{safe_text(row.get('eta', ''))}</div>"
                    f"<div class='cell' style='color:{color};font-weight:700;'>{safe_text(row.get('name', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('room', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('check_in', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('check_out', ''))}</div>"
                    f"<div class='cell'>{safe_text(row.get('phone', ''))}</div>"
                    f"<div class='cell info'>{safe_text(row.get('info', ''))}</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if st.button("Cerrar", use_container_width=True, key="close_category_detail_dialog"):
        st.rerun()


def render_dashboard(df: pd.DataFrame) -> None:
    _gn_open = st.session_state.pop("glow_nav_open", None)
    if _gn_open == "tools":
        tools_dialog()
    elif _gn_open == "occ":
        occ_summary_dialog(df)
    # Borra automáticamente los reminders cuyo Due Date ya pasó (una vez por
    # día por sesión, para no golpear Supabase en cada rerun).
    _hoy_iso = ahora_cr().date().isoformat()
    if st.session_state.get("reminders_cleanup_date") != _hoy_iso:
        try:
            limpiar_reminders_vencidos()
        except Exception:
            pass
        st.session_state["reminders_cleanup_date"] = _hoy_iso

    # Calcular métricas filtradas para mostrar en el dashboard
    filtered_preview, active_filters = apply_filters(df)
    total_display = len(filtered_preview) if active_filters else len(df)
    total_label = "RESERVAS FILTRADAS" if active_filters else "TOTAL RESERVAS"

    left, right = st.columns([1.35, 5.65], gap="small")
    filtered, filters = apply_filters(df)

    with left:
        today = ahora_cr()
        checkout_links = []
        for offset in range(8):
            date = today + timedelta(days=offset)
            stored = date.strftime("%B %d, %Y")
            count = int((df["check_out"] == stored).sum())
            checkout_links.append(
                f'<a class="quick-link chip-day{"" if offset % 2 == 0 else " alt"}" href="{url_with(checkout_filtro=stored)}" target="_self">'
                f'<span class="chip-ico"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#00e5ff" stroke-width="2" stroke-linecap="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/><path d="M7 14h2M11 14h2M15 14h2M7 18h2M11 18h2" stroke-width="2.4"/></svg></span>'
                f'<span>{date:%b %d}: {count}</span>'
                f'<span class="chip-arrow"><svg width="12" height="16" viewBox="0 0 12 16" fill="none" stroke="#00e5ff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 2l6 6-6 6"/></svg></span></a>'
            )
        st.markdown('<div style="color:#e8c170;font:800 12px \'Segoe UI\',sans-serif;letter-spacing:.6px;line-height:1.5;margin:0 0 12px 2px">Checking-Out Rooms</div>', unsafe_allow_html=True)
        st.markdown('<div style="display:grid;grid-template-columns:repeat(2,1fr);gap:5px">' + "".join(checkout_links) + "</div>", unsafe_allow_html=True)

        # Panel de seleccion masiva
        st.markdown('<div class="panel" style="margin-top:9px"><div class="bulk-head"><svg width="26" height="20" viewBox="0 0 26 20"><g fill="#e8c170"><circle cx="7" cy="6" r="3.2"/><circle cx="19" cy="6" r="3.2"/><circle cx="13" cy="7" r="3.8"/><path d="M1 18c0-4 3-6 6-6s6 2 6 6z"/><path d="M13 18c0-4 3-6 6-6s6 2 6 6z"/><path d="M7 18c0-4 3-6 6-6s6 2 6 6z" opacity=".9"/></g></svg><span>SELECCION MASIVA</span></div>', unsafe_allow_html=True)
        if not filtered.empty:
            all_ids_current = filtered["id"].dropna().astype(str).tolist()
            with st.container(key="bulk_row"):
                c1, c2 = st.columns(2)
                if c1.button("SELECC. TODO", key="bulk_all"):
                    st.session_state.bulk_selected_ids = all_ids_current
                    st.session_state.pop("selected_reservation", None)
                    st.session_state.pop("selected_reservation_id", None)
                    st.rerun()
                if c2.button("UNCHECK", key="bulk_none"):
                    st.session_state.bulk_selected_ids = []
                    st.rerun()
            count_sel = len(st.session_state.get("bulk_selected_ids", []))
            st.markdown(f'<div style="text-align:center;color:#e8c170;font-size:13px;font-weight:700;margin-top:4px">{count_sel} de {len(all_ids_current)} seleccionadas</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div style="color:#8ca4ba;font-size:10px;text-align:center">No hay reservas para seleccionar</div>', unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)


    with right:
        render_category_chart(filtered)

        # Fila horizontal: filtros + menú
        st.markdown("<div style='height:0px'></div>", unsafe_allow_html=True)
        st.markdown(NEON_PILL_CSS, unsafe_allow_html=True)
        st.markdown('<style>div[data-testid="stHorizontalBlock"]:has(a.neon-pill) > div[data-testid="stColumn"]:has(a.neon-pill):not(:has(.st-key-category_chart_panel)) { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }</style>', unsafe_allow_html=True)
        st.markdown('<style>div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { justify-content:flex-start !important; gap:8px !important; } div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) > div[data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }</style>', unsafe_allow_html=True)
        f1, f2, f3, f4, nav_col, ico_host = st.columns([0.8, 0.9, 0.9, 2.2, 5, 2.2])

        with f1:
            filter_default = date_from_filter(str(st.query_params.get("fecha_date", "")))
            with st.container(key="checkin_date_wrap"):
                selected_date = st.date_input("CHECK-IN DATE", value=(filter_default or ahora_cr()).date(), label_visibility="collapsed")
            st.markdown("<style>.st-key-checkin_date_wrap { width:200px !important; max-width:100% !important; } .st-key-checkin_date_wrap [data-testid='stDateInput'] { width:100% !important; }</style>", unsafe_allow_html=True)

        with f2:
            date_link = url_with(fecha_date=selected_date.strftime("%Y-%m-%d"))
            st.markdown(f'<a class="neon-pill" href="{date_link}" target="_self" style="--c:#1e9bff;--ico:&quot;↻&quot;;height:40px;position:relative;top:25px;width:fit-content;margin-left:0;margin-right:0;padding:0 10px 0 54px">APLICAR FECHA</a>', unsafe_allow_html=True)

        with f3:
            st.markdown(f'<a class="neon-pill" href="{url_with(fecha_date="", checkout_filtro="", skip_splash="1")}" target="_self" style="--c:#1e9bff;--ico:&quot;✖&quot;;height:40px;position:relative;top:25px;width:fit-content;margin-left:0;margin-right:0;padding:0 10px 0 54px">LIMPIAR FILTROS</a>', unsafe_allow_html=True)

        with f4:
            render_menu()

        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        st.markdown(NEON_PILL_CSS, unsafe_allow_html=True)
        st.markdown(
            """
            <style>
            .st-key-btn_vip_candidates button { --c:#1e9bff; }
            .st-key-btn_guests_directory button { --c:#1e9bff; }
            .st-key-btn_pending button { --c:#1e9bff; }
            div[data-testid="stHorizontalBlock"]:has(.st-key-btn_pending) { justify-content:flex-start !important; gap:12px !important; }
            div[data-testid="stHorizontalBlock"]:has(.st-key-btn_pending) [data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        if reminders_tiene_contenido():
            st.markdown(_reminders_red_css(), unsafe_allow_html=True)
        if pending_tiene_contenido():
            st.markdown(
                """
                <style>
                .st-key-btn_pending button {
                    --c:#FF1744;
                    background: linear-gradient(135deg,#B91C1C,#FF1744) !important;
                    color:#ffffff !important;
                    border:1px solid rgba(255,23,68,.7) !important;
                    box-shadow:0 0 14px rgba(255,23,68,.55) !important;
                    animation: pendingPulse 1.6s ease-in-out infinite;
                }
                @keyframes pendingPulse {
                    0%, 100% { box-shadow:0 0 10px rgba(255,23,68,.45); }
                    50% { box-shadow:0 0 20px rgba(255,23,68,.85); }
                }
                </style>
                """,
                unsafe_allow_html=True,
            )
        if pending_tiene_contenido():
            # Menú brillante: el icono PENDING también se pone rojo con texto
            st.markdown(
                """
                <style>
                .st-key-glow_nav .st-key-glow_nav_pending button::before {
                    background:#FF1744 !important;
                    box-shadow:0 0 6px #FF1744, 0 0 18px rgba(255,23,68,.7), 0 0 28px rgba(255,23,68,.45) !important;
                    animation: glowNavPendingPulse 1.6s ease-in-out infinite;
                }
                @keyframes glowNavPendingPulse {
                    0%, 100% { box-shadow:0 0 6px #FF1744, 0 0 14px rgba(255,23,68,.5); }
                    50% { box-shadow:0 0 10px #FF1744, 0 0 24px rgba(255,23,68,.9); }
                }
                </style>
                """,
                unsafe_allow_html=True,
            )
        with nav_col:
            _glow_nav_bar()
        with ico_host:
            ico_calc_col, ico_cal_col, ico_cnt_col, ico_notas_col, ico_dir_col, ico_box_col, ico_bonus_col, ico_guest_col = st.columns(8, gap="small")
        _top_icons = [
            (ico_calc_col, "🧮", "Calculadora", "top_ico_calc", "open_calculator"),
            (ico_cal_col, "📆", "Almanaque", "top_ico_almanaque", "open_calendar"),
            (ico_cnt_col, "🔢", "Contador", "top_ico_contador", "open_shared_counter"),
            (ico_notas_col, "📝", "Notas", "top_ico_notas", "open_notas"),
            (ico_dir_col, "📇", "Directorio", "top_ico_directorio", "open_directorio"),
            (ico_box_col, "📁", "BOX FILES", "top_ico_box", None),
            (ico_bonus_col, "💰", "BONUS", "top_ico_bonus", "action_bonus"),
            (ico_guest_col, "🛎", "Guest Services", "top_ico_guest", "open_guest_mini"),
        ]
        _top_ico_css = ""
        _app_dir = os.path.dirname(os.path.abspath(__file__))
        for _col, _ico, _tip, _key, _flag in _top_icons:
            _png_name = _tip.split(" ")[0] + ".png"
            _png_path = os.path.join(_app_dir, _png_name)
            if os.path.exists(_png_path):
                with open(_png_path, "rb") as _fh:
                    _png_b64 = base64.b64encode(_fh.read()).decode("utf-8")
                _top_ico_css += (
                    'html body [class*="st-key-' + _key + '"] button[class] { background-image:url("data:image/png;base64,'
                    + _png_b64 + '") !important; background-size:34px 34px !important; background-repeat:no-repeat !important; background-position:center !important; }'
                    'html body [class*="st-key-' + _key + '"] button[class] p { font-size:0 !important; }'
                )
                _ico = " "
            with _col:
                with st.container(key=_key):
                    if _flag is None:
                        st.link_button(_ico, BOX_FOLDER_URL, help=_tip, key="do_" + _key)
                    elif _flag == "action_bonus":
                        st.button(_ico, help=_tip, key="do_" + _key, on_click=_top_bonus)
                    elif st.button(_ico, help=_tip, key="do_" + _key):
                        st.session_state[_flag] = True
                        st.query_params["skip_splash"] = "1"
                        st.rerun()
        if _top_ico_css:
            st.markdown("<style>" + _top_ico_css + "</style>", unsafe_allow_html=True)
        st.markdown(
            """<style>
            div[data-testid="stColumn"]:has(div[data-testid="stHorizontalBlock"] [class*="st-key-top_ico_"]) { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
            div[data-testid="stHorizontalBlock"]:has([class*="st-key-top_ico_"]) > div[data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
            div[data-testid="stHorizontalBlock"]:has([class*="st-key-top_ico_"]) { gap:8px !important; }
            div[data-testid="stHorizontalBlock"]:has(div[data-testid="stColumn"] [class*="st-key-top_ico_"]) { gap:8px !important; flex-wrap:wrap !important; }
            html body [class*="st-key-top_ico_"] button { width:42px !important; min-width:42px !important; height:42px !important; min-height:42px !important;
                padding:0 !important; border-radius:0 !important; border:none !important; color:#f0faff !important;
                background:transparent !important; box-shadow:none !important;
                display:flex !important; align-items:center !important; justify-content:center !important; }
            html body [class*="st-key-top_ico_"] button p { margin:0 !important; font-size:22px !important; line-height:1 !important; }
            html body [class*="st-key-top_ico_box"] a { width:42px !important; min-width:42px !important; height:42px !important; min-height:42px !important;
                padding:0 !important; border:none !important; background:transparent !important; box-shadow:none !important; color:#f0faff !important;
                display:flex !important; align-items:center !important; justify-content:center !important; text-decoration:none !important; }
            html body [class*="st-key-top_ico_box"] a p { margin:0 !important; font-size:22px !important; line-height:1 !important; }
            html body [class*="st-key-top_ico_box"] a:hover { filter:drop-shadow(0 0 6px #1e9bff) brightness(1.2) !important; background-color:transparent !important; }
            html body [class*="st-key-top_ico_"] button:hover { filter:drop-shadow(0 0 6px #1e9bff) brightness(1.2) !important; background-color:transparent !important; }
            </style>""",
            unsafe_allow_html=True,
        )
        st.markdown("<style>div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { flex-wrap:wrap !important; align-items:center !important; } @media (min-width:1600px){ div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { flex-wrap:nowrap !important; } } @media (max-width:1600px){ div[data-testid='stHorizontalBlock']:has(.chip-day) { margin-top:0 !important; } } @media (max-width:1366px){ div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { width:60vw !important; max-width:60vw !important; } } div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) > div[data-testid='stColumn'] { align-self:center !important; } div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) div[data-testid='stElementContainer'] { margin-top:0 !important; margin-bottom:0 !important; } div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) div[data-testid='stVerticalBlock'] { gap:0 !important; } div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill { transform:translateY(-25px) !important; } div[data-testid='stHorizontalBlock']:has(.chip-day) { margin-top:-34px !important; } html body .st-key-btn_vip_candidates button, html body .st-key-btn_guests_directory button, html body .st-key-btn_pending button, html body .st-key-btn_occ_summary button, html body .st-key-btn_tools_pop button { width:auto !important; min-width:0 !important; padding:0 12px 0 56px !important; font-size:10px !important; letter-spacing:.5px !important; } html body div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill { padding:0 12px 0 56px !important; }</style>", unsafe_allow_html=True)
        st.markdown(
            """
            <style>
            /* Compactar la fila de filtros y subirla justo debajo del bloque superior */
            html body .st-key-btn_vip_candidates button, html body .st-key-btn_guests_directory button,
            html body .st-key-btn_pending button, html body .st-key-btn_occ_summary button,
            html body .st-key-btn_tools_pop button, html body div[class*="st-key-main_menu_btn"] button,
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill {
                height:46px !important; min-height:46px !important; font-size:12px !important;
                letter-spacing:.4px !important; padding:0 8px 0 58px !important; top:0 !important;
            }
            html body div[class*="st-key-main_menu_btn"] button { font-size:12px !important; padding:0 8px 0 58px !important; }
            html body div[class*="st-key-main_menu_btn"] { margin-top:0 !important; }
            html body .st-key-btn_vip_candidates button p, html body .st-key-btn_guests_directory button p,
            html body .st-key-btn_pending button p, html body .st-key-btn_occ_summary button p,
            html body .st-key-btn_tools_pop button p, html body div[class*="st-key-main_menu_btn"] button p,
            html body .st-key-btn_vip_candidates button > div, html body .st-key-btn_guests_directory button > div,
            html body .st-key-btn_pending button > div, html body .st-key-btn_occ_summary button > div,
            html body .st-key-btn_tools_pop button > div, html body div[class*="st-key-main_menu_btn"] button > div,
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill * { font-size:12px !important; line-height:1.1 !important; }
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill { transform:none !important; }
            html body .st-key-checkin_date_wrap { width:128px !important; max-width:128px !important; }
            html body .st-key-checkin_date_wrap label p { font-size:7px !important; letter-spacing:.3px !important; margin-bottom:0 !important; }
            html body .st-key-checkin_date_wrap input { height:46px !important; min-height:46px !important; font-size:11px !important; padding:0 8px !important; }
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) div[data-testid="stVerticalBlock"] { gap:0 !important; }
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { margin-top:0 !important; } html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { flex-wrap:nowrap !important; } html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) > div[data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; }
                    /* Circulos de iconos mas grandes */
            html body .st-key-btn_vip_candidates button::before, html body .st-key-btn_guests_directory button::before, html body .st-key-btn_pending button::before, html body .st-key-btn_occ_summary button::before, html body .st-key-btn_tools_pop button::before, html body div[class*="st-key-main_menu_btn"] button::before, html body a.neon-pill::before {
                width:42px !important; height:42px !important; left:5px !important; font-size:21px !important;
            }
            html body .st-key-btn_vip_candidates button::after, html body .st-key-btn_guests_directory button::after, html body .st-key-btn_pending button::after, html body .st-key-btn_occ_summary button::after, html body .st-key-btn_tools_pop button::after, html body div[class*="st-key-main_menu_btn"] button::after, html body a.neon-pill::after {
                left:54px !important; height:32px !important;
            }
    /* Chips de checkout mas bajos */
            html body div[class*="st-key-main_menu_btn"] button, html body div[class*="st-key-main_menu_btn"] button * { font-size:13px !important; line-height:1.1 !important; }
            html body .chip-day { min-height:24px !important; padding:2px 18px !important; font-size:10.5px !important; }
            html body .st-key-bulk_row button { height:28px !important; min-height:28px !important; }
            /* Quitar el espacio de los bloques que solo llevan CSS */
            html body div[data-testid="stLayoutWrapper"]:has(.chip-day) ~ div[data-testid="stElementContainer"]:has(style):not(:has(a)):not(:has(button)):not(:has(input)):not(:has(.total-badge)):not(:has([data-testid="stDataFrame"])) { display:none !important; }
            html body div[data-testid="stLayoutWrapper"]:has(.chip-day) ~ div[data-testid="stElementContainer"]:not(:has(a,button,input,.total-badge,canvas,iframe,img,svg,p,span,table,[role="grid"],[role="table"],[class*="dataframe" i],[class*="DataFrame"],[data-testid*="Frame"],[data-testid*="Table"])):not(:has(*:not(style):not(div):not(hr)))  { display:none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        # Celular: la fila de filtros se acomoda en varias lineas en vez de salirse por los lados
        st.markdown(
            """
            <style>
            @media (max-width:768px) {
                html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) {
                    width:100% !important; max-width:100% !important; flex-wrap:wrap !important;
                    justify-content:flex-start !important; gap:6px !important; margin-left:0 !important; margin-right:0 !important;
                }
                html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) > div[data-testid="stColumn"] {
                    flex:0 1 auto !important; width:auto !important; min-width:0 !important; max-width:100% !important;
                }
                html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill {
                    white-space:nowrap !important;
                }
                html body div[data-testid="stColumn"]:has(.st-key-checkin_date_wrap) {
                    width:100% !important; max-width:100% !important; flex:1 1 100% !important; min-width:0 !important;
                }
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <style>
            /* Botones de la barra (filtros, VIP, Huéspedes, Pending, Tools, Rep. Occ): más chicos y rojo al hover, igual que LOGOUT */
            html body .st-key-btn_vip_candidates button,
            html body .st-key-btn_guests_directory button,
            html body .st-key-btn_pending button,
            html body .st-key-btn_occ_summary button,
            html body .st-key-btn_tools_pop button,
            html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill {
                height:40px !important; min-height:40px !important; font-size:12px !important;
                padding:0 10px 0 54px !important; top:0 !important;
            }
            html body .st-key-btn_vip_candidates button::before, html body .st-key-btn_guests_directory button::before, html body .st-key-btn_pending button::before, html body .st-key-btn_occ_summary button::before, html body .st-key-btn_tools_pop button::before, html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill::before {
                width:30px !important; height:30px !important; left:5px !important; font-size:15px !important;
            }
            html body .st-key-btn_vip_candidates button::after, html body .st-key-btn_guests_directory button::after, html body .st-key-btn_pending button::after, html body .st-key-btn_occ_summary button::after, html body .st-key-btn_tools_pop button::after, html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill::after {
                left:42px !important; height:22px !important;
            }
            html body .st-key-btn_vip_candidates button:hover, html body .st-key-btn_guests_directory button:hover, html body .st-key-btn_pending button:hover, html body .st-key-btn_occ_summary button:hover, html body .st-key-btn_tools_pop button:hover, html body div[data-testid="stHorizontalBlock"]:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) a.neon-pill:hover {
                --c:#ff2d3d !important; background:#7a0b14 !important; border-color:#ff2d3d !important; color:#ffffff !important;
                box-shadow:0 0 10px #ff3b4a, 0 0 28px rgba(255,30,50,.85), inset 0 0 18px rgba(255,30,50,.55) !important;
                filter:none !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )


    st.markdown("<style>html body div[data-testid='stHorizontalBlock']:has(.st-key-checkin_date_wrap):not(:has(.chip-day)) { margin-top:-40px !important; }</style>", unsafe_allow_html=True)
    st.markdown("<div style='height:0px'></div>", unsafe_allow_html=True)
    st.markdown(
        """
        <style>
        .search-wrapper { position: relative; max-width: 100%; }
        .search-wrapper input {
            padding-left: 36px !important;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%238ca4ba' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='11' cy='11' r='8'/%3E%3Cpath d='m21 21-4.35-4.35'/%3E%3C/svg%3E") !important;
            background-repeat: no-repeat !important;
            background-position: 12px center !important;
            background-size: 16px 16px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    # "TOTAL RESERVAS" (o "RESERVAS FILTRADAS" si hay filtros activos) se
    # muestra aquí, justo encima del buscador rápido: primero la etiqueta,
    # luego el número — a pedido del usuario.
    with st.container(key="total_badge_wrap"):
        st.markdown(
            f'<div class="total-badge"><div class="summary-label">{total_label}</div>'
            f'<div class="summary-value">{total_display}</div></div>',
            unsafe_allow_html=True,
        )
    st.markdown(
        "<style>"
        ".st-key-total_badge_wrap { margin-top:-30px !important; width:500px !important; max-width:100% !important; }"
        ".st-key-total_badge_wrap .total-badge { width:100% !important; box-sizing:border-box !important; }"
        "div[data-testid='stTextInput']:has(input[placeholder*='Buscar por nombre']) { width:500px !important; max-width:100% !important; }"
        ".total-badge .summary-label { color:#FFD700 !important; text-shadow:0 0 6px rgba(255,215,0,.65); }"
        "input[placeholder*='Buscar por nombre'], input[placeholder*='Buscar por nombre']::placeholder { color:#FFD700 !important; opacity:1 !important; text-shadow:0 0 6px rgba(255,215,0,.55); }"
        ".st-key-main_filter_caption, .st-key-main_filter_caption * { color:#FFD700 !important; text-shadow:0 0 6px rgba(255,215,0,.55); }"
        "</style>",
        unsafe_allow_html=True,
    )
    _c_busq, _c_brand = st.columns([5, 4], vertical_alignment="center")
    with _c_busq:
        st.text_input(
            "Búsqueda rápida",
            key="global_search",
            placeholder="🔍 Buscar por nombre, teléfono, reserva, VIP, Relaxury...",
            label_visibility="collapsed",
            on_change=st.rerun,
        )
    with _c_brand:
        st.markdown(
            "<style>"
            ".fw-brand { font-family:'Cinzel',Georgia,serif; font-weight:900; font-size:40px; letter-spacing:4px; line-height:1.1;"
            " text-align:left; margin-left:0; white-space:nowrap; color:transparent; -webkit-text-fill-color:transparent;"
            " background:url(\"" + GLASS_BG_URL + "\") center / 260% auto repeat;"
            " -webkit-background-clip:text; background-clip:text; animation:fwMove 9s linear infinite;"
            " filter:drop-shadow(0 0 6px rgba(212,175,55,.45)); }"
            "@keyframes fwMove { from { background-position:0% 50%; } to { background-position:100% 50%; } }"
            "div[data-testid=\"stHorizontalBlock\"]:has(.fw-brand) > div[data-testid=\"stColumn\"]:first-child { flex:0 0 530px !important; width:530px !important; min-width:0 !important; }"
            "div[data-testid=\"stHorizontalBlock\"]:has(.fw-brand) > div[data-testid=\"stColumn\"]:last-child { flex:0 0 auto !important; width:auto !important; }"
            "</style>"
            '<div class="fw-brand">FRED WAYNE</div>',
            unsafe_allow_html=True,
        )
    filtered, filters = apply_filters(df)

    if filters:
        captions = []
        if "checkout" in filters:
            captions.append("Check-out: " + safe_text(filters["checkout"]))
        if "arrival" in filters:
            captions.append("Check-in: " + safe_text(filters["arrival"]))
        if "search" in filters:
            captions.append("Búsqueda: " + safe_text(filters["search"]))
        with st.container(key="main_filter_caption"):
            st.caption(" | ".join(captions))

    st.markdown("<div style='height:5px'></div>", unsafe_allow_html=True)

    # --- Seleccion masiva ---
    if "bulk_selected_ids" not in st.session_state:
        st.session_state.bulk_selected_ids = []

    bulk_ids = st.session_state.bulk_selected_ids
    all_ids = filtered["id"].dropna().astype(str).tolist() if not filtered.empty else []

    # Banner de seleccion individual o masiva
    selected = st.session_state.get("selected_reservation")
    if selected and not bulk_ids:
        sel_id = safe_text(str(selected.get("id", "")))
        name, room = safe_text(selected.get("name", "N/A")), safe_text(selected.get("room", "—"))
        st.markdown(f'<div class="selection-banner"><b>RESERVA SELECCIONADA</b> &nbsp; {name} &nbsp;|&nbsp; Room: {room}</div>', unsafe_allow_html=True)
        # Botones reales (no links): abren popups flotantes sin cambiar de pagina.
        st.markdown(
            """
            <style>
            .st-key-selection_actions { max-width:none; }
            div[data-testid="stHorizontalBlock"]:has(.st-key-btn_sel_editar) { justify-content:flex-start !important; gap:12px !important; }
            div[data-testid="stHorizontalBlock"]:has(.st-key-btn_sel_editar) > div[data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
            .st-key-selection_actions [data-testid="stButton"] { display:flex !important; justify-content:flex-start !important; width:100% !important; }
            .st-key-selection_actions button {
                position:relative !important; overflow:visible !important;
                width:fit-content !important; min-width:0 !important;
                height:46px !important; min-height:46px !important; padding:0 26px 0 68px !important;
                background: linear-gradient(90deg, #05080f 0%, #0d1320 55%, #05080f 100%) !important;
                border:2px solid var(--c) !important; border-radius:999px !important;
                color:#f5f7fb !important;
                font-family:'Orbitron','Segoe UI',sans-serif !important;
                font-weight:700 !important; font-size:13px !important; letter-spacing:2px !important;
                text-transform:uppercase !important;
                text-shadow:0 0 4px var(--c) !important;
                box-shadow: 0 0 3px var(--c), 0 0 9px color-mix(in srgb, var(--c) 30%, transparent), inset 0 0 8px color-mix(in srgb, var(--c) 18%, transparent) !important;
                transition: box-shadow .2s ease, filter .2s ease !important;
            }
            .st-key-selection_actions button p {
                color:inherit !important; font-family:inherit !important; font-weight:inherit !important;
                letter-spacing:inherit !important; margin:0 !important;
            }
            .st-key-selection_actions button::before {
                content:var(--ico); position:absolute; left:4px; top:50%; transform:translateY(-50%);
                width:36px; height:36px; box-sizing:border-box; border-radius:50%;
                border:2px solid var(--c); display:flex; align-items:center; justify-content:center;
                background: radial-gradient(circle, color-mix(in srgb, var(--c) 30%, #000) 0%, #05080f 85%);
                box-shadow: 0 0 6px var(--c), inset 0 0 8px color-mix(in srgb, var(--c) 45%, transparent);
                color:#ffffff; font-size:17px; line-height:1; text-shadow:0 0 6px var(--c);
            }
            .st-key-selection_actions button::after {
                content:""; position:absolute; left:50px; top:50%; transform:translateY(-50%);
                width:2px; height:28px; background:linear-gradient(var(--c), color-mix(in srgb, var(--c) 50%, #fff));
                box-shadow:0 0 6px var(--c);
            }
            .st-key-selection_actions button:focus, .st-key-selection_actions button:focus-visible, .st-key-selection_actions button:active {
                outline:none !important; border-color:var(--c) !important;
            }
            .st-key-selection_actions button:hover {
                filter:brightness(1.15) !important; border-color:var(--c) !important; color:#ffffff !important;
                box-shadow: 0 0 4px var(--c), 0 0 14px color-mix(in srgb, var(--c) 40%, transparent), inset 0 0 10px color-mix(in srgb, var(--c) 25%, transparent) !important;
            }
            .st-key-btn_sel_editar { --c:#D97706; --ico:"✎"; }
            .st-key-btn_sel_info { --c:#1e9bff; --ico:"ℹ"; }
            .st-key-btn_sel_carta { --c:#7C3AED; --ico:"✉"; }
            .st-key-btn_sel_borrar { --c:#E11D48; --ico:"🗑"; }
            .st-key-btn_sel_deselect { --c:#3a3a3a; --ico:"✖"; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="selection_actions"):
            act1, act_info, act2, act3, act4 = st.columns(5)
            with act1:
                with st.container(key="btn_sel_editar"):
                    if st.button("EDITAR", use_container_width=True, key="do_sel_editar"):
                        st.session_state["open_editar"] = True
                        st.rerun()
            with act_info:
                with st.container(key="btn_sel_info"):
                    if st.button("VER INFO", use_container_width=True, key="do_sel_info"):
                        st.session_state["open_ver_info"] = True
                        st.rerun()
            with act2:
                with st.container(key="btn_sel_carta"):
                    if st.button("CARTA", use_container_width=True, key="do_sel_carta"):
                        st.session_state["open_carta"] = True
                        st.rerun()
            with act3:
                with st.container(key="btn_sel_borrar"):
                    if st.button("BORRAR", use_container_width=True, key="do_sel_borrar"):
                        st.session_state["open_borrar"] = True
                        st.rerun()
            with act4:
                with st.container(key="btn_sel_deselect"):
                    if st.button("DESELECCIONAR", use_container_width=True, key="do_sel_deselect"):
                        clear_page()
    elif bulk_ids:
        st.markdown(
            f'<div class="selection-banner" style="border-color:#E11D48;background:#1a0000">'
            f'<b>RESERVAS SELECCIONADAS: {len(bulk_ids)}</b> &nbsp; | &nbsp;'
            f'<span style="color:#ff6b6b">Listas para eliminar</span></div>',
            unsafe_allow_html=True,
        )
        with st.form("bulk_delete_form", clear_on_submit=True):
            pwd_col, btn_col = st.columns([2, 3])
            with pwd_col:
                bulk_password = st.text_input("Clave de autorizacion", type="password", label_visibility="collapsed", placeholder="Contrasena de borrado")
            with btn_col:
                st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
                submitted_bulk = st.form_submit_button("BORRAR SELECCIONADAS", type="primary", use_container_width=True)
            if submitted_bulk:
                expected = st.secrets.get("DELETE_PASSWORD", "")
                if not expected:
                    st.error("Configura DELETE_PASSWORD en los Secrets.")
                elif bulk_password != expected:
                    st.error("Clave incorrecta.")
                else:
                    eliminar_reservas(bulk_ids)
                    st.session_state.bulk_selected_ids = []
                    st.session_state.pop("selected_reservation", None)
                    st.session_state.pop("selected_reservation_id", None)
                    st.success(f"{len(bulk_ids)} reservas eliminadas correctamente.")
                    clear_page()
        st.markdown(
            '<div class="action-links" style="grid-template-columns:repeat(2,minmax(110px,1fr));max-width:400px">'
            f'<a class="action-link" href="{url_with(skip_splash="1")}" target="_self" style="background:#3a3a3a">CANCELAR SELECCION</a>'
            '</div>',
            unsafe_allow_html=True,
        )

    render_reservations_grid(filtered)


# -----------------------------------------------------------------------------
# App
# -----------------------------------------------------------------------------

# Cursor dorado con halo (estilo Glow Pointer)
st.markdown(
    """<style>
html, body, [data-testid="stAppViewContainer"], .stApp {
    cursor: url('data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%2232%22%20height%3D%2232%22%20viewBox%3D%220%200%2032%2032%22%3E%3Cdefs%3E%3CradialGradient%20id%3D%22h%22%20cx%3D%2250%25%22%20cy%3D%2250%25%22%20r%3D%2250%25%22%3E%3Cstop%20offset%3D%220%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220.55%22%2F%3E%3Cstop%20offset%3D%220.5%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220.18%22%2F%3E%3Cstop%20offset%3D%221%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220%22%2F%3E%3C%2FradialGradient%3E%3CradialGradient%20id%3D%22d%22%20cx%3D%2240%25%22%20cy%3D%2240%25%22%20r%3D%2260%25%22%3E%3Cstop%20offset%3D%220%22%20stop-color%3D%22%23FFF6CC%22%2F%3E%3Cstop%20offset%3D%220.6%22%20stop-color%3D%22%23FFD700%22%2F%3E%3Cstop%20offset%3D%221%22%20stop-color%3D%22%23B8860B%22%2F%3E%3C%2FradialGradient%3E%3C%2Fdefs%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%2216%22%20r%3D%2215%22%20fill%3D%22url%28%23h%29%22%2F%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%2216%22%20r%3D%223.2%22%20fill%3D%22url%28%23d%29%22%2F%3E%3C%2Fsvg%3E') 16 16, auto !important;
}
button, a, [role="button"], select, summary, label[for] {
    cursor: url('data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%2232%22%20height%3D%2232%22%20viewBox%3D%220%200%2032%2032%22%3E%3Cdefs%3E%3CradialGradient%20id%3D%22h%22%20cx%3D%2250%25%22%20cy%3D%2250%25%22%20r%3D%2250%25%22%3E%3Cstop%20offset%3D%220%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220.5%22%2F%3E%3Cstop%20offset%3D%220.6%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220.15%22%2F%3E%3Cstop%20offset%3D%221%22%20stop-color%3D%22%23FFD700%22%20stop-opacity%3D%220%22%2F%3E%3C%2FradialGradient%3E%3C%2Fdefs%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%2216%22%20r%3D%2215%22%20fill%3D%22url%28%23h%29%22%2F%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%2216%22%20r%3D%229%22%20fill%3D%22none%22%20stroke%3D%22%23FFD700%22%20stroke-width%3D%221.6%22%2F%3E%3Ccircle%20cx%3D%2216%22%20cy%3D%2216%22%20r%3D%222%22%20fill%3D%22%23FFF6CC%22%2F%3E%3C%2Fsvg%3E') 16 16, pointer !important;
}
</style>""",
    unsafe_allow_html=True,
)
show_header()
render_main_spin_logo()
reservations = cargar_reservaciones()
action = get_action()

# Auto-abrir calculadora si viene de redirección legacy
if st.session_state.pop("open_calculator", False):
    calculator_dialog()

# Auto-abrir almanaque si viene de redirección
if st.session_state.pop("open_calendar", False):
    calendar_dialog()

# Auto-abrir el logo Fred Wayne desde el menu de Herramientas
if st.session_state.pop("open_logo", False):
    logo_dialog()

# Auto-abrir el formulario P. Dinning desde el menu de Herramientas
if st.session_state.pop("open_pdinning", False):
    pdinning_dialog()

# Tarjetas volteadas del header (arrivals / reminders / QR code): el cuerpo solo existe mientras la tarjeta esta volteada
st.markdown(_header_card_flip_css(), unsafe_allow_html=True)
if st.session_state.get("arrivals_flipped", False):
    with st.container(key="card_arrivals_back"):
        _arrivals_card_body()

if st.session_state.get("qrcode_flipped", False):
    with st.container(key="card_qrcode_back"):
        _qrcode_card_body()

if st.session_state.get("reminders_flipped", False):
    with st.container(key="card_reminders_back"):
        _reminders_card_body()

# Auto-abrir los popups de reservas (nueva / editar / carta / borrar)
if st.session_state.pop("open_nueva", False):
    new_reservation_dialog()

if st.session_state.pop("open_editar", False):
    edit_reservation_dialog()

if st.session_state.pop("open_carta", False):
    letter_dialog()

if st.session_state.pop("open_borrar", False):
    delete_reservation_dialog()

# Auto-abrir los popups de operaciones (importar / exportar / reporte / agenda)
if st.session_state.pop("open_importar", False):
    import_dialog()

if st.session_state.pop("open_exportar", False):
    export_dialog()

if st.session_state.pop("open_reporte", False):
    report_dialog()

if st.session_state.pop("open_agenda", False):
    agenda_dialog()

# Auto-abrir el popup de edicion de reminders
if st.session_state.pop("open_reminders_edit", False):
    reminder_edit_dialog()

# Auto-abrir los popups del directorio telefónico
if st.session_state.pop("open_directorio", False):
    directorio_dialog()

# Auto-abrir el popup pequeño de Guest Services (icono junto a Directorio)
if st.session_state.pop("open_guest_mini", False):
    guest_services_mini_dialog()

if st.session_state.pop("open_directorio_new", False):
    directorio_new_dialog()

if st.session_state.pop("open_directorio_import", False):
    directorio_import_dialog()

# Auto-abrir el popup de posibles VIP (analiza el filtro actual)
if st.session_state.pop("open_vip_candidates", False):
    vip_candidates_dialog()

# Auto-abrir el popup de detalle de categoría (click en VIP/BIRTHDAY/
# HONEYMOON/BABYMOON/ANNIVERSARY/TEAM MEMBER/LEISURE/RELAXURY en el gráfico)
if st.session_state.pop("open_category_detail", False):
    category_detail_dialog()

# Auto-abrir los popups de Huéspedes (lista + ficha de contacto extra).
# Nunca deben abrirse los dos en el mismo ciclo (Streamlit no permite
# dialogs anidados) — si por algún residuo ambas banderas quedaron en
# True, gana la ficha de detalle (la más específica).
_open_guests = st.session_state.pop("open_guests", False)
_open_guests_detail = st.session_state.pop("open_guests_detail", False)
if _open_guests_detail:
    guests_detail_dialog()
elif _open_guests:
    guests_dialog()

# Auto-abrir el popup de Pending (block de notas de 15 líneas)
if st.session_state.pop("open_pending", False):
    pending_dialog()

# Auto-abrir el popup de reservas Recognition.
if st.session_state.pop("open_recognition", False):
    recognition_dialog()

# Auto-abrir el contador compartido.
if st.session_state.pop("open_shared_counter", False):
    shared_counter_dialog()

# Auto-abrir el popup de check-in del día.
if st.session_state.pop("open_checkin_dia", False):
    checkin_dia_dialog()

# Auto-abrir el bloc de notas (siempre arranca en la lista, no en el editor).
if st.session_state.pop("open_notas", False):
    st.session_state["notas_modo"] = None
    notas_dialog()

# Auto-abrir el popup de VIP Alert (captura + descarga en Word). Streamlit
# sólo permite un popup a la vez: al abrirse se limpia la bandera de Editar.
if st.session_state.pop("open_vip_alert", False):
    st.session_state.pop("open_editar", None)
    vip_alert_dialog()

# Popup de información completa de la reserva elegida en el Reporte de Ocupación.
_occ_guest = st.session_state.pop("occ_guest_detail", None)
if _occ_guest is not None:
    st.session_state.pop("open_editar", None)
    occ_guest_dialog(_occ_guest)

# Detalle de una fila del Reporte de Ocupación (abierto desde el popup REP. OCC).
_occ_pick = st.session_state.pop("occ_detail_pick", None)
if _occ_pick is not None:
    occ_detail_dialog(*_occ_pick)

# Popup VER INFO (solo lectura) desde los botones de la reserva seleccionada.
if st.session_state.pop("open_ver_info", False):
    _ver_info_res = st.session_state.get("selected_reservation")
    if _ver_info_res:
        occ_guest_dialog(_ver_info_res, allow_edit=False)


WAYNE_PHOTO_FILENAMES = ("Wayne Foto.png", "Wayne_Foto.png", "wayne_foto.png", "WayneFoto.png", "wayne foto.png")

ABOUT_HTML = """
<style>
html, body { margin:0; height:100%; background:#05080f; font-family:'Orbitron','Segoe UI',sans-serif; overflow:hidden; }
.stage { perspective:1100px; perspective-origin:50% 40%; display:flex; justify-content:center; align-items:center; height:400px; }
.scene { position:relative; width:250px; height:380px; transform-style:preserve-3d; transform:rotateX(-6deg) rotateY(0deg);
  transition:transform 2.4s cubic-bezier(.45,.05,.25,1); }
.fig { position:absolute; left:0; top:0; width:250px; height:380px; transform-style:preserve-3d; }
.fig img { position:absolute; left:0; top:0; width:100%; height:100%; object-fit:contain; }
.disc { pointer-events:none; position:absolute; left:-30px; top:225px; width:310px; height:310px; border-radius:50%; transform:rotateX(80deg);
  background:radial-gradient(circle, rgba(30,155,255,.35) 0%, rgba(30,155,255,.12) 55%, rgba(5,8,15,0) 72%);
  border:2px solid #1e9bff; box-shadow:0 0 14px #1e9bff, inset 0 0 22px rgba(30,155,255,.45); }
.disc2 { pointer-events:none; position:absolute; left:10px; top:245px; width:230px; height:230px; border-radius:50%; transform:rotateX(80deg);
  border:1.5px solid rgba(143,211,255,.7); box-shadow:0 0 8px #8fd3ff; }
.ctrls { position:relative; z-index:10; display:flex; gap:12px; justify-content:center; margin-top:8px; }
.ctrls button { min-width:150px; height:42px; padding:0 18px; border:2px solid #1e9bff; border-radius:999px; cursor:pointer;
  background:linear-gradient(90deg,#02101f 0%,#061d38 55%,#02101f 100%); color:#f0faff; font:700 11px 'Orbitron','Segoe UI',sans-serif;
  letter-spacing:1.5px; text-transform:uppercase;
  box-shadow:0 0 3px #1e9bff, 0 0 9px rgba(30,155,255,.3), inset 0 0 8px rgba(30,155,255,.18); }
.ctrls button:hover { filter:brightness(1.2); }
</style>
<div class="stage"><div class="scene" id="scene">
  <div class="disc2"></div><div class="disc"></div>
  <div class="fig" id="fig"><img id="base" src="data:image/png;base64,__WAYNE_IMG__" alt="Wayne Foto"></div>
</div></div>
<div class="ctrls"><button id="rot">ROTATE</button><button id="rst">RESET</button></div>
<script>
(function () {
  var N = 26, STEP = 1.4, fig = document.getElementById('fig'), base = document.getElementById('base');
  // Capas apiladas en Z: la foto gana volumen y se ve 3D al girar.
  for (var i = 0; i < N; i++) {
    var layer = (i === 0) ? base : base.cloneNode();
    if (i > 0) { layer.removeAttribute('id'); fig.appendChild(layer); }
    var z = (i - (N - 1) / 2) * STEP;
    var shade = 0.55 + 0.45 * (i / (N - 1));
    layer.style.transform = 'translateZ(' + z.toFixed(2) + 'px)';
    layer.style.filter = i === N - 1 ? 'none' : 'brightness(' + shade.toFixed(2) + ')';
  }
  var ang = 0, scene = document.getElementById('scene');
  function apply() { scene.style.transform = 'rotateX(-6deg) rotateY(' + ang + 'deg)'; }
  document.getElementById('rot').onclick = function () { ang += 360; apply(); };
  document.getElementById('rst').onclick = function () { ang = 0; apply(); };
})();
</script>
"""


def _find_wayne_photo_path() -> str | None:
    """Devuelve la ruta de la foto de Wayne si existe junto a la app."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for filename in WAYNE_PHOTO_FILENAMES:
        candidate = os.path.join(base_dir, filename)
        if os.path.exists(candidate):
            return candidate
    return None


@st.dialog("ABOUT", width="small")
def about_dialog() -> None:
    """Popup ABOUT: foto de Wayne que gira 360 grados con ROTATE y regresa al frente con RESET."""
    photo_path = _find_wayne_photo_path()
    if photo_path:
        encoded = base64.b64encode(open(photo_path, "rb").read()).decode("utf-8")
        st.components.v1.html(ABOUT_HTML.replace("__WAYNE_IMG__", encoded), height=480, scrolling=False)
    else:
        st.warning(
            "No se encontro la foto. Sube `Wayne Foto.png` a tu repositorio junto a este archivo "
            "(tambien se aceptan `Wayne_Foto.png` o `wayne_foto.png`)."
        )


WAYNE_ACTIVE_HTML = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@700&display=swap');
html, body { margin:0; background:transparent; }
.card { position:relative; box-sizing:border-box; width:calc(100% - 10px); height:600px; margin:74px 5px 4px; border-radius:14px; overflow:hidden; background:#05080f;
  border:1.5px solid #00e5ff; box-shadow:0 0 12px rgba(0,229,255,.55), inset 0 0 18px rgba(0,229,255,.2);
  font-family:'Orbitron','Segoe UI',Arial,sans-serif; }
.photo { position:absolute; left:0; top:0; width:100%; height:100%; object-fit:cover; object-position:50% 25%; }
.shade-top { position:absolute; left:0; right:0; top:0; height:150px; background:linear-gradient(180deg, rgba(5,8,15,.92), rgba(5,8,15,0)); }
.shade-bot { position:absolute; left:0; right:0; bottom:0; height:270px; background:linear-gradient(0deg, rgba(5,8,15,.97) 22%, rgba(5,8,15,.6) 60%, rgba(5,8,15,0)); }
.title { position:absolute; top:18px; left:0; right:0; text-align:center; font-weight:700; font-size:20px; letter-spacing:4px; text-transform:uppercase;
  background:linear-gradient(90deg, #f5e6b0, #d4af37, #f5e6b0); -webkit-background-clip:text; background-clip:text; color:transparent;
  filter:drop-shadow(0 0 6px rgba(212,175,55,.5)); }
.stats { position:absolute; left:16px; right:16px; bottom:58px; display:flex; gap:10px; }
.tile { flex:1; text-align:center; }
.box { height:54px; display:flex; align-items:center; justify-content:center; border:1.5px solid #00e5ff; border-radius:10px;
  background:linear-gradient(180deg, rgba(4,26,36,.92), rgba(2,16,26,.92)); box-shadow:0 0 8px rgba(0,229,255,.55), inset 0 0 10px rgba(0,229,255,.2);
  color:#e8fbff; font-weight:700; font-size:26px; text-shadow:0 0 6px #00e5ff; }
.lbl { margin-top:8px; color:#f5e6b0; font-weight:700; font-size:13px; letter-spacing:2px; text-transform:uppercase; }
.since { position:absolute; left:0; right:0; bottom:16px; text-align:center; color:#8ca4ba; font-size:11px; letter-spacing:1.5px; text-transform:uppercase; }
.since b { color:#ff3b3b; font-weight:700; }
.since .gold { color:#ffe066; font-weight:700; margin-left:8px; text-shadow:0 0 6px rgba(255,214,70,.9), 0 0 14px rgba(212,175,55,.7); }
.wclock { position:absolute; left:0; right:0; top:0; height:70px; display:flex; flex-direction:column; align-items:center; justify-content:center; font-family:'Orbitron','Segoe UI',Arial,sans-serif; }
.wbox { display:inline-block; padding:4px 14px 3px 14px; border-radius:10px; border:2px solid #00e5ff; background:linear-gradient(180deg,#041a24,#02101a); box-shadow:0 0 10px rgba(0,229,255,.55), inset 0 0 12px rgba(0,229,255,.25); }
#wa-clock { color:#7ff6ff; font-size:24px; font-weight:700; line-height:1.1; letter-spacing:2px; text-shadow:0 0 6px #00e5ff, 0 0 16px rgba(0,229,255,.8); white-space:nowrap; }
#wa-ampm { font-size:11px; margin-left:4px; color:#7ff6ff; text-shadow:0 0 6px #00e5ff; }
.wdate { margin-top:4px; color:#00e5ff; font-size:13px; font-weight:700; font-family:'Segoe UI',Arial,sans-serif; }
</style>
<div class="wclock"><div class="wbox"><span id="wa-clock">--:--:--</span><span id="wa-ampm"></span></div><div class="wdate" id="wa-date">Loading...</div></div>
<div class="card">
  <img class="photo" src="data:image/png;base64,__WAYNE_IMG__" alt="Fred Wayne">
  <div class="shade-top"></div>
  <div class="shade-bot"></div>
  <div class="title">Active Days</div>
  <div class="stats">
    <div class="tile"><div class="box" id="wa-yy">0</div><div class="lbl">Years</div></div>
    <div class="tile"><div class="box" id="wa-mm">0</div><div class="lbl">Months</div></div>
    <div class="tile"><div class="box" id="wa-dd">0</div><div class="lbl">Days</div></div>
  </div>
  <div class="since">Online desde <b>Mar 1, 2026</b><span class="gold">And Counting...</span></div>
</div>
<script>
(function () {
  var SINCE = new Date(2026, 2, 1);
  function calc(from, to) {
    var y = to.getFullYear() - from.getFullYear(), m = to.getMonth() - from.getMonth(), d = to.getDate() - from.getDate();
    if (d < 0) { m -= 1; d += new Date(to.getFullYear(), to.getMonth(), 0).getDate(); }
    if (m < 0) { y -= 1; m += 12; }
    return [y, m, d];
  }
  function tick() {
    var now = new Date();
    var end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    var v = calc(SINCE, end);
    document.getElementById('wa-yy').textContent = v[0];
    document.getElementById('wa-mm').textContent = v[1];
    document.getElementById('wa-dd').textContent = v[2];
  }
  var clockFmt = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true });
  var dateFmt = new Intl.DateTimeFormat('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
  function tickClock() {
    var now = new Date();
    var parts = clockFmt.formatToParts(now);
    document.getElementById('wa-clock').textContent = parts.filter(function (p) { return p.type !== 'dayPeriod'; }).map(function (p) { return p.value; }).join('').trim();
    document.getElementById('wa-ampm').textContent = (parts.find(function (p) { return p.type === 'dayPeriod'; }) || {}).value || '';
    document.getElementById('wa-date').textContent = dateFmt.format(now);
  }
  tickClock();
  setInterval(tickClock, 1000);
  tick();
  setInterval(tick, 60000);
})();
</script>
"""


@st.dialog("FRED WAYNE", width="small")
def wayne_photo_dialog() -> None:
    """Popup del icono dorado: foto de Wayne con los dias activos de la app abajo."""
    photo_path = _find_wayne_photo_path()
    if photo_path:
        encoded = base64.b64encode(open(photo_path, "rb").read()).decode("utf-8")
        st.components.v1.html(WAYNE_ACTIVE_HTML.replace("__WAYNE_IMG__", encoded), height=690, scrolling=False)
    else:
        st.warning("No se encontro la foto. Sube `Wayne Foto.png` a tu repositorio junto a este archivo.")


MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December"]
ANALYTICS_LEVELS = ["0-15", "16-26", "27-40", "41-56", "57-72", "73-90", "91+"]
ANALYTICS_COLORS = ["#3a86ff", "#00e5ff", "#2ecc71", "#c6f36b", "#ffd60a", "#ff8c00", "#ff4d6d"]


def _analytics_level(n: int) -> str:
    """Rango de color segun la cantidad de reservas del mes."""
    for upper, label in (
        (15, "0-15"), (26, "16-26"), (40, "27-40"), (56, "41-56"), (72, "57-72"), (90, "73-90"),
    ):
        if n <= upper:
            return label
    return "91+"


def _analytics_chart_html(counts: list[int]) -> str:
    """Grafico de barras en SVG dentro de un componente aislado (iframe).

    Vega/Altair deja su tooltip flotando en la pagina al cerrar el popup; un iframe
    se elimina con el popup, asi que no queda nada en la pantalla.
    """
    W, H, PL, PR, PT, PB = 760, 280, 44, 8, 16, 70
    ymax = max(10, ((max(counts) + 9) // 10) * 10)
    plot_w = W - PL - PR
    plot_h = H - PT - PB
    slot = plot_w / 12
    bw = slot * 0.66
    parts = []
    for i in range(5):
        v = ymax * i / 4
        y = PT + plot_h - plot_h * i / 4
        parts.append(f'<line x1="{PL}" x2="{W - PR}" y1="{y:.1f}" y2="{y:.1f}" stroke="rgba(255,255,255,.2)"/>')
        parts.append(f'<text x="{PL - 6}" y="{y + 4:.1f}" text-anchor="end" class="ax">{v:.0f}</text>')
    for i, (name, n) in enumerate(zip(MONTHS_EN, counts)):
        color = ANALYTICS_COLORS[ANALYTICS_LEVELS.index(_analytics_level(n))]
        h = plot_h * n / ymax
        x = PL + i * slot + (slot - bw) / 2
        y = PT + plot_h - h
        cx = x + bw / 2
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="{color}">'
                     f'<title>{name}: {n} reservations</title></rect>')
        if n:
            parts.append(f'<text x="{cx:.1f}" y="{y - 4:.1f}" text-anchor="middle" class="val">{n}</text>')
        ly = PT + plot_h + 14
        parts.append(f'<text x="{cx:.1f}" y="{ly}" transform="rotate(-45 {cx:.1f} {ly})" '
                     f'text-anchor="end" class="ax">{name}</text>')
    legend = "".join(
        f'<span class="lg"><i style="background:{c}"></i>{lvl}</span>'
        for lvl, c in zip(ANALYTICS_LEVELS, ANALYTICS_COLORS)
    )
    return (
        "<!doctype html><html><head><style>"
        "html,body{margin:0;background:transparent;font-family:'Segoe UI',Arial,sans-serif;color:#e9f3ff;}"
        ".ax{font-size:12px;fill:#e9f3ff;}"
        ".val{font-size:12px;fill:#e9f3ff;font-weight:600;}"
        ".legend{display:flex;flex-wrap:wrap;gap:14px;align-items:center;font-size:13px;margin:6px 4px 0;}"
        ".lg i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;vertical-align:-1px;}"
        "</style></head><body>"
        f'<svg viewBox="0 0 {W} {H}" width="100%" height="300" preserveAspectRatio="xMidYMid meet" style="display:block">' + "".join(parts) + "</svg>"
        '<div class="legend"><b>Reservations per month:</b>' + legend + "</div>"
        "</body></html>"
    )


@st.dialog("📊 Analytics", width="large")
def analytics_dialog() -> None:
    """Popup Analytics (English): reservations per month by arrival date, year selector, colored chart and table."""
    summary = _arrival_dates_summary()
    current_year = date.today().year
    years = sorted({d.year for d, _lbl, _c in summary} | {current_year})
    year = st.selectbox("Year", years, index=years.index(current_year), key="analytics_year")
    counts = [0] * 12
    for d, _lbl, c in summary:
        if d.year == year:
            counts[d.month - 1] += c
    df = pd.DataFrame({
        "Month": MONTHS_EN,
        "Reservations": counts,
        "Range": [_analytics_level(n) for n in counts],
    })
    st.markdown(f"**Total {year}: {sum(counts)} reservations**")
    st.components.v1.html(_analytics_chart_html(counts), height=390)
    st.markdown(
        "<style>.st-key-analytics_tbl table, .st-key-analytics_tbl th, .st-key-analytics_tbl td "
        "{ color:#e9f3ff !important; border-color:rgba(255,255,255,.25) !important; }</style>",
        unsafe_allow_html=True,
    )
    with st.container(key="analytics_tbl"):
        st.table(df[["Month", "Reservations"]].set_index("Month"))


if st.session_state.pop("analytics_open", False):
    analytics_dialog()


if st.session_state.pop("wa_info_open", False):
    wayne_photo_dialog()


_TOP_POPUPS = {
    "wayne": wayne_photo_dialog,
    "operaciones": operaciones_dialog,
    "herramientas": herramientas_dialog,
    "concierge": concierge_services_dialog,
    "quick": quick_access_dialog,
    "directorio": directorio_dialog,
    "about": about_dialog,
}
if st.query_params.get("top") in _TOP_POPUPS:
    _top_fn = _TOP_POPUPS[st.query_params["top"]]
    del st.query_params["top"]
    st.query_params["skip_splash"] = "1"
    st.markdown(TOP_POPUP_OFFSET_CSS, unsafe_allow_html=True)
    _top_fn()


def _redirect_to_dialog(flag: str) -> None:
    """Quita `action` de la URL, conserva filtros y abre el popup en el dashboard."""
    if "action" in st.query_params:
        del st.query_params["action"]
    st.query_params["skip_splash"] = "1"
    st.session_state[flag] = True
    st.rerun()


if action == "nueva":
    _redirect_to_dialog("open_nueva")
elif action == "editar":
    _redirect_to_dialog("open_editar")
elif action == "importar":
    _redirect_to_dialog("open_importar")
elif action == "exportar":
    _redirect_to_dialog("open_exportar")
elif action == "agenda":
    _redirect_to_dialog("open_agenda")
elif action == "reporte":
    _redirect_to_dialog("open_reporte")
elif action == "calculadora":
    # Redirigir al dashboard y abrir dialog automáticamente (preservar filtros)
    for key in list(st.query_params.keys()):
        if key == "action":
            del st.query_params[key]
    st.query_params["skip_splash"] = "1"
    st.session_state["open_calculator"] = True
    st.rerun()
elif action == "almanaque":
    for key in list(st.query_params.keys()):
        if key == "action":
            del st.query_params[key]
    st.query_params["skip_splash"] = "1"
    st.session_state["open_calendar"] = True
    st.rerun()
elif action == "bonus":
    render_bonus()
elif action == "carta":
    _redirect_to_dialog("open_carta")
elif action == "cancelar":
    _redirect_to_dialog("open_borrar")
else:
    render_dashboard(reservations)


