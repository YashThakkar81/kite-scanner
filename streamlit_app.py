import streamlit as st
import pandas as pd
from kiteconnect import KiteConnect
from streamlit_gsheets import GSheetsConnection
import streamlit.components.v1 as components
import time
import os
import json
import pytz
import requests
from datetime import datetime, timedelta, time as dtime
from concurrent.futures import ThreadPoolExecutor
from streamlit_autorefresh import st_autorefresh

# --- LIVE CHART (TradingView lightweight-charts) ---
# V5: the live chart now loads TradingView's lightweight-charts library straight from a CDN
# inside the page, so `streamlit-lightweight-charts` is NO LONGER NEEDED. This old import is
# kept (harmless) and is simply unused.
try:
    from streamlit_lightweight_charts import renderLightweightCharts
    LWC_AVAILABLE = True
except Exception:
    LWC_AVAILABLE = False

# --- 1. CONFIGURATION & BLUE TOGGLE + TOOLTIP STYLING ---

st.set_page_config(page_title="Master Omni-Scanner Pro", layout="wide")
IST = pytz.timezone('Asia/Kolkata')

# ================================================================
# V7 — WHAT CHANGED (everything else is exactly as before)
# ================================================================
#  1) VIEW LIVE CHART now mirrors the Google Sheet's updated chart (Master Key V52.x):
#       - bigger candles by default (12 px per bar instead of the library's 6);
#       - 💾 Save now keeps the LAYOUT as well as the indicators (candle size / position and whether the
#         Indicators panel is open) in this browser; candle size is also remembered automatically when you zoom;
#       - the RSI EMA tag on the RSI pane shows its value (like the RSI tag);
#       - Daily VO (1,20) is shown in the Volume / Avg Vol / Vol M row (green at 50% or more, red below 0).
#  2) TELEGRAM NOTIFICATIONS ARE OFF BY DEFAULT. One master switch in the sidebar ("📨 Telegram notifications")
#     starts OFF in every new browser session; while it is off NOTHING is sent to Telegram (dashboard tabs, toasts and
#     the same-day triggered list keep working). Change TELEGRAM_DEFAULT_ON below to True to restore the old behaviour.
#     (The Google Sheet / Apps Script keeps sending its own Telegram alerts from Google's servers.)
#  3) STABLE SCREEN / CHART options (sidebar -> "🖥 Screen & Chart Stability"):
#       - Dashboard auto-refresh: every 60 s (as before) / 2 min / 5 min / PAUSED (stable chart).
#         The 60-second full-page refresh rebuilds the whole page (quotes, tables, chart) and is what made the chart
#         flicker / reset; "Paused" removes it and the chart then refreshes ONLY itself (its own Auto-refresh).
#       - The whole chart block is now a separate "fragment": changing the symbol / timeframe / height / refresh
#         re-runs only the chart (a few Kite calls) and NOT the full scanner.
#       - 🔄 Refresh dashboard now (button) and 🔄 Refresh chart now (button above the chart).
#       - Chart position: bottom of the page (as before) or TOP of the page.
#     Defaults for these are the constants right below (DEFAULT_SCREEN_MODE, DEFAULT_CHART_POSITION).
# ================================================================
# ================================================================
# V8 — TWO LIVE CHARTS ON ONE PAGE (everything else is exactly as V7)
# ================================================================
#  "📈 View Live Chart" can now show TWO charts at the same time: side by side (default), stacked, or the single chart
#  as before — sidebar -> "🖥 Screen & Chart Stability" -> "Live chart layout".
#   - Each chart has its OWN picker row (page / symbol / typed symbol / timeframe / height / auto-refresh / refresh button)
#     and its OWN fragment + timer: changing the symbol or timeframe of one chart never reruns or changes the other,
#     and neither of them reruns the scanner.
#   - Each chart keeps its OWN indicator settings, 💾 Save and candle layout in the browser (chart 1 keeps the settings
#     you already saved; chart 2 starts fresh and saves separately).
#   - In the two-chart layouts the auto-refresh defaults to 30 s per chart (each chart makes its own Kite calls).
#   - The scanner, alerts, Telegram (off by default) and all tables are untouched. Defaults: DEFAULT_CHART_LAYOUT below.
# ================================================================
# V9 — FOCUS MODE (everything else is exactly as V8): sidebar toggle "🎯 Focus mode (charts only)". The page title and the picker
# rows are tucked into a collapsed "⚙ Chart settings" box above each chart; what stays visible is one slim row per chart —
# a "Type any NSE symbol" box (type, press Enter) and a 🔄 button — and the charts are drawn taller (FOCUS_HEIGHT) and moved
# to the top of the page. Nothing is lost: symbols, timeframes, refresh and saved indicator settings stay as they were.
# Press F11 (browser full screen) and collapse the sidebar (« at its top) to see just the charts.
# V10: in Focus mode the screen is budgeted so the "Type any NSE symbol" row (top) AND the chart's bottom status / timer
# line are both visible without scrolling: the settings box moved BELOW the chart, the caption is hidden, gaps are tighter,
# and the chart height comes from the sidebar slider "Focus chart height" (start value below; lower it if the bottom line
# is still cut off on your screen, raise it on a bigger screen / with browser zoom at 80-90%).
FOCUS_HEIGHT = 580                    # starting chart height (px) in Focus mode
# ================================================================
# V13 — FIX: the "Daily VO %" shown in the HAPPY HAPPY tab (and its Telegram data) was 100x too small (the Google Sheet stores it as a
#       fraction, 4.04 = 404%). It is now calculated in the app from the daily candles + today's live volume with the same
#       calculate_volume_oscillator(1, 20) formula as the rest of the app and the Kite / TradingView "Volume Osc 1 20".
#       Daily candles are now fetched once per stock per DAY (120 days of history, one call each) instead of once per week.
# V12 — the V11 "PWH Break" alert/tab is renamed "HAPPY HAPPY" everywhere (sidebar toggles, dashboard tab, toasts, Telegram,
#       chart page list), and its Telegram message now mirrors the HAPPY SF alert exactly:
#            HAPPY HAPPY: SYMBOL
#            Entry: ₹144.5
#            Chart: Open TV
#       The logic is unchanged: a stock on the Google Sheet's HAPPY SF page whose price is ABOVE its Previous Week High (PWH).
# V11 — HAPPY HAPPY (Previous Week High) ALERT + DASHBOARD TAB (everything else is exactly as V10)
# ================================================================
#  The app reads the Google Sheet's "HAPPY SF" page (the stocks that already passed Change %, Vol M, 15m Donchian,
#  RSI >= 60 and RSI above its EMA34) and checks each one's live price against its PREVIOUS WEEK'S HIGH (PWH).
#   - A stock whose price is ABOVE its PWH is listed in the new dashboard tab "🏔️ HAPPY HAPPY" and, once per stock per day,
#     sent to Telegram in the HAPPY SF layout (V12: title, Entry, Chart). The dashboard tab shows LTP, PWH, % above PWH, Change %, Vol M, Daily VO.
#   - Telegram: the master switch below stays OFF (all other Telegram paths stay off); ONLY the PWH alert has its own
#     sidebar toggle "📨 HAPPY HAPPY Telegram alerts", which is ON by default (PWH_TG_DEFAULT_ON). The scan itself has
#     "🏔 HAPPY HAPPY scan", ON by default (PWH_SCAN_DEFAULT_ON).
#   - PWH comes from the stock's daily candles, fetched once per stock per week (about 3 per second, spread over the first
#     few refreshes) — no extra Kite calls on normal refreshes. The HAPPY SF stocks missing from the scanner sheets get one
#     extra quote call per 100 stocks.
#   - Flood guard: at most PWH_MAX_TG_PER_RUN individual Telegram messages per refresh; any more are sent as ONE combined
#     message (e.g. right after a restart, when many stocks are already above PWH).
#   - Like every alert in this app it only runs when the dashboard refreshes (app open in a browser, auto-refresh not
#     Paused) — use "Every 2 min" or "Every 5 min" for the PWH alerts while keeping the charts calm.
# ================================================================
PWH_SCAN_DEFAULT_ON = True            # V11: "🏔 HAPPY HAPPY scan" toggle starts ON
PWH_TG_DEFAULT_ON = True              # V11: "📨 HAPPY HAPPY Telegram alerts" toggle starts ON (independent of the master switch)
PWH_SHEET = "HAPPY SF"                # Google Sheet page whose stocks are checked against PWH
PWH_ALERT_TYPE = "HAPPY HAPPY"
PWH_EMOJI = "🏔️"
PWH_MAX_EXT_PCT = 0.0                 # 0 = off. e.g. 3.0 = alert only while the price is at most 3% above PWH (not chasing)
PWH_MAX_TG_PER_RUN = 8                # individual Telegram messages per refresh; the rest go in one combined message
PWH_FETCH_PER_RUN = 45                # PWH daily-candle downloads per refresh (about 3 per second)
CHART_LAYOUTS = ["2 side by side", "2 stacked", "1 chart (as before)"]
DEFAULT_CHART_LAYOUT = "2 side by side"
TELEGRAM_DEFAULT_ON = False          # V7: Telegram master switch starts OFF (set True to restore the old behaviour)
SCREEN_MODES = {                      # dashboard auto-refresh choices -> milliseconds (0 = paused)
    "Every 60 s (as before)": 60000,
    "Every 2 min": 120000,
    "Every 5 min": 300000,
    "Paused (stable chart)": 0,
}
DEFAULT_SCREEN_MODE = "Every 60 s (as before)"
CHART_POSITIONS = ["Bottom of page (as before)", "Top of page"]
DEFAULT_CHART_POSITION = "Bottom of page (as before)"

# --- MARKET HOURS AUTO-REFRESH CONTROL ---

now_ist = datetime.now(IST)
current_time = now_ist.time()
market_start = dtime(9, 7)
market_end = dtime(15, 30)
is_weekday = now_ist.weekday() < 5  # Monday to Friday

# V7: the interval comes from the sidebar "Dashboard auto-refresh" choice (value kept from the previous run);
# 0 = paused, so the page (and the chart in it) is not rebuilt every minute.
_dash_interval = SCREEN_MODES.get(st.session_state.get("screen_mode", DEFAULT_SCREEN_MODE), 60000)
if is_weekday and (market_start <= current_time <= market_end) and _dash_interval > 0:
    st_autorefresh(interval=_dash_interval, key=f"omni_scanner_autorefresh_{_dash_interval}")

st.markdown("""
<style>
[data-testid="stDataFrame"] td { text-align: center !important; }
[data-testid="stHeader"] th { text-align: center !important; }
[data-testid="stDataFrame"] a { justify-content: center !important; }
.stDataFrame { margin: 0 auto; }

/* Blue Toggle Switch Styling */
span[aria-checked="true"] {
    background-color: #1E88E5 !important;
}
div[data-testid="stCheckbox"] input:checked + div {
    background-color: #1E88E5 !important;
}
div[class*="st-"] [aria-checked="true"] {
    background-color: #1E88E5 !important;
}

/* Score Tooltip Hover Styling */
.score-tooltip {
    position: relative;
    display: inline-block;
    cursor: pointer;
    font-weight: bold;
    color: #1E88E5;
}
.score-tooltip .tooltip-text {
    visibility: hidden;
    width: 250px;
    background-color: #1E1E1E;
    color: #FFFFFF;
    text-align: left;
    border-radius: 6px;
    padding: 8px;
    position: absolute;
    z-index: 99999;
    bottom: 125%;
    left: 50%;
    margin-left: -125px;
    box-shadow: 0px 4px 10px rgba(0, 0, 0, 0.5);
    font-size: 12px;
    line-height: 1.5;
    border: 1px solid #333;
}
.score-tooltip:hover .tooltip-text {
    visibility: visible;
}

/* Standardized HTML Table Alignment */
.custom-table {
    width: 100%;
    border-collapse: collapse;
    text-align: center;
    font-size: 14px;
}
.custom-table th, .custom-table td {
    padding: 8px 12px;
    border-bottom: 1px solid #333;
    text-align: center;
}
.custom-table a {
    color: #1E88E5;
    text-decoration: none;
    font-weight: bold;
}
</style>
""", unsafe_allow_html=True)

try:
    API_KEY = st.secrets["API_KEY"]
    API_SECRET = st.secrets["API_SECRET"]
    conn = st.connection("gsheets", type=GSheetsConnection)
except Exception as e:
    st.error(f"Setup Error: {e}")
    st.stop()

ACTIVE_TRADES_FILE = "active_trades.json"

# ================================================================
# Telegram/PC alert tier configuration
# ================================================================
# Happy Breakout is the priority tier — it's checked first every cycle —
# and still uses its original 8 conditions (price move, volume multiple +
# minimum volume, 15m Donchian breakout, 15m RSI, Daily VO%, RSI-vs-its-
# own-EMA34). Early Watchlist is checked only if Happy Breakout didn't
# already fire this cycle for that symbol, and its LOGIC mirrors the
# Google Sheet's "PDH Break" page instead of its old Donchian/RSI/VO%-based
# conditions: it fires when today's High trades at or above the previous
# trading day's High, Volume Multiple exceeds PDH_VOL_MULTIPLE_THRESHOLD,
# AND Change % vs PrevClose is >= PRICE_MOVE_PCT_THRESHOLD (1%) — the one
# condition it now shares with Happy Breakout. Nothing else gates it (no
# RSI, no Donchian, no Daily VO%). See is_early_watchlist below. The
# "Early Watchlist" name is unchanged everywhere (toggle, Telegram alerts,
# active-trade dedup, dashboard tab).
#
# NOTE: SL conditions were intentionally removed entirely — exits are now
# handled purely by the two-stage EMA exit engine below, not by price-based
# stop levels.
#
# ----------------------------------------------------------------
# V2 — AVG VOLUME UNIFIED + HAPPY BREAKOUT TAB UNIFIED WITH THE ALERT
# ----------------------------------------------------------------
# 1) Avg Volume is now sourced from ONE place everywhere in this app: the
#    live 20-day daily average (last 20 daily candles, SMA basis, including
#    today's still-forming volume) computed by get_daily_avg_vol_20(). This
#    matches TradingView's own Volume indicator settings (MA Length 20,
#    Volume MA: SMA) and is the same basis the dashboard's "Avg Volume" /
#    "Vol Multiple" columns already displayed correctly. The old, separate
#    22-completed-day average (get_daily_avg_vol(), ttl=86400) has been
#    removed — Volume Breakout, Happy Breakout, and Early Watchlist all now
#    read from the exact same avg_v_20 number, so they can never disagree.
# 2) The "🚀 Happy Breakout" dashboard tab previously used its OWN, looser
#    filter (Vol Multiple >=1.1x, RSI>65, VO>=100%) — independent of the
#    stricter 8-condition Happy Breakout Telegram/PC alert (Vol Multiple
#    >2.5x, Volume >500k, Change %>=1%, 15m Donchian breakout, RSI>70, RSI
#    above its own EMA34, Daily VO%>=100%). That tab now filters on the
#    EXACT SAME boolean used for the alert (is_happy_breakout), so the tab
#    and the alert always show the same set of stocks.
#
# V3 — BB MEDIAN REMOVED, RSI COLUMNS ADDED
# The BB Median (20 SMA shifted +6) logic has been removed from this script
# entirely (calculate_bb_median, get_bb_status and the four "BB Med" table
# columns). The dashboard now shows RSI(14) for 15m / 1H / Day / Week
# instead ("RSI 15m", "RSI 1H", "RSI Day", "RSI Wk").
#
# V4 — GAP-UP OPENING RANGE FILTER (sidebar toggle, ON by default)
# Stocks that OPEN >= GAP_UP_PCT_THRESHOLD (1.5%) above the previous day's
# close are held back from ALL alert tiers until they trade above the
# opening-range high (high of the 9:15 and 9:30 candles = first 30 minutes,
# complete at 9:45). Before 9:45 a gap-up stock never alerts; from 9:45 on it
# alerts only while LTP is above that opening-range high, and then the normal
# trigger conditions decide as usual. Non-gap stocks are NOT affected and can
# alert at any time (9:25, 9:30, ...). Alert dedup flags are only written when
# an alert actually fires, so a blocked stock can still alert later. Nothing
# on the dashboard changes — the gate sits only in front of the alert chain.
#
# V5 — "VIEW LIVE CHART" REPLACED WITH THE SAME CHART AS THE GOOGLE SHEET V51.5
# The old streamlit-lightweight-charts chart (candles + volume + EMA9/21 only)
# is replaced by a full in-page TradingView lightweight-charts build with the
# 13 indicator modules of the Pine script "Happy Trading 1.2" + a lower
# RSI / Volume Oscillator pane, settings panel (show/hide, colour, opacity,
# thickness, style), 💾 Save, Light/Dark, Full-screen, timeframes
# 3m 5m 15m 1H 4H D W M, scanner-list symbol picker (+ any typed NSE symbol),
# and a Volume / Avg Vol / Vol M stats row. Nothing else in the scanner changed.
#
# V6 — HAPPY BREAKOUT 2.0 (new default alert) + OLD THREE ALERTS DEFAULT OFF
# A single new alert tier, "Happy Breakout 2.0" (💎), is now the default,
# priority alert for the dashboard tab AND for PC/Telegram notifications.
# It fires only when ALL 8 conditions are true:
#   (1) Vol Multiple >= 1.1x (live volume / 20-day avg volume)
#   (2) Volume >= 150,000
#   (3) Daily Volume Oscillator (1, 20) >= +100%
#   (4) 15m Donchian (28, offset 6): close >= upper channel
#   (5) Change % vs previous close >= 1%
#   (6) 15m RSI(14) >= 60
#   (7) 15m RSI above its own 34-EMA
# (The 8th item is simply the same-day list below, not a trigger condition.)
# SAME-DAY TRIGGERED STOCKS LIST: a new section at the very bottom of the
# page lists every stock that fired a PC/Telegram entry alert TODAY (IST),
# with trigger time, trigger LTP, current LTP and the % move since trigger.
# It is persisted in todays_triggers.json so an app/PC restart does not lose
# it, and it resets automatically on the next calendar day.
# The three older alerts — Happy Breakout, Early Watchlist and HAPPY SF
# (the "Individual Donchian Alerts" toggle) — are KEPT in the code, with
# their conditions and sidebar toggles UNCHANGED, but their toggles now
# default to OFF so you can switch them on whenever you need them.
# Happy Breakout 2.0 is checked FIRST in the alert chain. The Gap-Up
# Opening Range Filter (V4) still gates every alert tier, including this one.
# Dedup for 2.0 is persistent (active_trades.json flag "alerted_happy2"),
# exactly like the other two tiers, and it feeds the same 9/21-EMA exit engine.
# ----------------------------------------------------------------

# LEGACY (no longer used by is_early_watchlist — kept only for reference/
# history; the Early Watchlist condition now uses PDH_VOL_MULTIPLE_THRESHOLD
# instead). See the "PDH BREAK MIRROR" comment further down.
EARLY_WATCHLIST_VOL_MULTIPLE = 1.1
EARLY_WATCHLIST_MIN_VOLUME = 100_000
EARLY_WATCHLIST_RSI_THRESHOLD = 65

HAPPY_BREAKOUT_VOL_MULTIPLE = 2.5
HAPPY_BREAKOUT_MIN_VOLUME = 500_000
HAPPY_BREAKOUT_RSI_THRESHOLD = 70

DAILY_VO_THRESHOLD = 100.0
PRICE_MOVE_PCT_THRESHOLD = 1.0  # vs PrevClose, matches existing "pct" field; used by Happy Breakout, Early Watchlist and Happy Breakout 2.0

# PDH BREAK MIRROR — same threshold and meaning as the Google Sheet's
# PDH_VOL_MULTIPLE_THRESHOLD (Master Key script, PDH Break section): Volume
# Multiple (today's volume ÷ 20-day avg volume incl. today's live volume)
# must exceed this for the PDH-break condition to be able to fire.
PDH_VOL_MULTIPLE_THRESHOLD = 1.5
# HAPPY SF: Donchian 15m Upper Breakout + Volume Multiple threshold
HAPPY_SF_VOL_MULTIPLE = 1.1

# HAPPY BREAKOUT 2.0 (V6) — the new default alert tier
HB2_VOL_MULTIPLE = 1.1          # Vol Multiple >= this
HB2_MIN_VOLUME = 150_000        # Volume >= this
HB2_RSI_THRESHOLD = 60          # 15m RSI(14) >= this
HB2_VO_THRESHOLD = 100.0        # Daily Volume Oscillator (1,20) >= this (%)

# GAP-UP OPENING RANGE FILTER
GAP_UP_PCT_THRESHOLD = 1.5            # open vs previous close, in %
OPENING_RANGE_START = dtime(9, 15)    # first 15m candle of the session
OPENING_RANGE_END = dtime(9, 45)      # range = candles starting 9:15 and 9:30

EARLY_WATCHLIST_EMOJI = "🚩"
HAPPY_BREAKOUT_EMOJI = "🟢"
HAPPY_BREAKOUT2_EMOJI = "💎"

# --- BOOK PROFIT (optional, toggle OFF by default) ---
BOOK_PROFIT_RSI_THRESHOLD = 90.0   # 15m RSI >= this -> "BOOK PROFIT" alert
BOOK_PROFIT_EMOJI = "💰"

# --- PERSISTENT ACTIVE TRADES STORAGE UTILS ---
# active_trades.json is the single source of truth for both (a) exit
# monitoring and (b) alert dedup. Each entry carries "alerted_early",
# "alerted_happy" and (V6) "alerted_happy2" flags: a given tier only fires
# once per lifecycle (from first trigger until Final Exit removes the entry
# entirely). Because this lives on disk, a PC/app restart does NOT cause
# duplicate alerts for a still-ongoing signal — only a genuine Final Exit,
# followed by conditions becoming true again, allows a fresh alert.

def load_active_trades():
    if "active_trades" not in st.session_state:
        if os.path.exists(ACTIVE_TRADES_FILE):
            try:
                with open(ACTIVE_TRADES_FILE, "r") as f:
                    st.session_state["active_trades"] = json.load(f)
            except Exception:
                st.session_state["active_trades"] = {}
        else:
            st.session_state["active_trades"] = {}
    return st.session_state["active_trades"]

def save_active_trades(trades):
    st.session_state["active_trades"] = trades
    try:
        with open(ACTIVE_TRADES_FILE, "w") as f:
            json.dump(trades, f, indent=4)
    except Exception:
        pass

# --- V6: SAME-DAY TRIGGERED STOCKS LOG ---
# Every PC/Telegram entry alert (any tier) is also appended here, once per
# symbol + alert type per calendar day (IST). Persisted to disk so a restart
# doesn't lose today's list; automatically starts empty on a new day.
TODAY_TRIGGERS_FILE = "todays_triggers.json"

def _write_todays_triggers(data):
    try:
        with open(TODAY_TRIGGERS_FILE, "w") as f:
            json.dump(data, f, indent=4)
    except Exception:
        pass

def load_todays_triggers():
    today_key = datetime.now(IST).strftime("%Y-%m-%d")
    data = st.session_state.get("todays_triggers")
    if data is None:
        data = {}
        if os.path.exists(TODAY_TRIGGERS_FILE):
            try:
                with open(TODAY_TRIGGERS_FILE, "r") as f:
                    data = json.load(f)
            except Exception:
                data = {}
    if not isinstance(data, dict) or data.get("date") != today_key:
        data = {"date": today_key, "entries": []}
        _write_todays_triggers(data)
    st.session_state["todays_triggers"] = data
    return data

def log_todays_trigger(symbol, alert_type, score, ltp, chart_url=""):
    data = load_todays_triggers()
    for e in data["entries"]:
        if e.get("Symbol") == symbol and e.get("Type") == alert_type:
            return  # already logged today
    data["entries"].append({
        "Symbol": symbol,
        "Type": alert_type,
        "Score": score,
        "Time": datetime.now(IST).strftime("%H:%M:%S"),
        "Trigger LTP": float(ltp),
        "Chart": chart_url
    })
    st.session_state["todays_triggers"] = data
    _write_todays_triggers(data)

# --- TECHNICAL HELPERS: RSI, EMA & VOLUME OSCILLATOR ---

def calculate_rsi_and_ema(series, period=14, ema_period=34):
    if len(series) < period + 1:
        return 50.0, 50.0

    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)

    # Wilder's Exponential Smoothing (RMA) - Matches Kite / TradingView exactly
    alpha = 1.0 / period
    avg_gain = gain.ewm(alpha=alpha, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=alpha, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, float('nan'))
    rsi_series = 100.0 - (100.0 / (1.0 + rs))
    rsi_series = rsi_series.fillna(50.0)

    if len(rsi_series) < ema_period:
        last_rsi = float(rsi_series.iloc[-1])
        return last_rsi, last_rsi

    rsi_ema_series = rsi_series.ewm(span=ema_period, adjust=False).mean()
    return float(rsi_series.iloc[-1]), float(rsi_ema_series.iloc[-1])

# Latest RSI(14) for the dashboard's "RSI 15m / 1H / Day / Wk" columns.
# Returns NaN (shown as "N/A" in the rich table, blank in the native table)
# when the timeframe's DataFrame is missing or too short to compute RSI.
def get_latest_rsi(df, period=14):
    if df is None or df.empty or 'close' not in df.columns or len(df) < period + 1:
        return float('nan')
    try:
        rsi_val, _ = calculate_rsi_and_ema(df['close'], period=period)
        return round(float(rsi_val), 2)
    except Exception:
        return float('nan')

# --- TRADINGVIEW VOLUME OSCILLATOR (Shortlen = 1, Longlen = 20) ---

def calculate_volume_oscillator(df, short_len=1, long_len=20):
    if df is None or len(df) < long_len:
        return 0.0

    vol_series = df['volume'].astype(float)
    short_ema = vol_series.ewm(span=short_len, adjust=False).mean()
    long_ema = vol_series.ewm(span=long_len, adjust=False).mean()

    last_short = short_ema.iloc[-1]
    last_long = long_ema.iloc[-1]

    if last_long == 0:
        return 0.0

    vo = ((last_short - last_long) / last_long) * 100.0
    return round(float(vo), 2)

# --- VOLUME DISPLAY FORMATTING ---

def format_volume_short(value):
    try:
        value = float(value)

        # Hide invalid/missing average-volume sentinel
        if value >= 999_999_999:
            return "N/A"

        if value >= 1_000_000:
            return f"{value / 1_000_000:.1f} M"
        elif value >= 1_000:
            return f"{value / 1_000:.1f} K"
        return f"{value:,.0f}"
    except (ValueError, TypeError):
        return "N/A"

def format_volume_multiple(value):
    try:
        value = float(value)
        if value > 0:
            if value >= 2.5:
                return f"{value:.1f}x 🟢"
            return f"{value:.1f}x"
        return "N/A"
    except (ValueError, TypeError):
        return "N/A"

@st.cache_data(ttl=300, show_spinner=False)
def fetch_multi_timeframe_candles(access_token, api_key, instrument_token):
    try:
        kite_inst = KiteConnect(api_key=api_key)
        kite_inst.set_access_token(access_token)
        now = datetime.now(IST)

        def fetch_tf(interval, days):
            try:
                return kite_inst.historical_data(instrument_token, now - timedelta(days=days), now, interval)
            except Exception:
                return []

        with ThreadPoolExecutor(max_workers=4) as executor:
            f_15m = executor.submit(fetch_tf, "15minute", 30)
            f_1h = executor.submit(fetch_tf, "60minute", 90)
            f_day = executor.submit(fetch_tf, "day", 1000)
            f_week = executor.submit(fetch_tf, "week", 750)

            hist_15m = f_15m.result()
            hist_1h = f_1h.result()
            hist_day = f_day.result()
            hist_week = f_week.result()

        return (
            pd.DataFrame(hist_15m) if hist_15m else None,
            pd.DataFrame(hist_1h) if hist_1h else None,
            pd.DataFrame(hist_day) if hist_day else None,
            pd.DataFrame(hist_week) if hist_week else None
        )
    except Exception:
        return None, None, None, None

def calculate_5star_score(df_15m, df_1h, df_day, df_week, vol_osc_pct=None, vol_multiple=None):
    # This still only feeds the "Full Market Overview" dashboard table's
    # Score column/tooltip. It is NOT used by the Telegram/PC alert logic
    # below, which computes its own conditions independently.
    c1, c2, c3, c4, c5 = False, False, False, False, False
    rsi_15m_val, rsi_1h_val, rsi_day_val, rsi_wk_val = 0.0, 0.0, 0.0, 0.0

    # Star 1: 15m RVOL >= 2.5x SMA(20)
    if df_15m is not None and len(df_15m) >= 20:
        curr_vol = df_15m['volume'].iloc[-1]
        vol_sma20 = df_15m['volume'].rolling(window=20).mean().iloc[-1]
        if vol_sma20 > 0 and (curr_vol >= 2.5 * vol_sma20):
            c1 = True

    # Star 2: 15m RSI between 70 and 80 OR RSI > EMA(34)
    if df_15m is not None and len(df_15m) >= 34:
        rsi_15m_val, ema_15m = calculate_rsi_and_ema(df_15m['close'])
        if (70 < rsi_15m_val < 80) or rsi_15m_val > ema_15m:
            c2 = True

    # Star 3: 1h RSI >= 70 OR RSI > EMA(34)
    if df_1h is not None and len(df_1h) >= 34:
        rsi_1h_val, ema_1h = calculate_rsi_and_ema(df_1h['close'])
        if rsi_1h_val >= 70 or rsi_1h_val > ema_1h:
            c3 = True

    # Star 4: Daily RSI >= 50 OR RSI > EMA(34)
    if df_day is not None and len(df_day) >= 34:
        rsi_day_val, ema_day = calculate_rsi_and_ema(df_day['close'])
        if rsi_day_val >= 50 or rsi_day_val > ema_day:
            c4 = True

    # Star 5: Weekly RSI >= 50 OR RSI > EMA(34)
    if df_week is not None and len(df_week) >= 34:
        rsi_wk_val, ema_wk = calculate_rsi_and_ema(df_week['close'])
        if rsi_wk_val >= 50 or rsi_wk_val > ema_wk:
            c5 = True

    score_num = sum([c1, c2, c3, c4, c5])
    score_plain = f"{score_num}/5"

    # Daily Volume Oscillator with Green Dot threshold (>= 100%)
    if vol_osc_pct is not None and pd.notna(vol_osc_pct):
        vo_str = f"+{vol_osc_pct:.2f}%" if vol_osc_pct >= 0 else f"{vol_osc_pct:.2f}%"
        if vol_osc_pct >= 100.0:
            vo_str += " 🟢"
    else:
        vo_str = "N/A"

    vol_multiple_str = format_volume_multiple(vol_multiple)

    mark_1 = "✅" if c1 else "❌"
    mark_2 = f" ({rsi_15m_val:.2f}) ✅" if c2 else f" ({rsi_15m_val:.2f}) ❌"
    mark_3 = f" ({rsi_1h_val:.2f}) ✅" if c3 else f" ({rsi_1h_val:.2f}) ❌"
    mark_4 = f" ({rsi_day_val:.2f}) ✅" if c4 else f" ({rsi_day_val:.2f}) ❌"
    mark_5 = f" ({rsi_wk_val:.2f}) ✅" if c5 else f" ({rsi_wk_val:.2f}) ❌"

    html_tooltip = (
        f'<div class="score-tooltip">{score_num}/5'
        f'<span class="tooltip-text"><b>5-Star Checklist Breakdown</b><hr style="margin:4px 0;">'
        f'Vol Spike (2.5x): {mark_1}<br>'
        f'RSI 15m: {mark_2}<br>'
        f'RSI 1h: {mark_3}<br>'
        f'RSI Daily: {mark_4}<br>'
        f'RSI Weekly: {mark_5}<br>'
        f'Vol Multiple: {vol_multiple_str}<br>'
        f'Daily VO: {vo_str}'
        f'</span></div>'
    )

    return score_plain, html_tooltip, rsi_15m_val

# --- 2. PC & TELEGRAM NOTIFICATION ENGINE ---

def send_telegram_raw(message, allow_pwh=False):
    # V7: master switch (sidebar "📨 Telegram notifications"), OFF by default. Every Telegram message of this app
    # (entry, exit, book-profit) goes through this one function, so nothing is sent while the switch is off.
    # V11: HAPPY HAPPY messages pass allow_pwh=True and are controlled ONLY by their own toggle "📨 HAPPY HAPPY Telegram alerts".
    if allow_pwh:
        if not st.session_state.get("pwh_tg_enabled", PWH_TG_DEFAULT_ON):
            return
    elif not st.session_state.get("tg_enabled", TELEGRAM_DEFAULT_ON):
        return
    try:
        bot_token = st.secrets["TELEGRAM_BOT_TOKEN"]
        chat_id = st.secrets["TELEGRAM_CHAT_ID"]
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
        requests.post(url, data=payload, timeout=5)
    except Exception:
        pass

def send_telegram_alert(symbol, alert_type, ltp, score_emoji, chart_url=""):
    """
    Message format: Score line is the tier emoji (💎 Happy Breakout 2.0 /
    🟢 Happy Breakout / 🚩 Early Watchlist) or the legacy numeric score for
    the untouched Volume/Donchian toggles. No SL lines — SL conditions were
    removed entirely; exits are handled purely by the EMA exit engine.
    """
    chart_link = f'<a href="{chart_url}">Open TV \u2197</a>' if chart_url else ""
    message = (
        f"<b>{alert_type.upper()}: {symbol}</b>\n"
        f"Score: {score_emoji}\n"
        f"Entry: \u20b9{ltp}\n"
        f"Chart: {chart_link}"
    )
    send_telegram_raw(message)

def send_telegram_exit(symbol, exit_type, ltp, chart_url=""):
    chart_link = f'<a href="{chart_url}">Open TV \u2197</a>' if chart_url else ""
    message = (
        f"<b>{exit_type}: {symbol}</b>\n"
        f"LTP: \u20b9{ltp}\n"
        f"Chart: {chart_link}"
    )
    send_telegram_raw(message)

def trigger_alert(symbol, alert_type, ltp, score_emoji, chart_url=""):
    notification_js = f"""
    <script>
    if (Notification.permission === "granted") {{
        const n = new Notification("{alert_type}: {symbol} ({score_emoji})", {{
            body: "Price: {ltp}",
            icon: "https://kite.zerodha.com/static/images/kite-logo.svg"
        }});
        new Audio('https://media.geeksforgeeks.org/wp-content/uploads/20190531135120/beep.mp3').play();
        setTimeout(() => n.close(), 5000);
    }}
    </script>
    """
    components.html(notification_js, height=0)
    st.toast(f"{alert_type}: {symbol} ({score_emoji})", icon="🚀")

    send_telegram_alert(symbol, alert_type, ltp, score_emoji, chart_url=chart_url)

# --- BOOK PROFIT NOTIFICATIONS (PC + Telegram) ---

def send_telegram_book_profit(symbol, ltp, chart_url=""):
    chart_link = f'<a href="{chart_url}">Open TV \u2197\ufe0f</a>' if chart_url else ""
    message = (
        f"<b>{BOOK_PROFIT_EMOJI} BOOK PROFIT: {symbol}</b>\n"
        f"Exit: \u20b9{ltp}\n"
        f"Chart: {chart_link}"
    )
    send_telegram_raw(message)

def trigger_book_profit(symbol, ltp, chart_url=""):
    notification_js = f"""
    <script>
    if (Notification.permission === "granted") {{
        const n = new Notification("{BOOK_PROFIT_EMOJI} BOOK PROFIT: {symbol}", {{
            body: "Exit: {ltp}",
            icon: "https://kite.zerodha.com/static/images/kite-logo.svg"
        }});
        new Audio('https://media.geeksforgeeks.org/wp-content/uploads/20190531135120/beep.mp3').play();
        setTimeout(() => n.close(), 5000);
    }}
    </script>
    """
    components.html(notification_js, height=0)
    st.toast(f"BOOK PROFIT: {symbol} (₹{ltp})", icon="💰")
    send_telegram_book_profit(symbol, ltp, chart_url=chart_url)

# --- 3. SESSION STATE ---

if 'kite' not in st.session_state:
    st.session_state.kite = KiteConnect(api_key=API_KEY)
if 'alerts_history' not in st.session_state:
    st.session_state.alerts_history = []

TOKEN_FILE = "access_token.txt"
if 'access_token' not in st.session_state and os.path.exists(TOKEN_FILE):
    try:
        with open(TOKEN_FILE, "r") as f:
            saved_token = f.read().strip()
        st.session_state.kite.set_access_token(saved_token)
        st.session_state.access_token = saved_token
    except Exception:
        pass

# --- 4. DONCHIAN CHANNEL & CACHED HISTORICAL DATA ---

def get_donchian_status(df, length=28, offset=6):
    if df is None or len(df) < (length + offset):
        return "N/A", False

    upper_channel = df['high'].rolling(window=length).max().shift(offset)
    curr_close = df['close'].iloc[-1]
    curr_upper = upper_channel.iloc[-1]

    if pd.isna(curr_upper):
        return "N/A", False

    is_breakout = curr_close >= curr_upper
    status_str = "🚀 UPPER BREAKOUT" if is_breakout else "Below"
    return status_str, is_breakout

# ================================================================
# PREVIOUS DAY HIGH — mirrors the Google Sheet's PDH Break scan
# (fetchPreviousDayHigh_ / getCachedPreviousDayHigh_ in the Apps Script).
# ================================================================
# Returns the High of the most recent COMPLETED trading day (i.e.
# "yesterday's" High), reusing the same daily candles (df_day) already
# downloaded for Daily VO % — no extra API call needed. Skips today's
# still-forming candle the same way the Apps Script does (filters out any
# candle whose date matches today_key before taking the last remaining
# row's High). Returns 0.0 if no completed day is available yet, exactly
# like the Sheet leaves a symbol un-triggered until its PDH is known.
def get_previous_day_high(df_day, today_key):
    if df_day is None or df_day.empty:
        return 0.0
    try:
        dates = df_day['date'].apply(
            lambda d: (d if isinstance(d, str) else d.strftime('%Y-%m-%d'))[:10]
        )
        completed = df_day[dates != today_key]
        if completed.empty:
            return 0.0
        return float(completed['high'].iloc[-1])
    except Exception:
        return 0.0

# ================================================================
# OPENING RANGE HIGH (9:15-9:45) — for the Gap-Up Opening Range Filter.
# ================================================================
# High of today's 15m candles that START between 9:15 and 9:45 (i.e. the
# 9:15 and 9:30 candles). Returns 0.0 ("unknown") unless today's data already
# contains a candle starting at/after 9:45 — that proves the 9:30 candle is
# complete, so a cached (up to 5 min old) DataFrame fetched mid-way through
# the 9:30 candle can't produce an understated range high. Unknown = the gap
# stock simply stays blocked until fresh data arrives.
def get_opening_range_high(df_15m, today_key):
    if df_15m is None or df_15m.empty or 'date' not in df_15m.columns:
        return 0.0
    try:
        range_highs = []
        range_closed = False
        for d, h in zip(df_15m['date'], df_15m['high']):
            if isinstance(d, str):
                d = pd.to_datetime(d)
            if d.tzinfo is not None:
                d = d.astimezone(IST)
            if d.strftime('%Y-%m-%d') != today_key:
                continue
            t = d.time()
            if OPENING_RANGE_START <= t < OPENING_RANGE_END:
                range_highs.append(float(h))
            elif t >= OPENING_RANGE_END:
                range_closed = True
        if range_highs and range_closed:
            return max(range_highs)
        return 0.0
    except Exception:
        return 0.0

@st.cache_data(ttl=300, show_spinner=False)
def fetch_15m_candles(access_token, api_key, instrument_token):
    try:
        kite_inst = KiteConnect(api_key=api_key)
        kite_inst.set_access_token(access_token)
        now = datetime.now(IST)
        hist = kite_inst.historical_data(instrument_token, now - timedelta(days=10), now, "15minute")
        return pd.DataFrame(hist)
    except Exception:
        return None

# ================================================================
# Resolve the last CLOSED 15-min candle
# ================================================================
# Kite's historical_data(..., to=now) includes the currently-forming
# candle when fetched mid-bar. Reading iloc[-1] directly for an exit
# condition therefore treats an intrabar dip/touch as if the candle had
# already closed below the EMA. This resolves the index of the most recent
# candle whose close time has actually passed.
def get_last_closed_candle_index(df, interval_minutes=15):
    if df is None or df.empty:
        return None

    now = datetime.now(IST)
    last_idx = len(df) - 1
    last_candle_time = df['date'].iloc[last_idx]

    if isinstance(last_candle_time, str):
        last_candle_time = pd.to_datetime(last_candle_time)
    if last_candle_time.tzinfo is None:
        last_candle_time = IST.localize(last_candle_time)

    candle_close_time = last_candle_time + timedelta(minutes=interval_minutes)

    if candle_close_time <= now:
        return last_idx
    # Last row is still forming — fall back to the previous (closed) row.
    return last_idx - 1 if last_idx - 1 >= 0 else None

# ================================================================
# V2: LIVE 20-PERIOD DAILY AVERAGE VOLUME — the ONLY average-volume source
# used anywhere in this app (19 completed days + today's live volume).
# This is a simple 20-period SMA of daily volume, matching TradingView's
# own Volume indicator settings (MA Length: 20, Volume MA: SMA). Every
# volume-based condition in this app — Vol Multiple, Volume Breakout,
# Happy Breakout, Early Watchlist, Happy Breakout 2.0 — reads from this
# single function.
# ================================================================

@st.cache_data(ttl=60, show_spinner=False)
def get_daily_avg_vol_20(access_token, api_key, symbols):
    kite_inst = KiteConnect(api_key=api_key)
    kite_inst.set_access_token(access_token)
    avg_vol_map = {}

    to_date = datetime.now(IST).date()
    from_date = to_date - timedelta(days=45)

    def process_symbol(s, q):
        try:
            if q and 'instrument_token' in q:
                hist = kite_inst.historical_data(
                    q['instrument_token'],
                    from_date,
                    to_date,
                    "day"
                )

                if hist and len(hist) > 0:
                    recent_hist = hist[-20:]
                    vols = [
                        day['volume']
                        for day in recent_hist
                        if 'volume' in day and day['volume'] is not None
                    ]

                    if len(vols) >= 20:
                        return s, sum(vols) / 20

                    if vols:
                        return s, sum(vols) / len(vols)

            if q and q.get('average_quantity', 0) > 0:
                return s, float(q['average_quantity'])

            return s, 999999999

        except Exception:
            if q and q.get('average_quantity', 0) > 0:
                return s, float(q['average_quantity'])
            return s, 999999999

    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i+100]

        try:
            quotes = kite_inst.quote(chunk)

            with ThreadPoolExecutor(max_workers=4) as executor:
                futures = [
                    executor.submit(process_symbol, s, quotes.get(s))
                    for s in chunk
                ]

                for f in futures:
                    sym, vol_val = f.result()
                    avg_vol_map[sym] = vol_val

        except Exception:
            pass

    return avg_vol_map

# --- V11: PWH (PREVIOUS WEEK HIGH) BREAK ---

def _prev_week_high_from_candles(hist, today_date):
    """High of the last COMPLETED calendar week (Mon-Sun) before today's week, from daily candles."""
    monday = today_date - timedelta(days=today_date.weekday())
    weekly = {}
    for c in hist or []:
        d = c.get("date")
        d = d.date() if hasattr(d, "date") else d
        if d is None or d >= monday:
            continue
        h = float(c.get("high") or 0)
        key = d.isocalendar()[:2]
        weekly[key] = max(weekly.get(key, 0.0), h)
    return weekly[max(weekly)] if weekly else 0.0

def _fetch_pwh_one(kite_inst, token):
    """One historical call (about 120 days of daily candles) -> {"v": previous-week high, "vols": completed-day volumes}.
    V13: the completed-day volumes feed the Daily VO (1,20) calculation (same EMA formula as the dashboard and the Kite chart)."""
    try:
        today = datetime.now(IST).date()
        hist = kite_inst.historical_data(token, today - timedelta(days=120), today, "day")
        v = _prev_week_high_from_candles(hist, today)
        vols = []
        for c in hist or []:
            d = c.get("date")
            d = d.date() if hasattr(d, "date") else d
            if d is not None and d < today and c.get("volume") is not None:
                vols.append(float(c["volume"]))
        time.sleep(1.0)            # three workers x one call per second = about 3 historical calls per second (Kite limit)
        return {"v": v if v > 0 else 0.0, "vols": vols}
    except Exception:
        time.sleep(1.0)
        return {"v": 0.0, "vols": []}

def get_pwh_map(access_token, api_key, token_by_sym):
    """({symbol: PWH}, {symbol: completed-day volumes}). Kept in session_state for the day (V13: per day, because the
    volume history changes daily); only symbols not fetched yet (or failed more than 10 minutes ago) are downloaded,
    at most PWH_FETCH_PER_RUN per refresh."""
    day_key = datetime.now(IST).date().isoformat()
    if st.session_state.get("pwh_week") != day_key:
        st.session_state["pwh_week"] = day_key
        st.session_state["pwh_cache"] = {}
    cache = st.session_state["pwh_cache"]
    now_ts = time.time()
    need = [s for s in token_by_sym
            if s not in cache or (cache[s]["v"] <= 0 and now_ts - cache[s]["ts"] > 600)][:PWH_FETCH_PER_RUN]
    if need:
        k = KiteConnect(api_key=api_key)
        k.set_access_token(access_token)
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = {s: ex.submit(_fetch_pwh_one, k, token_by_sym[s]) for s in need}
            for s, f in futs.items():
                try:
                    r = f.result()
                    cache[s] = {"v": float(r["v"]), "vols": r["vols"], "ts": time.time()}
                except Exception:
                    cache[s] = {"v": 0.0, "vols": [], "ts": time.time()}
    ok = [s for s in token_by_sym if s in cache and cache[s]["v"] > 0]
    return {s: cache[s]["v"] for s in ok}, {s: cache[s].get("vols", []) for s in ok}

def _clean_sheet_symbol(raw):
    t = str(raw).strip()
    if '=' in t:
        t = t.split('"')[1] if '"' in t else t
    t = t.replace('=', '').replace('"', '').strip().upper()
    return t if t and t not in ('NAN', 'SYMBOL', 'INDEX') else ""

def _tg_price(x):
    """144.50 -> '144.5', 1636.80 -> '1636.8', 100.00 -> '100' (the same look as the HAPPY SF alert)."""
    return f"{float(x):.2f}".rstrip("0").rstrip(".")

def trigger_pwh_alert(symbol, ltp, pwh, above_pct, chg, volm, vo, chart_url="", send_tg=True):
    """Toast + browser notification (+ Telegram when send_tg and the PWH toggle is on)."""
    notification_js = f"""
    <script>
    if (Notification.permission === "granted") {{
        const n = new Notification("HAPPY HAPPY: {symbol}", {{
            body: "Price: {ltp}  (+{above_pct:.2f}% above PWH {pwh})",
            icon: "https://kite.zerodha.com/static/images/kite-logo.svg"
        }});
        setTimeout(() => n.close(), 5000);
    }}
    </script>
    """
    components.html(notification_js, height=0)
    st.toast(f"HAPPY HAPPY: {symbol} (+{above_pct:.2f}% above PWH)", icon="🏔️")
    if send_tg:
        # V12: same three-line layout as the HAPPY SF alert:  HAPPY HAPPY: SYMBOL / Entry: price / Chart: Open TV
        chart_link = f'<a href="{chart_url}">Open TV</a>' if chart_url else ""
        message = (
            f"{PWH_ALERT_TYPE}: {symbol}\n"
            f"Entry: \u20b9{_tg_price(ltp)}\n"
            f"Chart: {chart_link}"
        )
        send_telegram_raw(message, allow_pwh=True)

# --- 5. MARKET HOURS UTILITY ---

def is_market_open():
    now = datetime.now(IST)
    if now.weekday() >= 5:
        return False
    market_start = dtime(9, 7)
    market_end = dtime(15, 30)
    return market_start <= now.time() <= market_end

# ================================================================
# Two-stage EMA-only exit engine (no SL, no forced end-of-day close)
# ================================================================
# Exit 1: 15m close crosses BELOW a buffered 9-EMA line (on the last CLOSED
#         candle) — see ATR_EXIT1_MULTIPLIER below. Fires once, sends a
#         Telegram alert, but the symbol STAYS in active_trades — still
#         being watched for Final Exit.
# Final Exit: 15m close is below its plain 21-EMA (on the last CLOSED
#         candle) — UNCHANGED, no buffer. Fires once, sends a Telegram
#         alert, and REMOVES the symbol from active_trades entirely — this
#         is what frees it to fire a brand new Happy Breakout 2.0 / Happy
#         Breakout / Early Watchlist alert later if conditions become true
#         again.
# There is no forced 15:15 end-of-day close: since the 15-min candle
# series is a continuous multi-day rolling window, these two conditions
# simply keep watching the same position into the next trading session.
#
# ATR CONFIRMATION BUFFER ON EXIT 1 (new): a bare EMA9 touch/cross on a
# 15-min candle is noisy — normal EMA-hugging chop can trip it constantly,
# especially now that Early Watchlist (PDH Break mirror) adds more symbols
# to active_trades than before. Instead of firing the instant the close
# dips under EMA9, Exit 1 now requires the close to clear EMA9 by at least
# ATR_EXIT1_MULTIPLIER × the 15m ATR(14) (Wilder-smoothed, same smoothing
# convention as calculate_rsi_and_ema's avg_gain/avg_loss elsewhere in this
# file) before it counts as a real break, not just noise. ATR scales the
# buffer to each symbol's own recent volatility (a calm large-cap and a
# choppy small-cap get proportionally different buffers) rather than using
# one flat % for every symbol. The crossover framing is preserved — Exit 1
# still fires on the transition from "at/above the buffered line" to
# "below the buffered line" between the previous and current closed
# candle, it just uses the buffered line instead of the raw EMA9. Final
# Exit is intentionally left untouched (plain 21-EMA, no buffer) — it's
# already the slower/smoother of the two and is meant to mean "the
# position is done".
#
# Both alert stages can now be toggled independently from the sidebar
# (notify_exit1 / notify_final_exit): turning a toggle off pauses that
# stage's evaluation (no alert, no state change) without touching the
# other stage or any other logic in this file.
ATR_EXIT1_MULTIPLIER = 0.4  # k in "close must clear EMA9 by k × ATR14" — tune here if needed


def calculate_atr_series(df, period=14):
    """
    Wilder-smoothed Average True Range (alpha = 1/period), matching the same
    smoothing convention already used by calculate_rsi_and_ema's avg_gain /
    avg_loss elsewhere in this file. Returns the FULL series (not just the
    latest value) so callers can index it at the same "last CLOSED candle"
    position used for EMA9/EMA21 (see get_last_closed_candle_index) — never
    the still-forming candle. Returns None if there isn't enough data yet.
    """
    if df is None or len(df) < period + 1:
        return None

    high = df['high']
    low = df['low']
    prev_close = df['close'].shift(1)

    true_range = pd.concat([
        (high - low),
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)

    return true_range.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def process_active_trade_exits(kite_inst, access_token, api_key, notify_exit1=True, notify_final_exit=True):
    # Both exit alert stages off: skip entirely, no point fetching candles
    # for a check that won't alert either way.
    if not notify_exit1 and not notify_final_exit:
        return

    active_trades = load_active_trades()
    if not active_trades:
        return

    updated = False
    for sym, data in list(active_trades.items()):
        inst_token = data.get("instrument_token")
        if not inst_token:
            continue

        df_15m = fetch_15m_candles(access_token, api_key, inst_token)
        if df_15m is None or len(df_15m) < 25:
            continue

        df_15m['ema9'] = df_15m['close'].ewm(span=9, adjust=False).mean()
        df_15m['ema21'] = df_15m['close'].ewm(span=21, adjust=False).mean()
        atr_series = calculate_atr_series(df_15m, period=14)  # reuses df_15m — zero extra API calls

        closed_idx = get_last_closed_candle_index(df_15m, interval_minutes=15)
        if closed_idx is None or closed_idx < 1:
            continue

        last_close = df_15m['close'].iloc[closed_idx]
        last_ema9 = df_15m['ema9'].iloc[closed_idx]
        last_ema21 = df_15m['ema21'].iloc[closed_idx]

        prev_close = df_15m['close'].iloc[closed_idx - 1]
        prev_ema9 = df_15m['ema9'].iloc[closed_idx - 1]

        # ATR at the same closed-candle positions as the EMA reads above —
        # 0.0 (no buffer) if ATR isn't available yet (insufficient history).
        atr_now = 0.0
        atr_prev = 0.0
        if atr_series is not None:
            if closed_idx < len(atr_series) and pd.notna(atr_series.iloc[closed_idx]):
                atr_now = float(atr_series.iloc[closed_idx])
            if (closed_idx - 1) < len(atr_series) and pd.notna(atr_series.iloc[closed_idx - 1]):
                atr_prev = float(atr_series.iloc[closed_idx - 1])

        exit1_line_now = last_ema9 - (ATR_EXIT1_MULTIPLIER * atr_now)
        exit1_line_prev = prev_ema9 - (ATR_EXIT1_MULTIPLIER * atr_prev)

        tv_url = f"https://www.tradingview.com/chart/?symbol=NSE:{sym}"

        # EXIT 1: crossover below the ATR-buffered 9-EMA line — warning
        # stage, stays active. Gated by the sidebar toggle.
        if notify_exit1 and not data.get("exit1_triggered", False):
            if (prev_close >= exit1_line_prev) and (last_close < exit1_line_now):
                send_telegram_exit(sym, "EXIT 1", round(last_close, 2), chart_url=tv_url)
                data["exit1_triggered"] = True
                updated = True

        # FINAL EXIT: close below the plain 21-EMA (unchanged, no ATR
        # buffer) — removes the position entirely. Gated by its own toggle.
        if notify_final_exit and not data.get("final_exit_triggered", False):
            if last_close < last_ema21:
                send_telegram_exit(sym, "FINAL EXIT", round(last_close, 2), chart_url=tv_url)
                del active_trades[sym]
                updated = True

    if updated:
        save_active_trades(active_trades)


# ================================================================
# BOOK PROFIT engine (optional, sidebar toggle — OFF by default)
# ================================================================
# For every symbol in Active Managed Trades, if the 15m RSI is >=
# BOOK_PROFIT_RSI_THRESHOLD, send a one-time "BOOK PROFIT" PC + Telegram
# alert. Fires once per trade lifecycle (flag stored in active_trades.json).
# Does NOT remove the trade and does NOT touch Exit 1 / Final Exit logic.
def process_book_profit_alerts(access_token, api_key, full_quotes):
    active_trades = load_active_trades()
    if not active_trades:
        return

    updated = False
    for sym, data in list(active_trades.items()):
        if data.get("book_profit_triggered", False):
            continue

        inst_token = data.get("instrument_token")
        if not inst_token:
            continue

        df_15m = fetch_15m_candles(access_token, api_key, inst_token)
        if df_15m is None or len(df_15m) < 15:
            continue

        rsi_val, _ = calculate_rsi_and_ema(df_15m['close'])
        if rsi_val >= BOOK_PROFIT_RSI_THRESHOLD:
            q = full_quotes.get(f"NSE:{sym}")
            ltp = q['last_price'] if q else float(df_15m['close'].iloc[-1])
            tv_url = f"https://www.tradingview.com/chart/?symbol=NSE:{sym}"

            trigger_book_profit(sym, ltp, chart_url=tv_url)
            st.session_state.alerts_history.append({
                "Symbol": sym,
                "Type": "Book Profit",
                "Score": BOOK_PROFIT_EMOJI,
                "Time": datetime.now(IST).strftime("%H:%M:%S"),
                "LTP": ltp,
                "Chart": tv_url
            })

            data["book_profit_triggered"] = True
            updated = True

    if updated:
        save_active_trades(active_trades)

# ================================================================
# LIVE INTERACTIVE CHART — "View Live Chart"  (V5 — same chart as the Google Sheet V51.5)
# ================================================================

LIVE_CHART_TIMEFRAMES = {
    "3m": ("3minute", 20),
    "5m": ("5minute", 30),
    "15m": ("15minute", 60),
    "1H": ("60minute", 150),
    "4H": ("60minute", 300),   # built from 60-minute candles
    "D": ("day", 800),
    "W": ("day", 1500),        # built from daily candles
    "M": ("day", 1900),        # built from daily candles
}
LIVE_CHART_HTF_DAYS = 800          # daily history used for previous day / week / month levels
LIVE_CHART_REFRESH_OPTIONS = [0, 10, 15, 30, 60]   # seconds, 0 = off
IST_OFFSET_SECONDS = 19800         # lightweight-charts draws UTC; shift so the axis shows IST


def _live_chart_time(d, daily):
    if isinstance(d, str):
        d = pd.to_datetime(d)
    if daily:
        return d.strftime("%Y-%m-%d")
    if d.tzinfo is None:
        d = IST.localize(d)
    return int(d.timestamp()) + IST_OFFSET_SECONDS


def _live_chart_rows(hist, daily):
    rows = []
    for r in hist:
        rows.append([
            _live_chart_time(r["date"], daily),
            float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
            float(r.get("volume", 0) or 0),
        ])
    return rows


def fetch_live_chart_candles(kite_inst, instrument_token, interval, days):
    # Intentionally NOT cached so every call returns the live, still-forming candle.
    now = datetime.now(IST)
    try:
        hist = kite_inst.historical_data(instrument_token, now - timedelta(days=days), now, interval)
    except Exception as e:
        st.error(f"Chart data error: {e}")
        return None
    return hist if hist else None


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_live_chart_htf(access_token, api_key, instrument_token):
    """Daily candles used for previous day / week / month levels (PDH, PWH, pivots ...)."""
    try:
        k = KiteConnect(api_key=api_key)
        k.set_access_token(access_token)
        now = datetime.now(IST)
        hist = k.historical_data(instrument_token, now - timedelta(days=LIVE_CHART_HTF_DAYS), now, "day")
        return _live_chart_rows(hist, True) if hist else []
    except Exception:
        return []


@st.cache_data(ttl=600, show_spinner=False)
def fetch_live_chart_symbol_info(access_token, api_key, symbol):
    """Instrument token + previous close for a symbol typed by hand (not in the scanner)."""
    try:
        k = KiteConnect(api_key=api_key)
        k.set_access_token(access_token)
        q = k.quote([f"NSE:{symbol}"]).get(f"NSE:{symbol}")
        if q and q.get("instrument_token"):
            return {"token": q["instrument_token"], "prevClose": float((q.get("ohlc") or {}).get("close", 0) or 0)}
    except Exception:
        pass
    return None


# NOTE: this is a raw string; the page must never contain three double quotes in a row.
LIVE_CHART_HTML = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  :root { --bg:#131722; --bar:#1e222d; --txt:#d1d4dc; --mut:#9598a1; --bd:#2b2b43; --inp:#2a2e39; --inpbd:#434651; --pnl:#1a1e2b; --sum:#20242f; --foot:#787b86; }
  body.light { --bg:#ffffff; --bar:#f0f3fa; --txt:#131722; --mut:#5d606b; --bd:#d0d3de; --inp:#ffffff; --inpbd:#b2b5be; --pnl:#f8f9fd; --sum:#eceff6; --foot:#5d606b; }
  html, body { height: 100%; margin: 0; background: var(--bg); color: var(--txt); font: 13px Arial, sans-serif; }
  body { display: flex; flex-direction: column; }
  #bar { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; padding: 6px 10px; background: var(--bar); border-bottom: 1px solid var(--bd); }
  select, input, button { background: var(--inp); color: var(--txt); border: 1px solid var(--inpbd); border-radius: 4px; padding: 3px 7px; font-size: 12px; }
  input.hex { width: 64px; text-transform: uppercase; padding: 2px 4px; }
  input[type=number] { width: 62px; padding: 2px 4px; }
  input[type=checkbox] { padding: 0; }
  input[type=color] { width: 34px; height: 22px; padding: 0; border: 1px solid var(--inpbd); background: none; }
  input[type=range] { width: 80px; padding: 0; }
  button { cursor: pointer; }
  button.on { background: #2962ff; border-color: #2962ff; color: #fff; }
  button.dirty { background: #ff9800; border-color: #ff9800; color: #000; }
  #stats { padding: 4px 12px; background: var(--bar); border-bottom: 1px solid var(--bd); font-size: 12px; color: var(--mut); }
  #stats b.up { color: #26a69a; }
  #stats b.down { color: #ef5350; }
  #stats b { color: var(--txt); }
  #hdr { display: flex; flex-wrap: wrap; gap: 14px; align-items: baseline; padding: 4px 12px; }
  #sym { font-size: 17px; font-weight: bold; }
  #ltp { font-size: 17px; font-weight: bold; }
  #chg { font-size: 13px; }
  .up { color: #26a69a; }
  .down { color: #ef5350; }
  #legend { color: var(--mut); font-size: 12px; white-space: pre; }
  #main { flex: 1; min-height: 0; display: flex; }
  #wrap { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  #cwrap { flex: 3; min-height: 0; position: relative; }
  #chart { position: absolute; left: 0; top: 0; right: 0; bottom: 0; }
  #ov { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; z-index: 5; }
  #tbl { position: absolute; right: 78px; bottom: 40px; display: none; border-collapse: collapse; font-size: 12px; pointer-events: none; z-index: 6; }
  #tbl td { padding: 2px 8px; color: #fff; border: 1px solid var(--bg); }
  #chart2 { flex: 1; min-height: 0; display: none; border-top: 1px solid var(--bd); }
  #panel { display: none; width: 380px; overflow-y: auto; background: var(--pnl); border-left: 1px solid var(--bd); }
  #ptop { position: sticky; top: 0; z-index: 8; display: flex; flex-wrap: wrap; gap: 5px; padding: 6px; background: var(--bar); border-bottom: 1px solid var(--bd); }
  details { border-bottom: 1px solid var(--bd); }
  summary { cursor: pointer; padding: 6px 8px; font-weight: bold; background: var(--sum); display: flex; align-items: center; gap: 6px; }
  .fld { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 3px 10px; }
  .fld label { color: var(--mut); font-size: 12px; }
  .fld .ctl { display: flex; align-items: center; gap: 5px; }
  .opv { width: 28px; text-align: right; color: var(--mut); font-size: 11px; }
  .mbtn { margin: 6px 10px; }
  #foot { display: flex; gap: 8px; align-items: center; padding: 4px 12px; font-size: 11px; color: var(--foot); background: var(--bar); }
  #dot { width: 9px; height: 9px; border-radius: 50%; background: #787b86; display: inline-block; }
  #dot.live { background: #26a69a; }
  #dot.busy { background: #ffb300; }
  #dot.err { background: #ef5350; }
  body.focus #hdr { display: none; }
</style>
</head>
<body>
<div id="bar">
  <button id="indbtn">Indicators</button>
  <button id="savebtn" title="Save indicator settings + chart layout (candle size, Indicators panel) in this browser">💾 Save</button>
  <button id="themebtn">☀ Light</button>
  <button id="fsbtn" title="Full screen">⛶ Full screen</button>
  <span id="info" style="color:var(--mut)"></span>
</div>
<div id="stats">Scanner data: -</div>
<div id="hdr">
  <span id="sym"></span><span id="ltp"></span><span id="chg"></span><span id="legend"></span>
</div>
<div id="main">
  <div id="wrap">
    <div id="cwrap">
      <div id="chart"></div>
      <canvas id="ov"></canvas>
      <table id="tbl"></table>
    </div>
    <div id="chart2"></div>
  </div>
  <div id="panel"></div>
</div>
<div id="foot"><span id="dot"></span><span id="status">Starting...</span></div>

<script>
(function () {
  var DATA = __DATA__;
  var LIB_URLS = [
    'https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js',
    'https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js'
  ];
  var STYLE_ID = { Solid: 0, Dotted: 1, Dashed: 2 };
  var DASH = { Solid: [], Dotted: [2, 3], Dashed: [6, 4] };
  var STYLES = ['Solid', 'Dashed', 'Dotted'];
  var SRC = ['close', 'open', 'high', 'low', 'hl2', 'hlc3', 'ohlc4'];
  var SHAPE_NAMES = ['Arrow Up', 'Arrow Down', 'Circle', 'Square'];
  var SHAPES = { 'Arrow Up': 'arrowUp', 'Arrow Down': 'arrowDown', 'Circle': 'circle', 'Square': 'square' };

  var state = { symbol: DATA.symbol, tf: DATA.tf, prevClose: DATA.prevClose || 0, base: [], candles: [], htf: [], spacing: 0, gap: null };
  var chart = null, candleS = null, volS = null, volMaS = null, chart2 = null;
  var SER = {}, touched = {}, MK = [], PLS = [], DR = { fills: [], boxes: [], shade: null, ext: [] };
  var CT = null, pane2 = { kind: null, series: [], lines: [] }, syncing = false, applyTimer = null;
  var modErrs = [], noTrack = true, ovErr = '', dirty = false, snapSaved = '', viewTimer = null, openIds = {};
  var memStore = {};
  var DEFAULT_SPACING = 12;     // V7: default candle size in px per bar (library default is 6): bigger candles on first open

  function $(id) { return document.getElementById(id); }
  function cmp(a, b) { return a < b ? -1 : (a > b ? 1 : 0); }
  function fmt(n) { return (Math.round(n * 100) / 100).toFixed(2); }
  function fmtVol(v) {
    if (v >= 1000000) return (v / 1000000).toFixed(1) + 'M';
    if (v >= 1000) return (v / 1000).toFixed(1) + 'K';
    return String(v);
  }
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function setStatus(msg, kind) { $('status').textContent = msg; $('dot').className = kind || ''; }
  function isNa(v) { return v === null || v === undefined || v !== v; }
  function normHex(v) {
    v = String(v || '').trim();
    var m = /^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.exec(v);
    if (!m) return '';
    var h = m[1];
    if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
    return '#' + h.toLowerCase();
  }
  function rgba(hex, op) {
    var h = normHex(hex) || '#ffffff';
    h = h.replace('#', '');
    var r = parseInt(h.substr(0, 2), 16), g = parseInt(h.substr(2, 2), 16), b = parseInt(h.substr(4, 2), 16);
    var a = Math.max(0, Math.min(100, op === undefined ? 100 : op)) / 100;
    return 'rgba(' + r + ',' + g + ',' + b + ',' + a + ')';
  }

  // ---- browser storage (session = auto-kept while you work, local = 💾 Save) ----
  // V8: chart 2 (DATA.slot = '_c2') keeps its own saved settings / layout; chart 1 (slot '') uses the original keys.
  var SLOT = DATA.slot || '';
  function stGet(kind, key) {
    key = key + SLOT;
    try { return (kind === 's' ? window.sessionStorage : window.localStorage).getItem(key); }
    catch (e) { return memStore[kind + key] || null; }
  }
  function stSet(kind, key, val) {
    key = key + SLOT;
    try { (kind === 's' ? window.sessionStorage : window.localStorage).setItem(key, val); }
    catch (e) { memStore[kind + key] = val; }
  }

  // ================================================================
  // SETTINGS SCHEMA  (field = [key, label, type, default, a, b, c])
  //   types: b bool | i int | f float | c colour | o opacity % | w width | s line style | sel select
  // ================================================================
  var emaF = [];
  [[true, 9, '#E040FB'], [true, 200, '#FDD835'], [true, 20, '#00BCD4'], [false, 50, '#FFFFFF'], [false, 100, '#FF9800']]
    .forEach(function (e, i) {
      var k = i + 1;
      emaF.push(['show' + k, 'Show EMA ' + k, 'b', e[0]], ['len' + k, 'EMA ' + k + ' Length', 'i', e[1], 1, 2000, 1], ['col' + k, 'EMA ' + k + ' Color', 'c', e[2]]);
    });
  emaF.push(['op', 'Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 2], ['style', 'Line Style', 's', 'Solid']);

  var DEFS = [
    { id: 'chart', name: '0. Chart (theme / candles / volume)', noOn: true, f: [
      ['theme', 'Theme', 'sel', 'Dark', ['Dark', 'Light']],
      ['upCol', 'Up Candle Color', 'c', '#26A69A'], ['dnCol', 'Down Candle Color', 'c', '#EF5350'],
      ['showVol', 'Show Volume Bars', 'b', true], ['volOp', 'Volume Bar Opacity %', 'o', 50],
      ['showVolMA', 'Show Volume SMA line (inside volume bars)', 'b', true],
      ['volMaLen', 'Volume SMA Length', 'i', 20, 1, 500, 1], ['volMaCol', 'Volume SMA Color', 'c', '#2962FF'], ['volMaW', 'Volume SMA Thickness', 'w', 1],
      ['rightOff', 'Right Margin (bars)', 'i', 12, 0, 80, 1],
      ['farScale', 'Include far levels (pivots / zones) in auto-scale', 'b', false]
    ] },
    { id: 'ema', name: '1. Exponential Moving Averages (EMA)', f: emaF },
    { id: 'bb', name: '2. Bollinger Bands (BB Median / Upper / Lower)', f: [
      ['len', 'Length', 'i', 20, 2, 1000, 1], ['src', 'Source', 'sel', 'close', SRC], ['mult', 'Multiplier', 'f', 2.0, 0.1, 20, 0.1],
      ['offset', 'Offset', 'i', 0, -500, 500, 1],
      ['showBasis', 'Show Median (Basis) Line', 'b', true], ['basisCol', 'Median (Basis) Color', 'c', '#2962FF'],
      ['showUp', 'Show Upper Band', 'b', true], ['upCol', 'Upper Band Color', 'c', '#F23645'],
      ['showLo', 'Show Lower Band', 'b', true], ['loCol', 'Lower Band Color', 'c', '#089981'],
      ['fillOn', 'Show Background Fill (needs Upper + Lower)', 'b', true], ['fillCol', 'Background Fill Color', 'c', '#2196F3'], ['fillOp', 'Background Fill Opacity %', 'o', 7],
      ['op', 'Line Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Solid']
    ] },
    { id: 'sr', name: '3. Dynamic Support & Resistance', f: [
      ['lookback', 'S/R Lookback Bars', 'i', 24, 1, 2000, 1], ['labels', 'Show Price Labels (R1 / S1)', 'b', true],
      ['showRes', 'Show Resistance Line', 'b', true], ['resCol', 'Resistance Color', 'c', '#F23645'],
      ['showSup', 'Show Support Line', 'b', true], ['supCol', 'Support Color', 'c', '#089981'],
      ['op', 'Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Dashed']
    ] },
    { id: 'vol', name: '4. Effective Volume Analyzer (see-through candles)', f: [
      ['maLen', 'Volume MA Length', 'i', 20, 1, 500, 1], ['mult', 'High Volume Spurt Multiplier', 'f', 1.5, 0.1, 20, 0.1],
      ['upCol', 'Bullish High-Volume Candle Color', 'c', '#4CAF50'], ['dnCol', 'Bearish High-Volume Candle Color', 'c', '#F23645'],
      ['op', 'Candle Body Opacity % (low = see-through)', 'o', 20], ['edgeOp', 'Border / Wick Opacity %', 'o', 100]
    ] },
    { id: 'lux', name: '5. Lux Trendlines', f: [
      ['len', 'Pivot Length', 'i', 14, 1, 200, 1], ['mult', 'ATR Multiplier', 'f', 1.0, 0.1, 20, 0.1],
      ['showSig', 'Show B / S Breakout Markers', 'b', true],
      ['extend', 'Extend Trendlines to the Right', 'b', true],
      ['showUp', 'Show Up (Resistance) Trendline', 'b', true], ['upCol', 'Up Trendline Color', 'c', '#12A79D'],
      ['showDn', 'Show Down (Support) Trendline', 'b', true], ['dnCol', 'Down Trendline Color', 'c', '#F23645'],
      ['op', 'Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Dashed']
    ] },
    { id: 'pivots', name: '6. Traditional Pivot Points', f: [
      ['tf', 'Pivot Timeframe', 'sel', 'D', ['D', 'W', 'M']],
      ['onlyCur', 'Only current day / period (hide older steps)', 'b', false],
      ['showP', 'Show Pivot (P)', 'b', true], ['pCol', 'Pivot Point (P) Color', 'c', '#2962FF'],
      ['showR1', 'Show R1', 'b', true], ['showR2', 'Show R2', 'b', true], ['showR3', 'Show R3', 'b', true], ['rCol', 'Resistance Color', 'c', '#F23645'],
      ['showS1', 'Show S1', 'b', true], ['showS2', 'Show S2', 'b', true], ['showS3', 'Show S3', 'b', true], ['sCol', 'Support Color', 'c', '#089981'],
      ['op', 'Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Dotted']
    ] },
    { id: 'dc', name: '7. Donchian Channels', f: [
      ['len', 'Length', 'i', 20, 1, 1000, 1], ['offset', 'Offset', 'i', 0, -500, 500, 1],
      ['showUp', 'Show Upper Channel', 'b', true], ['upCol', 'Upper Channel Color', 'c', '#2962FF'],
      ['showLo', 'Show Lower Channel', 'b', true], ['loCol', 'Lower Channel Color', 'c', '#2962FF'],
      ['showMid', 'Show Middle (Basis)', 'b', true], ['midCol', 'Middle (Basis) Color', 'c', '#FF9800'],
      ['fillOn', 'Show Background Fill (needs Upper + Lower)', 'b', true], ['fillCol', 'Background Fill Color', 'c', '#2196F3'], ['fillOp', 'Background Fill Opacity %', 'o', 10],
      ['op', 'Line Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Solid']
    ] },
    { id: 'fractals', name: '8. Williams Fractals', f: [
      ['bars', 'Fractal Left/Right Bars', 'i', 2, 1, 50, 1],
      ['showUp', 'Show Top (Up) Fractals', 'b', true], ['upShape', 'Top Fractal Shape', 'sel', 'Arrow Up', SHAPE_NAMES], ['upCol', 'Top Fractal Color', 'c', '#089981'],
      ['showDn', 'Show Bottom (Down) Fractals', 'b', true], ['dnShape', 'Bottom Fractal Shape', 'sel', 'Arrow Down', SHAPE_NAMES], ['dnCol', 'Bottom Fractal Color', 'c', '#F23645'],
      ['size', 'Marker Size', 'f', 0.5, 0.2, 3, 0.1]
    ] },
    { id: 'dash', name: '9. Dashboard & Trend Meter', f: [
      ['lookback', 'Lookback Period', 'i', 10, 1, 200, 1], ['thr', 'Uptrend Threshold', 'i', 8, 1, 200, 1],
      ['showTbl', 'Show Table (Live Buy % / Trend)', 'b', true],
      ['bgCol', 'Uptrend Background Color', 'c', '#089981'], ['bgOp', 'Uptrend Background Opacity %', 'o', 8]
    ] },
    { id: 'yash', name: '10. Yash Edge (dual-line zones + CPR)', f: [
      ['onlyCur', 'Only current day (D / W / M: current period) - no older days', 'b', true],
      ['showCpr', 'Show Central Pivot Line (CPR)', 'b', true],
      ['zw', 'Zone Thickness (% of Range, e.g. 0.15)', 'f', 0.15, 0.05, 0.5, 0.05],
      ['limit', 'Hide on Higher Timeframes (D, W, M)', 'b', false],
      ['r1', 'Show R1', 'b', true], ['r2', 'Show R2', 'b', true], ['r3', 'Show R3', 'b', true],
      ['s1', 'Show S1', 'b', true], ['s2', 'Show S2', 'b', true], ['s3', 'Show S3', 'b', true],
      ['cprCol', 'CPR Line Color', 'c', '#2962FF'], ['resCol', 'Resistance Lines Color', 'c', '#E67814'], ['supCol', 'Support Lines Color', 'c', '#00B450'],
      ['op', 'Opacity %', 'o', 100], ['width', 'Line Thickness', 'w', 1], ['style', 'Line Style', 's', 'Dashed']
    ] },
    { id: 'signals', name: '11. Smart Confluence Buy / Sell Signals', f: [
      ['mode', 'Signal Strategy', 'sel', 'Confluence (EMA + SAR + Vol)', ['Confluence (EMA + SAR + Vol)', 'EMA Crossover Only', 'Lux Breakout + Vol']],
      ['showBuy', 'Show Buy Signals', 'b', true], ['buyCol', 'Buy Signal Color', 'c', '#089981'],
      ['showSell', 'Show Sell Signals', 'b', true], ['sellCol', 'Sell Signal Color', 'c', '#F23645'],
      ['sarStart', 'SAR Start', 'f', 0.02, 0.001, 1, 0.001], ['sarInc', 'SAR Increment', 'f', 0.02, 0.001, 1, 0.001], ['sarMax', 'SAR Maximum', 'f', 0.2, 0.01, 2, 0.01]
    ] },
    { id: 'pro', name: '12. Pro Filtering & Risk Management', f: [
      ['showVWAP', 'Show Daily VWAP', 'b', true], ['vwapCol', 'VWAP Color', 'c', '#FF9800'], ['vwapOp', 'VWAP Opacity %', 'o', 100],
      ['vwapW', 'VWAP Line Thickness', 'w', 2], ['vwapStyle', 'VWAP Line Style', 's', 'Solid'],
      ['useRVOL', 'Require RVOL Spike', 'b', true], ['rvolMin', 'RVOL Minimum', 'f', 1.5, 0.1, 50, 0.1], ['rvolLen', 'RVOL Volume MA Length', 'i', 20, 1, 500, 1],
      ['useADX', 'Filter Chop with ADX', 'b', true], ['adxMin', 'ADX Minimum', 'f', 20, 1, 100, 1], ['adxLen', 'ADX / DI Length', 'i', 14, 1, 200, 1],
      ['showSB', 'Show High-Confluence BUY (SB) markers', 'b', true], ['sbCol', 'High-Confluence BUY (SB) Color', 'c', '#089981'],
      ['showSLTP', 'Show ATR SL / TP Lines', 'b', true], ['atrLen', 'ATR Length', 'i', 14, 1, 200, 1],
      ['slMult', 'SL ATR Multiplier', 'f', 1.5, 0.1, 20, 0.1], ['tpMult', 'TP ATR Multiplier', 'f', 3.0, 0.1, 40, 0.1],
      ['slCol', 'Stop Loss Color', 'c', '#F23645'], ['tpCol', 'Take Profit Color', 'c', '#089981'],
      ['sltpOp', 'SL / TP Opacity %', 'o', 100], ['sltpW', 'SL / TP Line Thickness', 'w', 2], ['sltpStyle', 'SL / TP Line Style', 's', 'Solid']
    ] },
    { id: 'smc', name: '13. LuxAlgo Smart Money Concepts + HTF Highs/Lows', f: [
      ['showStruct', 'Show Structure (BOS / CHoCH)', 'b', true], ['len', 'Swing Structure Length', 'i', 5, 1, 100, 1],
      ['showOB', 'Show Order Blocks', 'b', true], ['obOp', 'Order Block Opacity %', 'o', 20],
      ['showFVG', 'Show Fair Value Gaps (FVG)', 'b', true], ['fvgThr', 'FVG Min Threshold (%)', 'f', 0, 0, 20, 0.05],
      ['fvgCol', 'Fair Value Gap Color', 'c', '#12A79D'], ['fvgOp', 'Fair Value Gap Opacity %', 'o', 30],
      ['bullCol', 'Bullish Structure / OB Color', 'c', '#2962FF'], ['bearCol', 'Bearish Structure / OB Color', 'c', '#F23645'],
      ['maxBoxes', 'Max Boxes Kept (latest)', 'i', 30, 1, 500, 1],
      ['pdh', 'Show PDH (Prev Day High)', 'b', true], ['pdhCol', 'PDH Color', 'c', '#2962FF'],
      ['pdl', 'Show PDL (Prev Day Low)', 'b', true], ['pdlCol', 'PDL Color', 'c', '#2962FF'],
      ['pwh', 'Show PWH (Prev Week High)', 'b', true], ['pwhCol', 'PWH Color', 'c', '#9C27B0'],
      ['pwl', 'Show PWL (Prev Week Low)', 'b', true], ['pwlCol', 'PWL Color', 'c', '#9C27B0'],
      ['pmh', 'Show PMH (Prev Month High)', 'b', true], ['pmhCol', 'PMH Color', 'c', '#12A79D'],
      ['pml', 'Show PML (Prev Month Low)', 'b', true], ['pmlCol', 'PML Color', 'c', '#12A79D'],
      ['hlOp', 'High/Low Opacity %', 'o', 100], ['hlW', 'High/Low Line Thickness', 'w', 1], ['hlStyle', 'High/Low Line Style', 's', 'Dashed']
    ] },
    { id: 'pane', name: '14. Lower Pane (RSI / Volume Oscillator)', noOn: true, f: [
      ['kind', 'Indicator', 'sel', 'None', ['None', 'RSI + its EMA', 'Volume Oscillator']],
      ['rsiLen', 'RSI Length', 'i', 14, 2, 200, 1], ['rsiEma', 'RSI EMA Length', 'i', 34, 2, 200, 1],
      ['rsiCol', 'RSI Color', 'c', '#7E57C2'], ['rsiEmaCol', 'RSI EMA Color', 'c', '#FF7043'],
      ['rsiOp', 'RSI Opacity %', 'o', 100], ['rsiW', 'RSI Line Thickness', 'w', 1], ['rsiStyle', 'RSI Line Style', 's', 'Solid'],
      ['voS', 'VO Short Length', 'i', 1, 1, 200, 1], ['voL', 'VO Long Length', 'i', 20, 2, 500, 1],
      ['voUp', 'VO Color (>= 100)', 'c', '#26A69A'], ['voMid', 'VO Color (0..100)', 'c', '#26A69A'], ['voDn', 'VO Color (< 0)', 'c', '#EF5350']
    ] }
  ];

  var S = {};
  function defaultsFor(m) {
    var o = {};
    if (!m.noOn) o.on = true;
    m.f.forEach(function (fd) { o[fd[0]] = fd[3]; });
    return o;
  }
  DEFS.forEach(function (m) { S[m.id] = defaultsFor(m); });

  function applySaved(js) {
    if (!js) return;
    try {
      var sv = JSON.parse(js);
      DEFS.forEach(function (m) {
        if (!sv[m.id]) return;
        Object.keys(S[m.id]).forEach(function (k) { if (sv[m.id][k] !== undefined) S[m.id][k] = sv[m.id][k]; });
      });
    } catch (e) { /* bad data - defaults are fine */ }
  }

  // Saved settings (permanent) first, then the working copy of this browser tab on top of it.
  function loadSettings() {
    applySaved(stGet('l', 'lc5_saved'));
    snapSaved = JSON.stringify(S);
    applySaved(stGet('s', 'lc5_work'));
    try {
      var v = JSON.parse(stGet('l', 'lc5_view') || '{}');
      if (v.spacing > 0) state.spacing = Number(v.spacing);
      if (typeof v.gap === 'number') state.gap = v.gap;
    } catch (e) {}
    try { openIds = JSON.parse(stGet('s', 'lc5_open') || '{}'); } catch (e2) { openIds = {}; }
    dirty = JSON.stringify(S) !== snapSaved;
  }

  function refreshDirty() {
    dirty = JSON.stringify(S) !== snapSaved;
    $('savebtn').className = dirty ? 'dirty' : '';
    $('savebtn').textContent = dirty ? '💾 Save*' : '💾 Save';
  }
  // every change: keep a working copy (survives the chart's auto-refresh) and update the Save button
  function touch() {
    stSet('s', 'lc5_work', JSON.stringify(S));
    refreshDirty();
  }
  function saveSettings() {
    snapSaved = JSON.stringify(S);
    stSet('l', 'lc5_saved', snapSaved);
    stSet('s', 'lc5_work', snapSaved);
    // V7: the LAYOUT is saved too — candle size / position exactly as on screen now, and whether the Indicators panel is open
    try {
      var ts = chart.timeScale(), r = ts.getVisibleLogicalRange(), wd = ts.width();
      if (r && r.to > r.from && wd > 0) {
        state.spacing = wd / (r.to - r.from);
        state.gap = r.to - (state.candles.length - 1);
      }
    } catch (e) {}
    stSet('l', 'lc5_view', JSON.stringify({ spacing: state.spacing, gap: state.gap }));
    stSet('l', 'lc5_panel_saved', $('panel').style.display === 'block' ? '1' : '0');
    refreshDirty();
    setStatus('Settings + layout saved in this browser. They load automatically every time.', 'live');
  }

  function scheduleApply() { clearTimeout(applyTimer); applyTimer = setTimeout(function () { applyAll(null); }, 120); }

  // ================================================================
  // THEME
  // ================================================================
  function themeCols() {
    var L = S.chart.theme === 'Light';
    return { bg: L ? '#ffffff' : '#131722', txt: L ? '#131722' : '#d1d4dc', grid: L ? '#eceef3' : '#1e222d', bd: L ? '#d0d3de' : '#2b2b43' };
  }
  function applyTheme() {
    var L = S.chart.theme === 'Light', c = themeCols();
    document.body.className = (L ? 'light ' : '') + (document.body.className.indexOf('focus') >= 0 ? 'focus' : '');
    var o = {
      layout: { background: { type: 'solid', color: c.bg }, textColor: c.txt },
      grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
      rightPriceScale: { borderColor: c.bd }, timeScale: { borderColor: c.bd }
    };
    try { if (chart) chart.applyOptions(o); } catch (e) {}
    try { if (chart2) chart2.applyOptions(o); } catch (e2) {}
    $('themebtn').textContent = L ? '🌙 Dark' : '☀ Light';
  }

  // ================================================================
  // SETTINGS PANEL
  // ================================================================
  function mkCtl(m, fd) {
    var key = fd[0], t = fd[2], el, box = document.createElement('span');
    box.className = 'ctl';
    function put(v) { S[m.id][key] = v; touch(); if (m.id === 'chart' && key === 'theme') applyTheme(); scheduleApply(); }
    if (t === 'b') {
      el = document.createElement('input'); el.type = 'checkbox'; el.checked = !!S[m.id][key];
      el.onchange = function () { put(el.checked); };
      box.appendChild(el);
    } else if (t === 'i' || t === 'f') {
      el = document.createElement('input'); el.type = 'number';
      el.min = fd[4]; el.max = fd[5]; el.step = fd[6] || (t === 'i' ? 1 : 0.1); el.value = S[m.id][key];
      el.onchange = function () {
        var v = parseFloat(el.value);
        if (!isFinite(v)) v = fd[3];
        v = Math.min(fd[5], Math.max(fd[4], v));
        if (t === 'i') v = Math.round(v);
        el.value = v; put(v);
      };
      box.appendChild(el);
    } else if (t === 'c') {
      var ci = document.createElement('input'); ci.type = 'color'; ci.value = normHex(S[m.id][key]) || '#ffffff';
      var ti = document.createElement('input'); ti.type = 'text'; ti.className = 'hex'; ti.maxLength = 7; ti.value = ci.value.toUpperCase();
      ti.title = 'Type any hex colour code, e.g. #FF5722';
      ci.oninput = function () { ti.value = ci.value.toUpperCase(); put(ci.value); };
      ti.onchange = function () {
        var v = normHex(ti.value);
        if (v) { ci.value = v; ti.value = v.toUpperCase(); put(v); }
        else ti.value = ci.value.toUpperCase();
      };
      box.appendChild(ci); box.appendChild(ti);
    } else if (t === 'o') {
      el = document.createElement('input'); el.type = 'range'; el.min = 0; el.max = 100; el.step = 1; el.value = S[m.id][key];
      var lab = document.createElement('span'); lab.className = 'opv'; lab.textContent = S[m.id][key];
      el.oninput = function () { lab.textContent = el.value; };
      el.onchange = function () { put(parseInt(el.value, 10)); };
      box.appendChild(el); box.appendChild(lab);
    } else {   // w (width), s (style), sel
      el = document.createElement('select');
      var opts = t === 'w' ? ['1', '2', '3', '4'] : (t === 's' ? STYLES : fd[4]);
      opts.forEach(function (o) {
        var op = document.createElement('option'); op.value = o; op.textContent = o; el.appendChild(op);
      });
      el.value = String(S[m.id][key]);
      el.onchange = function () { put(t === 'w' ? parseInt(el.value, 10) : el.value); };
      box.appendChild(el);
    }
    return box;
  }

  function buildPanel() {
    var host = $('panel');
    var keepScroll = host.scrollTop;
    host.innerHTML = '';
    var top = document.createElement('div'); top.id = 'ptop';
    function tb(text, fn) { var b = document.createElement('button'); b.textContent = text; b.onclick = fn; top.appendChild(b); }
    tb('💾 Save settings', saveSettings);
    tb('Enable all', function () { DEFS.forEach(function (m) { if (!m.noOn) S[m.id].on = true; }); touch(); buildPanel(); applyAll(null); });
    tb('Disable all', function () { DEFS.forEach(function (m) { if (!m.noOn) S[m.id].on = false; }); touch(); buildPanel(); applyAll(null); });
    tb('Reset ALL', function () { DEFS.forEach(function (m) { S[m.id] = defaultsFor(m); }); touch(); buildPanel(); applyTheme(); applyAll(null); });
    host.appendChild(top);

    DEFS.forEach(function (m) {
      var d = document.createElement('details');
      d.open = !!openIds[m.id];
      d.addEventListener('toggle', function () { openIds[m.id] = d.open; stSet('s', 'lc5_open', JSON.stringify(openIds)); });
      var sm = document.createElement('summary');
      if (!m.noOn) {
        var cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = !!S[m.id].on;
        cb.onclick = function (e) { e.stopPropagation(); };
        cb.onchange = function () { S[m.id].on = cb.checked; touch(); scheduleApply(); };
        sm.appendChild(cb);
      }
      var nm = document.createElement('span'); nm.textContent = m.name; sm.appendChild(nm);
      d.appendChild(sm);
      m.f.forEach(function (fd) {
        var row = document.createElement('div'); row.className = 'fld';
        var lb = document.createElement('label'); lb.textContent = fd[1];
        row.appendChild(lb); row.appendChild(mkCtl(m, fd));
        d.appendChild(row);
      });
      var rb = document.createElement('button'); rb.className = 'mbtn'; rb.textContent = 'Reset this module';
      rb.onclick = function () { S[m.id] = defaultsFor(m); touch(); buildPanel(); applyTheme(); applyAll(null); };
      d.appendChild(rb);
      host.appendChild(d);
    });
    host.scrollTop = keepScroll;
  }

  // ================================================================
  // MATHS (all arrays are aligned with the candle array; null = not available)
  // ================================================================
  function firstValid(a) { for (var i = 0; i < a.length; i++) if (!isNa(a[i])) return i; return -1; }
  function sma(a, len) {
    var o = [], s = 0, i;
    for (i = 0; i < a.length; i++) {
      s += a[i]; if (i >= len) s -= a[i - len];
      o.push(i >= len - 1 ? s / len : null);
    }
    return o;
  }
  function ema(a, len) {     // Pine ta.ema: SMA-seeded
    var n = a.length, o = [], al = 2 / (len + 1), i, s = 0;
    for (i = 0; i < n; i++) o.push(null);
    if (n < len) return o;
    for (i = 0; i < len; i++) s += a[i];
    o[len - 1] = s / len;
    for (i = len; i < n; i++) o[i] = a[i] * al + o[i - 1] * (1 - al);
    return o;
  }
  function rma(a, len) {     // Pine ta.rma: SMA-seeded, skips leading nulls
    var n = a.length, o = [], f = firstValid(a), i, s = 0;
    for (i = 0; i < n; i++) o.push(null);
    if (f < 0 || f + len > n) return o;
    for (i = f; i < f + len; i++) s += a[i];
    o[f + len - 1] = s / len;
    for (i = f + len; i < n; i++) o[i] = (o[i - 1] * (len - 1) + a[i]) / len;
    return o;
  }
  function stdev(a, len) {   // population stdev (ta.stdev)
    var o = [], i, k, m, s;
    for (i = 0; i < a.length; i++) {
      if (i < len - 1) { o.push(null); continue; }
      m = 0; for (k = i - len + 1; k <= i; k++) m += a[k]; m /= len;
      s = 0; for (k = i - len + 1; k <= i; k++) s += (a[k] - m) * (a[k] - m);
      o.push(Math.sqrt(s / len));
    }
    return o;
  }
  function rollMax(a, len, isMax) {
    var o = [], i, k, r;
    for (i = 0; i < a.length; i++) {
      if (i < len - 1) { o.push(null); continue; }
      r = a[i];
      for (k = i - len + 1; k < i; k++) r = isMax ? Math.max(r, a[k]) : Math.min(r, a[k]);
      o.push(r);
    }
    return o;
  }
  function shiftBy(a, off) {  // Pine plot offset: positive = shifted to the right
    var o = [], i, j;
    for (i = 0; i < a.length; i++) { j = i - off; o.push(j >= 0 && j < a.length ? a[j] : null); }
    return o;
  }
  function pivotsOf(a, l, r, isHigh) {   // value of a confirmed pivot, placed on the CONFIRMATION bar
    var n = a.length, o = [], i, j, k, v, ok;
    for (i = 0; i < n; i++) {
      o.push(null);
      j = i - r;
      if (j - l < 0) continue;
      v = a[j]; ok = true;
      for (k = j - l; k <= j + r; k++) {
        if (k === j) continue;
        if (isHigh ? a[k] > v : a[k] < v) { ok = false; break; }
      }
      if (ok) o[i] = v;
    }
    return o;
  }
  function trueRange(H, L, C) {
    var o = [], i;
    for (i = 0; i < H.length; i++) {
      if (i === 0) o.push(H[i] - L[i]);
      else o.push(Math.max(H[i] - L[i], Math.abs(H[i] - C[i - 1]), Math.abs(L[i] - C[i - 1])));
    }
    return o;
  }
  function atrOf(X, len) { return rma(trueRange(X.H, X.L, X.C), len); }
  function adxOf(X, len) {   // Pine ta.dmi(len, len) -> ADX
    var n = X.n, pd = [0], md = [0], i, up, dn;
    for (i = 1; i < n; i++) {
      up = X.H[i] - X.H[i - 1]; dn = X.L[i - 1] - X.L[i];
      pd.push(up > dn && up > 0 ? up : 0);
      md.push(dn > up && dn > 0 ? dn : 0);
    }
    var tr = rma(trueRange(X.H, X.L, X.C), len), p = rma(pd, len), m = rma(md, len), dx = [], pl, mi, sum;
    for (i = 0; i < n; i++) {
      if (isNa(tr[i]) || tr[i] === 0) { dx.push(null); continue; }
      pl = 100 * p[i] / tr[i]; mi = 100 * m[i] / tr[i]; sum = pl + mi;
      dx.push(Math.abs(pl - mi) / (sum === 0 ? 1 : sum));
    }
    var a = rma(dx, len);
    return a.map(function (v) { return isNa(v) ? null : 100 * v; });
  }
  function sarSeries(H, L, C, st, inc, mx) {   // Pine ta.sar
    var n = H.length, out = [], res = null, mm = null, acc = null, below = false, i, first;
    for (i = 0; i < n; i++) out.push(null);
    for (i = 1; i < n; i++) {
      first = false;
      if (i === 1) {
        if (C[1] > C[0]) { below = true; mm = H[1]; res = L[0]; } else { below = false; mm = L[1]; res = H[0]; }
        first = true; acc = st;
      }
      if (i >= 2) {
        res = res + acc * (mm - res);
        if (below) {
          if (res > L[i]) { first = true; below = false; res = Math.max(H[i], mm); mm = L[i]; acc = st; }
        } else {
          if (res < H[i]) { first = true; below = true; res = Math.min(L[i], mm); mm = H[i]; acc = st; }
        }
        if (!first) {
          if (below) { if (H[i] > mm) { mm = H[i]; acc = Math.min(acc + inc, mx); } }
          else { if (L[i] < mm) { mm = L[i]; acc = Math.min(acc + inc, mx); } }
        }
      }
      if (below) { res = Math.min(res, L[i - 1]); if (i > 1) res = Math.min(res, L[i - 2]); }
      else { res = Math.max(res, H[i - 1]); if (i > 1) res = Math.max(res, H[i - 2]); }
      out[i] = res;
    }
    return out;
  }
  function crossUp(a, b, i) { return i > 0 && !isNa(a[i]) && !isNa(b[i]) && !isNa(a[i - 1]) && !isNa(b[i - 1]) && a[i] > b[i] && a[i - 1] <= b[i - 1]; }
  function crossDn(a, b, i) { return i > 0 && !isNa(a[i]) && !isNa(b[i]) && !isNa(a[i - 1]) && !isNa(b[i - 1]) && a[i] < b[i] && a[i - 1] >= b[i - 1]; }
  function srcOf(X, name) {
    if (name === 'open') return X.O; if (name === 'high') return X.H; if (name === 'low') return X.L;
    var o = [], i;
    for (i = 0; i < X.n; i++) {
      if (name === 'hl2') o.push((X.H[i] + X.L[i]) / 2);
      else if (name === 'hlc3') o.push((X.H[i] + X.L[i] + X.C[i]) / 3);
      else if (name === 'ohlc4') o.push((X.O[i] + X.H[i] + X.L[i] + X.C[i]) / 4);
      else o.push(X.C[i]);
    }
    return o;
  }

  // ---- higher time frame helpers (previous day / week / month) ----
  function mondayOf(d) {
    var p = d.split('-'), t = Date.UTC(+p[0], +p[1] - 1, +p[2]), dow = new Date(t).getUTCDay();
    t -= ((dow + 6) % 7) * 86400000;
    return new Date(t).toISOString().substr(0, 10);
  }
  function pkey(d, g) { return g === 'D' ? d : (g === 'W' ? mondayOf(d) : d.substr(0, 7)); }
  function dailyList(X) {
    if (state.htf.length) return state.htf;
    var out = [], cur = null, i;           // fallback: build days from the loaded candles
    for (i = 0; i < X.n; i++) {
      if (!cur || cur.d !== X.D[i]) { cur = { d: X.D[i], h: X.H[i], l: X.L[i], c: X.C[i] }; out.push(cur); }
      else { cur.h = Math.max(cur.h, X.H[i]); cur.l = Math.min(cur.l, X.L[i]); cur.c = X.C[i]; }
    }
    return out;
  }
  function buildPeriods(list, g) {
    var out = [], cur = null, i, r, k;
    for (i = 0; i < list.length; i++) {
      r = list[i]; k = pkey(r.d, g);
      if (!cur || cur.k !== k) { cur = { k: k, h: r.h, l: r.l, c: r.c }; out.push(cur); }
      else { cur.h = Math.max(cur.h, r.h); cur.l = Math.min(cur.l, r.l); cur.c = r.c; }
    }
    return out;
  }
  function prevSeries(X, g) {   // previous-period High/Low/Close for every bar (like request.security high[1])
    var per = buildPeriods(dailyList(X), g), h = [], l = [], c = [], brk = [], p = -1, lastK = null, i, k;
    for (i = 0; i < X.n; i++) {
      k = pkey(X.D[i], g);
      while (p + 1 < per.length && per[p + 1].k < k) p++;
      if (p >= 0) { h.push(per[p].h); l.push(per[p].l); c.push(per[p].c); } else { h.push(null); l.push(null); c.push(null); }
      brk.push(k !== lastK); lastK = k;
    }
    return { h: h, l: l, c: c, brk: brk };
  }
  function prevOfLast(X, g) {
    var per = buildPeriods(dailyList(X), g), k = pkey(X.D[X.n - 1], g), p = -1;
    while (p + 1 < per.length && per[p + 1].k < k) p++;
    return p >= 0 ? per[p] : null;
  }
  // keeps only the values that belong to the CURRENT day / week / month (everything older becomes null)
  function onlyCurrent(arr, X, g) {
    var k = pkey(X.D[X.n - 1], g);
    return arr.map(function (v, i) { return pkey(X.D[i], g) === k ? v : null; });
  }

  // ---- timeframe aggregation (4H / W / M) ----
  function aggHours(b, k) {
    var out = [], cur = null, cnt = 0, day = null, i, c, d;
    for (i = 0; i < b.length; i++) {
      c = b[i]; d = Math.floor(c[0] / 86400);
      if (d !== day || cnt >= k) { cur = [c[0], c[1], c[2], c[3], c[4], c[5]]; out.push(cur); day = d; cnt = 1; }
      else { cur[2] = Math.max(cur[2], c[2]); cur[3] = Math.min(cur[3], c[3]); cur[4] = c[4]; cur[5] += c[5]; cnt++; }
    }
    return out;
  }
  function aggDaily(b, g) {
    var out = [], cur = null, key = null, i, c, k;
    for (i = 0; i < b.length; i++) {
      c = b[i]; k = pkey(c[0], g);
      if (!cur || k !== key) { cur = [c[0], c[1], c[2], c[3], c[4], c[5]]; out.push(cur); key = k; }
      else { cur[2] = Math.max(cur[2], c[2]); cur[3] = Math.min(cur[3], c[3]); cur[4] = c[4]; cur[5] += c[5]; }
    }
    return out;
  }
  function aggregate(b, tf) {
    if (tf === '4H') return aggHours(b, 4);
    if (tf === 'W') return aggDaily(b, 'W');
    if (tf === 'M') return aggDaily(b, 'M');
    return b;
  }

  // ================================================================
  // SERIES HELPERS
  // ================================================================
  function lineSer(key, vals, color, op, width, style, o) {
    o = o || {};
    touched[key] = 1;
    var opts = {
      color: rgba(color, op), lineWidth: width, lineStyle: STYLE_ID[style] || 0,
      lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false, title: '',
      autoscaleInfoProvider: (o.far && !S.chart.farScale) ? function () { return null; } : undefined
    };
    var s = SER[key];
    if (!s) { s = chart.addLineSeries(opts); SER[key] = s; } else s.applyOptions(opts);
    var data = [], i, v, p;
    for (i = 0; i < CT.n; i++) {
      v = vals[i];
      if (isNa(v)) data.push({ time: CT.T[i] });
      else {
        p = { time: CT.T[i], value: v };
        if (o.brk && o.brk[i]) p.color = 'rgba(0,0,0,0)';
        data.push(p);
      }
    }
    s.setData(data);
  }
  function rawSer(key, pts, color, op, width, style) {   // sparse series: [{i, v}, ...]
    touched[key] = 1;
    var opts = {
      color: rgba(color, op), lineWidth: width, lineStyle: STYLE_ID[style] || 0,
      lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false, title: '',
      autoscaleInfoProvider: S.chart.farScale ? undefined : function () { return null; }
    };
    var s = SER[key];
    if (!s) { s = chart.addLineSeries(opts); SER[key] = s; } else s.applyOptions(opts);
    s.setData(pts.map(function (p) { return { time: CT.T[p.i], value: p.v }; }));
  }
  function mark(i, pos, shape, color, text, size) {
    MK.push({ i: i, position: pos, shape: shape, color: color, text: text || '', size: size || 1 });
  }
  // full-width horizontal price line with an axis label (used by S/R and PDH / PDL / PWH ...)
  function priceLine(price, title, col, op, w, style) {
    if (isNa(price)) return;
    PLS.push(candleS.createPriceLine({
      price: price, color: rgba(col, op), lineWidth: w, lineStyle: STYLE_ID[style] || 0,
      axisLabelVisible: true, title: title || ''
    }));
  }
  function clearPriceLines() {
    PLS.forEach(function (p) { try { candleS.removePriceLine(p); } catch (e) {} });
    PLS = [];
  }

  // ================================================================
  // CONTEXT + SHARED CALCULATIONS
  // ================================================================
  function makeCtx() {
    var C = state.candles, n = C.length, X = { n: n, T: [], O: [], H: [], L: [], C: [], V: [], D: [], hv: null };
    var i, c;
    X.dailyTf = (state.tf === 'D' || state.tf === 'W' || state.tf === 'M');
    for (i = 0; i < n; i++) {
      c = C[i];
      X.T.push(c[0]); X.O.push(c[1]); X.H.push(c[2]); X.L.push(c[3]); X.C.push(c[4]); X.V.push(c[5]);
      X.D.push(typeof c[0] === 'string' ? c[0] : new Date(c[0] * 1000).toISOString().substr(0, 10));
    }
    return X;
  }

  function luxCalc(X) {   // Lux trendlines - needed by the Lux module AND by the signal / pro modules
    var P = S.lux, n = X.n, u = [], l = [], buy = [], sell = [], i, up = null, lo = null;
    for (i = 0; i < n; i++) { u.push(null); l.push(null); buy.push(false); sell.push(false); }
    if (!P.on || n < 2 * P.len + 2) return { u: u, l: l, buy: buy, sell: sell, up: null, lo: null };
    var ph = pivotsOf(X.H, P.len, P.len, true), pl = pivotsOf(X.L, P.len, P.len, false), atr = atrOf(X, P.len);
    for (i = 0; i < n; i++) {
      if (ph[i] !== null && !isNa(atr[i])) {
        up = { x1: i - P.len, y1: ph[i], pb: -(atr[i] / P.len * P.mult) };
      }
      if (pl[i] !== null && !isNa(atr[i])) {
        lo = { x1: i - P.len, y1: pl[i], pb: (atr[i] / P.len * P.mult) };
      }
      if (up) u[i] = up.y1 + up.pb * (i - up.x1);
      if (lo) l[i] = lo.y1 + lo.pb * (i - lo.x1);
      buy[i] = crossUp(X.C, u, i);
      sell[i] = crossDn(X.C, l, i);
    }
    return { u: u, l: l, buy: buy, sell: sell, up: up, lo: lo };
  }

  // ================================================================
  // MODULES
  // ================================================================
  var MODS = {};

  MODS.vol = function (X, P) {            // 4. Effective Volume Analyzer: see-through candles on high volume
    var ma = sma(X.V, P.maLen), hv = [], i, base;
    for (i = 0; i < X.n; i++) {
      if (!isNa(ma[i]) && X.V[i] > ma[i] * P.mult) {
        base = X.C[i] >= X.O[i] ? P.upCol : P.dnCol;
        hv.push({ body: rgba(base, P.op), edge: rgba(base, P.edgeOp) });
      } else hv.push(null);
    }
    X.hv = hv;
  };

  MODS.ema = function (X, P) {            // 1. EMAs
    for (var k = 1; k <= 5; k++) {
      if (P['show' + k]) lineSer('ema' + k, ema(X.C, P['len' + k]), P['col' + k], P.op, P.width, P.style);
    }
  };

  MODS.bb = function (X, P) {             // 2. Bollinger Bands
    var src = srcOf(X, P.src), basis = sma(src, P.len), sd = stdev(src, P.len), up = [], lo = [], i;
    for (i = 0; i < X.n; i++) {
      if (isNa(basis[i])) { up.push(null); lo.push(null); }
      else { up.push(basis[i] + P.mult * sd[i]); lo.push(basis[i] - P.mult * sd[i]); }
    }
    basis = shiftBy(basis, P.offset); up = shiftBy(up, P.offset); lo = shiftBy(lo, P.offset);
    if (P.showBasis) lineSer('bbB', basis, P.basisCol, P.op, P.width, P.style);
    if (P.showUp) lineSer('bbU', up, P.upCol, P.op, P.width, P.style);
    if (P.showLo) lineSer('bbL', lo, P.loCol, P.op, P.width, P.style);
    if (P.fillOn && P.showUp && P.showLo) DR.fills.push({ a: up, b: lo, col: rgba(P.fillCol, P.fillOp) });
  };

  MODS.sr = function (X, P) {             // 3. Dynamic S/R (highest high / lowest low of the lookback) - price lines
    var n = X.n, from = Math.max(0, n - P.lookback), h = -Infinity, l = Infinity, i;
    for (i = from; i < n; i++) { h = Math.max(h, X.H[i]); l = Math.min(l, X.L[i]); }
    if (P.showRes) priceLine(h, P.labels ? 'R1: ' + h.toFixed(2) : '', P.resCol, P.op, P.width, P.style);
    if (P.showSup) priceLine(l, P.labels ? 'S1: ' + l.toFixed(2) : '', P.supCol, P.op, P.width, P.style);
  };

  MODS.lux = function (X, P) {            // 5. Lux Trendlines (latest pair, extended to the last bar) + B / S
    var L = X.lux, n = X.n;
    if (P.showUp && L.up) rawSer('luxU', [{ i: L.up.x1, v: L.up.y1 }, { i: n - 1, v: L.u[n - 1] }], P.upCol, P.op, P.width, P.style);
    if (P.showDn && L.lo) rawSer('luxL', [{ i: L.lo.x1, v: L.lo.y1 }, { i: n - 1, v: L.l[n - 1] }], P.dnCol, P.op, P.width, P.style);
    DR.ext = DR.ext || [];   // 'Extend Trendlines to the Right': the same line continued to the right edge of the chart (drawn on the overlay canvas)
    if (P.extend) {
      if (P.showUp && L.up) DR.ext.push({ x1: L.up.x1, y1: L.up.y1, pb: L.up.pb, col: rgba(P.upCol, P.op), w: P.width, dash: P.style });
      if (P.showDn && L.lo) DR.ext.push({ x1: L.lo.x1, y1: L.lo.y1, pb: L.lo.pb, col: rgba(P.dnCol, P.op), w: P.width, dash: P.style });
    }
    if (P.showSig) {
      for (var i = 0; i < n; i++) {
        if (L.buy[i]) mark(i, 'belowBar', 'arrowUp', '#12A79D', 'B', 0.8);
        if (L.sell[i]) mark(i, 'aboveBar', 'arrowDown', '#F23645', 'S', 0.8);
      }
    }
  };

  function levelLines(X, pv) {            // shared by Traditional Pivots
    var pp = [], r1 = [], r2 = [], r3 = [], s1 = [], s2 = [], s3 = [], i, h, l, c, p, rg;
    for (i = 0; i < X.n; i++) {
      h = pv.h[i]; l = pv.l[i]; c = pv.c[i];
      if (isNa(h)) { pp.push(null); r1.push(null); r2.push(null); r3.push(null); s1.push(null); s2.push(null); s3.push(null); continue; }
      p = (h + l + c) / 3; rg = h - l;
      pp.push(p); r1.push(2 * p - l); r2.push(p + rg); r3.push(h + 2 * (p - l));
      s1.push(2 * p - h); s2.push(p - rg); s3.push(l - 2 * (h - p));
    }
    return { pp: pp, r1: r1, r2: r2, r3: r3, s1: s1, s2: s2, s3: s3 };
  }

  MODS.pivots = function (X, P) {         // 6. Traditional Pivot Points
    var pv = prevSeries(X, P.tf), lv = levelLines(X, pv), o = { brk: pv.brk, far: true };
    if (P.onlyCur) Object.keys(lv).forEach(function (k) { lv[k] = onlyCurrent(lv[k], X, P.tf); });
    if (P.showP) lineSer('pvP'
