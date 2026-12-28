# -*- coding: utf-8 -*-
"""
8_beamer_contributions.py

Interactive HTML mirror of the beamer_countries report, in the dashboard's
sidebar + body layout.

Sidebar controls select a combination (Country / Category / Duration / Days).
The body then shows, for that combination:
  1. Fan chart (observed + ensemble forecast with 45/60/75/90% CI bands)
  2. Observations & forecast table (PDR + CI60 + CI90)
  3. Directional consensus heatmap (Up / Flat / Down)
  4. Grade-level Delinquency Rate and Contributions table

Output: output/beamer_dashboard.html
"""
from __future__ import annotations

import os
import json
from pathlib import Path

import pandas as pd
import numpy as np

# ─── Paths (mirror 1_Run_pipeline.py conventions) ────────────────────────────
# Local / notebook run: Data/data, output and selected_variables.json all live
# inside this package folder (0_Pipeline_Cradel). On SageMaker Processing the
# standard input/output mounts are used instead.
_HERE = Path(__file__).resolve().parent
_CWD = Path.cwd()


def _find(rel, candidates):
    """Return the first existing path for `rel` among candidate base dirs,
    else fall back to the first candidate (so error messages are sensible)."""
    for base in candidates:
        p = base / rel
        if p.exists():
            return p
    return candidates[0] / rel


# Search order covers: run from the package dir (notebook `!python ...`),
# run from a parent dir, or the old layout with Data/ in the parent.
_BASES = [_HERE, _CWD, _HERE.parent, _CWD.parent]

OUTPUT_DIR = _HERE / "output"
CONFIG_DIR = _HERE
if os.path.exists('/opt/ml/processing'):
    # SageMaker Processing standard mounts
    DELQ_PATH = Path('/opt/ml/processing/input/data') / "Delinquency_rate.csv"
    VARS_PATH = Path('/opt/ml/processing/input/config') / "selected_variables.json"
    OUTPUT_DIR = Path('/opt/ml/processing/output')
    FC_PATH = OUTPUT_DIR / "ensemble_forecast.csv"
    TBL_PATH = OUTPUT_DIR / "ensemble_table.csv"
    HM_PATH = OUTPUT_DIR / "directional_heatmap.csv"
else:
    # Local / notebook run: locate inputs wherever they actually are.
    DELQ_PATH = _find(Path("Data") / "data" / "Delinquency_rate.csv", _BASES)
    VARS_PATH = _find("selected_variables.json", _BASES)
    FC_PATH = _find(Path("output") / "ensemble_forecast.csv", _BASES)
    TBL_PATH = _find(Path("output") / "ensemble_table.csv", _BASES)
    HM_PATH = _find(Path("output") / "directional_heatmap.csv", _BASES)
    # Write next to the forecast CSVs so the dashboard lands beside the data.
    OUTPUT_DIR = FC_PATH.parent

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_PATH = OUTPUT_DIR / "beamer_dashboard.html"

# Keep in sync with 1_Run_pipeline.py: the latest delinquency month is usually
# still open, so the "latest available data" is the second-to-last period (T-1).
DROP_LAST_PERIOD = True

COUNTRY_NAMES = {'FR': 'France', 'CA': 'Canada', 'US': 'United States',
                 'UK': 'United Kingdom', 'JP': 'Japan', 'DE': 'Germany'}

GRADE_ORDER = ['Grade 1', 'Grade 2', 'Grade 3', 'Grade 4', 'Grade 5',
               'Grade 6', 'Grade 7', 'Grade 11', 'Grade 99', 'Ungraded']

# Intuitive macro names (same as beamer_countries)
_SHORT_NAMES = {
    'C132CC': 'Cons. Confidence', 'C132LBIE': 'Inflation Exp.',
    'I132CLFS': 'Fin. Stress', 'I132HBTN': 'Revolving Rate',
    'I132CUTN': 'ECB Repos', 'C132BRC': 'Retail Conf.',
    'FRSELRM': 'Unemployment', 'C132ROI': 'Retail Sales',
    'N132VB': 'Biz Climate', 'V132CSS': 'Systemic Stress',
    'C132LCZR': 'CPI Transport', 'FRNFRHC': 'Cons. Credit Rate',
    'I132HDTT': 'Cons. Credit O/S', 'I132HOTT': 'HH Loans Rate',
    'I132HHTT': 'Mortgage Rate', 'N132VKCO': 'TIGER Comp.',
    'D7G7': 'Bank Rate', 'IUMBEDR': 'Base Rate',
    'UGFCI': 'Fin. Cond. Idx', 'I112CLFS': 'Fin. Stress',
    'C112ROI': 'Retail Sales', 'C112LCR': 'CLI Cons. Conf',
    'UNBRSSM': 'Insolvencies', 'N112VKCO': 'TIGER Comp.',
    'LR': 'Unempl. Rate', 'USTMS': 'Mfg Sales',
    'FFED': 'Fed Funds', 'SCBS': 'Sr. Credit Surv.',
    'CSENT': 'Cons. Sentiment', 'CCIN': 'Cons. Confidence',
    'USRMS': 'Retail Sales', 'FLT': 'Fin. Stress',
    'N111VKCO': 'TIGER Comp.', 'C111LCR': 'CLI Cons. Conf',
    'S156DR': 'Ind. Production', 'S156FCC': 'Cons. Credit',
    'S156PCT': 'CPI Transport', 'S156ELUR': 'Unemployment',
    'C156LSSR': 'TSX Prices', 'N156VFK': 'TIGER Fin.',
    'N156VKCO': 'TIGER Comp.', 'N156FKAV': 'TSX Composite',
    'S156TRS': 'Trade Balance', 'S156RSI': 'Retail Sales',
    'S156PC': 'CPI', 'C156YHNS': 'Mfg Earnings',
    'N158PC': 'CPI', 'N158VKCO': 'TIGER Comp.',
    'N158VFK': 'TIGER Fin.', 'N158FKTX': 'Nikkei 225',
    'N158VLD': 'TIGER Demand', 'S158ELUR': 'Unemployment',
    'S158DM': 'Imports', 'C158LBCS': 'Biz Confidence',
    'C158CC': 'Cons. Confidence', 'C158ROI': 'Retail Sales',
    'C158LSSR': 'Share Prices', 'C158YHNS': 'Cash Earnings',
    'H158VCC': 'Cons. Credit',
}


def _name(code):
    return _SHORT_NAMES.get(code, code)


def _intuitive_winner(w):
    if not w or w in ('N/A', 'nan'):
        return 'N/A'
    if w in ('AR1_SA', 'AR1'):
        return 'AR(1)'
    parts = w.split('_', 1)
    if len(parts) < 2:
        return w
    return f"{parts[0]}({', '.join(_name(c) for c in parts[1].split('+'))})"


def grade_label(g):
    if g is None or (isinstance(g, float) and np.isnan(g)) or g in ('', 'nan', 'NaN', 0, '0'):
        return 'Ungraded'
    gi = int(g) if isinstance(g, (int, float)) and not np.isnan(g) else g
    if gi == 99:
        return 'Grade 99'
    if gi == 11:
        return 'Grade 11'
    return f'Grade {gi}'


def build_contributions(delq, country, category, duration, days):
    """Grade-level breakdown at the latest CLOSED date (T-1). Returns dict or None.

    The most recent delinquency month is usually still open, so — consistent
    with the forecast pipeline — we use the second-to-last period as 'latest'.
    """
    sub = delq[(delq['country'] == country) & (delq['category'] == category) &
               (delq['duration_months'] == duration) &
               (delq['enrollment_age_days'] == days)]
    if sub.empty:
        return None
    dates = sorted(sub['date'].dropna().unique())
    if DROP_LAST_PERIOD and len(dates) > 1:
        latest = dates[-2]
    elif dates:
        latest = dates[-1]
    else:
        return None
    period = sub[sub['date'] == latest]
    grade_map = {}
    for _, r in period.iterrows():
        g = grade_label(r['grade'])
        grade_map.setdefault(g, {'principal': 0.0, 'past_due': 0.0})
        grade_map[g]['principal'] += r['adjusted_principal_amount'] or 0.0
        grade_map[g]['past_due'] += r['past_due_amount'] or 0.0
    total_p = sum(v['principal'] for v in grade_map.values())
    total_pd = sum(v['past_due'] for v in grade_map.values())
    if total_p <= 0:
        return None
    rows = []
    for g, v in grade_map.items():
        share = v['principal'] / total_p * 100
        loss = round(v['past_due'] / v['principal'] * 100, 2) if v['principal'] > 0 else 0.0
        rows.append({'grade': g, 'share': share, 'loss_rate': loss,
                     'contribution': share * loss / 100.0})
    rows.sort(key=lambda r: GRADE_ORDER.index(r['grade'])
              if r['grade'] in GRADE_ORDER else len(GRADE_ORDER))
    return {
        'period': latest.strftime('%Y-%m'),
        'rows': rows,
        'total_loss': round(total_pd / total_p * 100, 2),
        'total_contrib': sum(r['contribution'] for r in rows),
    }


def country_ref_month(delq, country):
    """Fixed reference month for the Market Size panel: the last CLOSED month
    (T-1) across the WHOLE country. Using a single country-wide month keeps the
    'All Durations' total stable no matter which duration/days combo is picked
    (the panel is about origination volume in one month, not a combo's own
    last-available data point). Returns 'YYYY-MM' or None.
    """
    sub = delq[delq['country'] == country]
    months = sorted(sub['date'].dt.strftime('%Y-%m').dropna().unique())
    if not months:
        return None
    if DROP_LAST_PERIOD and len(months) > 1:
        return months[-2]
    return months[-1]


def build_market_size(delq, country, duration, period):
    """Retail vs Devices origination ($ principal) in a FIXED month `period`
    (YYYY-MM, the country-wide T-1), two views:

      - 'duration': everything that started that month at this DURATION
                    (all enrollment-age buckets), Retail vs Devices
      - 'country':  every product that started that month (all durations/days)

    Each view returns per-category principal ($) and share (%). Returns a dict
    or None when the month has no data.
    """
    month = delq[(delq['country'] == country) &
                 (delq['date'].dt.strftime('%Y-%m') == period)]
    if month.empty:
        return None

    def split(df):
        out = {}
        for cat in ('Retail', 'Devices'):
            d = df[df['category'] == cat]
            out[cat] = {'principal': float(d['adjusted_principal_amount'].sum())}
        total = sum(out[c]['principal'] for c in ('Retail', 'Devices'))
        for cat in ('Retail', 'Devices'):
            out[cat]['share'] = (out[cat]['principal'] / total * 100) if total > 0 else 0.0
        out['total'] = total
        return out

    dur_df = month[month['duration_months'] == duration]
    return {
        'period': period,
        'duration': split(dur_df),
        'country': split(month),
    }


def build_combo_payload(item, delq, fc, tbl, hm, obs_counts):
    """Assemble the full JSON payload for one combination."""
    country, category = item['country'], item['category']
    duration, days = item['duration'], item['days']

    m = ((fc['country'] == country) & (fc['category'] == category) &
         (fc['duration'] == duration) & (fc['days'] == days))
    fc_c = fc[m].sort_values('step')
    has_output = not fc_c.empty and str(fc_c.iloc[0].get('winner', 'nan')) not in ('nan', 'N/A', '')

    payload = {
        'country': country, 'country_name': COUNTRY_NAMES.get(country, country),
        'category': category, 'duration': duration, 'days': days,
        'has_output': bool(has_output),
        'n_obs': int(obs_counts.get((country, category, duration, days), 0)),
    }

    # Contributions (always try — grade data is independent of model output)
    payload['contrib'] = build_contributions(delq, country, category, duration, days)

    # Market size (Retail vs Devices origination $) anchored to a FIXED
    # country-wide reference month, so 'All Durations' stays constant across
    # combos and only the per-duration row changes.
    ref_month = country_ref_month(delq, country)
    payload['market'] = (build_market_size(delq, country, duration, ref_month)
                         if ref_month else None)

    # Variables list
    payload['vars'] = [f"{_name(v['short'])}(+{v['lag']})" for v in item.get('variables', [])]

    if not has_output:
        return payload

    # ── Fan chart data ──
    mt = ((tbl['country'] == country) & (tbl['category'] == category) &
          (tbl['duration'] == duration) & (tbl['days'] == days))
    tbl_c = tbl[mt]
    obs = tbl_c[tbl_c['type'] == 'observed'].sort_values('date').tail(18)
    fcs = tbl_c[tbl_c['type'] == 'forecast'].sort_values('date')

    payload['obs_dates'] = [pd.Timestamp(d).strftime('%Y-%m') for d in obs['date']]
    payload['obs_pdr'] = [round(float(v), 3) for v in obs['pdr']]

    fc_sorted = fc_c.sort_values('step')
    payload['fc_dates'] = [pd.Timestamp(d).strftime('%Y-%m') for d in fc_sorted['date']]
    payload['fc_mean'] = [round(float(v), 3) for v in fc_sorted['forecast']]
    for k in ['ci_45', 'ci_60', 'ci_75', 'ci_90']:
        payload[f'{k}_lower'] = [round(float(v), 3) for v in fc_sorted[f'{k}_lower']]
        payload[f'{k}_upper'] = [round(float(v), 3) for v in fc_sorted[f'{k}_upper']]

    # Winner / metrics
    r1 = fc_sorted.iloc[0]
    payload['winner'] = _intuitive_winner(str(r1.get('winner', 'N/A')))
    payload['winner_sse'] = round(float(r1.get('winner_sse', 0)), 4)
    payload['bench_sse'] = (round(float(r1['bench_sse']), 4)
                            if not pd.isna(r1.get('bench_sse', np.nan)) else None)
    payload['improvement'] = round(float(r1.get('improvement', 0)), 1)
    payload['winner_da'] = round(float(r1.get('winner_da', 0)), 1)
    payload['winner_tpr'] = round(float(r1.get('winner_tpr', 0)), 1)
    payload['n_models'] = int(r1.get('n_models', 0))

    # ── Directional heatmap ──
    mh = ((hm['country'] == country) & (hm['category'] == category) &
          (hm['duration'] == duration) & (hm['days'] == days))
    hm_c = hm[mh]
    hm_obs = hm_c[(hm_c['step'] == 1) & (~hm_c['is_forecast'])].sort_values('forecast_date').drop_duplicates('forecast_date', keep='last')
    hm_fc = hm_c[hm_c['is_forecast'] == True].sort_values('forecast_date')
    hm_all = pd.concat([hm_obs, hm_fc]).sort_values('forecast_date').tail(15)
    payload['hm_dates'] = [pd.Timestamp(d).strftime("%b'%y") for d in hm_all['forecast_date']]
    payload['hm_up'] = [round(float(v), 0) for v in hm_all['pct_up']]
    payload['hm_flat'] = [round(float(v), 0) for v in hm_all['pct_flat']]
    payload['hm_down'] = [round(float(v), 0) for v in hm_all['pct_down']]
    payload['hm_is_fc'] = [bool(v) for v in hm_all['is_forecast']]

    return payload


CSS = """
:root{--bg:#f5f7fb;--card:#ffffff;--ink:#121826;--muted:#657289;--line:#dbe3ef;
--blue:#1463ff;--blue2:#0f46bd;--green:#16a34a;--red:#dc2626;--shadow:0 10px 28px rgba(15,23,42,.08)}
*{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
html,body{height:100%;overflow-x:hidden}
.card{scroll-margin-top:86px}
body{font-family:Inter,'Segoe UI',Arial,sans-serif;background:var(--bg);color:var(--ink)}
.app{display:grid;grid-template-columns:270px 1fr;min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;background:linear-gradient(180deg,#fff 0%,#fbfcff 100%);
border-right:1px solid var(--line);padding:22px 18px;overflow-y:auto;z-index:10}
.logo .amazon{font-weight:900;font-size:22px;letter-spacing:-.06em;color:#111827}
.logo .smile{width:42px;height:5px;border-bottom:3px solid #ff9900;border-radius:0 0 55% 55%;transform:translateY(-3px)}
.logo .internal{font-size:10px;color:var(--muted);font-weight:700;margin-top:2px}
.section-title{font-size:11px;font-weight:950;color:#374151;letter-spacing:.10em;
text-transform:uppercase;margin:14px 0 10px;padding-top:10px;border-top:1px solid var(--line)}
.field{margin-bottom:10px}
.field label{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.08em;
color:var(--muted);font-weight:900;margin-bottom:4px}
.field select{width:100%;height:36px;border:1px solid #d4deec;background:#fff;border-radius:9px;
padding:6px 9px;color:#101827;font-weight:700;outline:none;font-size:12px;font-family:inherit}
.field select:focus{border-color:#93b7ff;box-shadow:0 0 0 3px rgba(20,99,255,.12)}
.nav-block{margin-top:40px;padding:16px 14px;background:linear-gradient(180deg,#eef4ff 0%,#f7faff 100%);
border:1px solid #dbe6ff;border-radius:14px}
.nav-title{font-size:11px;font-weight:950;color:#1d4ed8;letter-spacing:.12em;
text-transform:uppercase;margin-bottom:12px}
.nav-list{list-style:none;display:flex;flex-direction:column;gap:8px;padding:0;margin:0}
.nav-list li{margin:0}
.nav-item{display:flex;align-items:center;gap:9px;padding:10px 12px;border-radius:10px;
font-size:12.5px;font-weight:800;color:#0f2a6b;text-decoration:none;cursor:pointer;
background:#fff;border:1px solid #dbe6ff;transition:all .15s}
.nav-item::before{content:"";width:8px;height:8px;border-radius:50%;background:#1d4ed8;flex:0 0 auto}
.nav-item:hover{border-color:#7ea6ff;color:#0a1f52;transform:translateX(2px)}
.nav-item.active{color:#0a1f52;border-color:#1d4ed8;box-shadow:0 0 0 2px rgba(29,78,216,.25)}
.topbar{height:70px;display:flex;align-items:center;justify-content:space-between;
padding:16px 26px;border-bottom:1px solid var(--line);background:rgba(255,255,255,.88);
backdrop-filter:blur(8px);position:sticky;top:0;z-index:5}
.title h1{font-size:21px;letter-spacing:-.03em;font-weight:800}
.breadcrumb{margin-top:3px;font-size:12px;color:var(--muted);font-weight:700}
.breadcrumb span{color:var(--blue)}
.top-pill{border:1px solid var(--line);border-radius:9px;background:#fff;padding:7px 12px;font-size:11px;font-weight:800}
.content{padding:22px 26px 30px;max-width:1100px;margin:0 auto}
.card h2{text-align:center}
.card .sub{text-align:center}
.metrics-row{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);padding:14px 15px}
.kpi-title{font-size:10px;font-weight:850;color:#374151;margin-bottom:6px;text-transform:uppercase;letter-spacing:.05em}
.kpi-value{font-size:22px;font-weight:950;letter-spacing:-.04em}
.row-2{display:grid;grid-template-columns:3fr 2fr;gap:16px;margin-bottom:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);padding:18px;transition:box-shadow .3s,border-color .3s}
.card.flash{border-color:#1d4ed8;box-shadow:0 0 0 3px rgba(29,78,216,.18),var(--shadow)}
.card h2{font-size:14px;letter-spacing:-.01em;font-weight:800;margin-bottom:2px}
.card .sub{font-size:11px;color:var(--muted);font-weight:650;margin-bottom:6px}
.chart{width:100%}
.varline{font-size:11px;color:var(--muted);font-weight:700;margin-bottom:14px}
.mini-table{width:100%;border-collapse:separate;border-spacing:0;font-size:11px;border-radius:10px;overflow:hidden;border:1px solid #e2e8f0;margin-top:8px}
.mini-table th{background:#fff;color:#0f172a;padding:9px 12px;font-size:10px;letter-spacing:.02em;
font-weight:800;border-bottom:2px solid #0f172a;text-align:center}
.mini-table th.corner{border-bottom:2px solid #0f172a}
.mini-table th.fc-head{color:#dc2626;border-bottom:2px solid #dc2626}
.mini-table th.fc-col{background:rgba(220,38,38,0.06)}
.mini-table td.fc-col{background:rgba(220,38,38,0.06)}
.mini-table td{padding:7px 12px;border-bottom:1px solid #f1f5f9;text-align:center;font-weight:700;color:#334155}
.mini-table td:first-child{text-align:left;font-weight:800;color:#1e293b}
.mini-table tbody tr:last-child td{border-bottom:2px solid #0f172a}
.mini-table .highlight-yellow{background:rgba(239,68,68,0.06)}
.mini-table .total-row{font-weight:900;background:#f8fafc;border-top:2px solid #1e3a5f}
.mini-table .total-row td{color:#0f172a}
.fc-cell{color:#dc2626;font-weight:800}
.mini-table tr.ci-row td{color:#dc2626;font-weight:800}
.dc-table{width:100%;border-collapse:collapse;font-size:11px;margin-top:8px;background:#fff}
.dc-table th{padding:6px 8px;font-size:9px;font-weight:800;color:#111;text-align:center;
border:1px solid #111;background:#fff;text-transform:uppercase;letter-spacing:.04em}
.dc-table th:first-child{border:none;background:#fff}
.dc-table td{padding:6px 8px;text-align:center;color:#111;border:1px solid #111;background:#fff}
.dc-table td:first-child{text-align:left;font-weight:800;border:none;text-transform:uppercase;font-size:9px;letter-spacing:.04em}
.dc-table .fc-sep{border-left:2px dashed #111}
.dc-table td.fc-col{background:rgba(220,38,38,0.06)}
.dc-table th.fc-col{background:rgba(220,38,38,0.06)}
.dc-table tr.dc-label td{border:none;padding:2px 8px}
.dc-table tr.dc-label td.fc-label{color:#dc2626;font-weight:900;font-size:10px;
letter-spacing:.12em;text-align:center;text-transform:uppercase}
.contrib-wrap{max-width:560px;margin:0 auto}
/* Contributions + Category Shares: two equal-height panels side by side */
.contrib-row{display:grid;grid-template-columns:minmax(0,3fr) minmax(260px,1.6fr);
gap:16px;align-items:stretch;margin-bottom:16px}
.contrib-row .card{min-width:0}
/* Group header rows inside the Category Shares mini-table */
.mini-table tr.grp-row td{background:#f1f5f9;color:#0f172a;font-weight:900;
text-transform:uppercase;font-size:9px;letter-spacing:.06em;text-align:left;
padding:7px 12px;border-bottom:1px solid #e2e8f0}
.nodata{color:#999;text-align:center;padding:40px;font-size:13px}
.footer{display:flex;justify-content:space-between;margin-top:20px;padding-top:14px;
border-top:1px solid var(--line);color:#64748b;font-size:11px}

/* ── Responsive: hamburger toggle (hidden on desktop) ── */
.menu-toggle{display:none;align-items:center;justify-content:center;width:40px;height:40px;
border:1px solid var(--line);border-radius:10px;background:#fff;cursor:pointer;font-size:18px;
color:#0f172a;line-height:1}
.sidebar-backdrop{display:none;position:fixed;inset:0;background:rgba(15,23,42,.45);z-index:20}

/* ── Laptops / small desktops ── */
@media(max-width:1200px){.app{grid-template-columns:240px 1fr}}

/* ── Tablets: collapse sidebar into a slide-in drawer ── */
@media(max-width:900px){
  .app{grid-template-columns:1fr}
  .sidebar{position:fixed;top:0;left:0;width:280px;max-width:82vw;height:100vh;
    transform:translateX(-100%);transition:transform .28s ease;box-shadow:0 12px 40px rgba(15,23,42,.22);z-index:30}
  .sidebar.open{transform:translateX(0)}
  .sidebar-backdrop.show{display:block}
  .menu-toggle{display:inline-flex}
  .metrics-row{grid-template-columns:repeat(3,1fr)}
  .row-2{grid-template-columns:1fr}
  .content{padding:18px 16px 26px}
  .topbar{padding:12px 16px;height:auto;gap:12px}
  .title h1{font-size:18px}
  .contrib-row{grid-template-columns:1fr}
}

/* ── Phones ── */
@media(max-width:560px){
  .metrics-row{grid-template-columns:repeat(2,1fr)}
  .title h1{font-size:16px}
  .breadcrumb{font-size:11px}
  .top-pill{font-size:10px;padding:6px 9px}
  .card{padding:14px}
  .card h2{font-size:13px}
  .footer{flex-direction:column;gap:6px;text-align:center}
  .mini-table th,.mini-table td{padding:6px 8px;font-size:10px}
}
"""


JS = r"""
const $=id=>document.getElementById(id);
const cfg={responsive:true,displayModeBar:false};
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const MONFULL=['January','February','March','April','May','June','July','August','September','October','November','December'];
// '2025-06' -> "Jun'25"
function monLabel(ym){const [y,m]=ym.split('-');return MON[(+m)-1]+"'"+y.slice(2);}
// '2026-05' -> "May 2026"
function monFull(ym){const [y,m]=ym.split('-');return MONFULL[(+m)-1]+' '+y;}

function comboKey(c,cat,d,dy){return c+'|'+cat+'|'+d+'|'+dy;}

// Slide-in sidebar for tablet/phone. `force` optionally sets open/closed.
function toggleSidebar(force){
  const sb=$('sidebar'),bd=$('sidebarBackdrop');
  if(!sb) return;
  const open=(force===undefined)?!sb.classList.contains('open'):force;
  sb.classList.toggle('open',open);
  if(bd) bd.classList.toggle('show',open);
}

function goSection(ev,id){
  if(ev) ev.preventDefault();
  document.querySelectorAll('.nav-item').forEach(a=>a.classList.remove('active'));
  const link=document.querySelector('.nav-item[data-target="'+id+'"]');
  if(link) link.classList.add('active');
  const card=$(id);
  if(!card) return;
  toggleSidebar(false); // close drawer after navigating on mobile
  card.scrollIntoView({behavior:'smooth',block:'start'});
  // brief highlight
  card.classList.add('flash');
  setTimeout(()=>card.classList.remove('flash'),900);
}

function init(){
  // Populate country from available combos
  const countries=[...new Set(DATA.map(p=>p.country))];
  $('fCountry').innerHTML=countries.map(c=>{
    const nm=DATA.find(p=>p.country===c).country_name;
    return '<option value="'+c+'">'+nm+'</option>';}).join('');
  $('fCountry').onchange=()=>{populateCategory();populateDuration();populateDays();draw();};
  $('fCategory').onchange=()=>{populateDuration();populateDays();draw();};
  $('fDuration').onchange=()=>{populateDays();draw();};
  $('fDays').onchange=draw;
  populateCategory();populateDuration();populateDays();draw();
}
function populateCategory(){
  const c=$('fCountry').value;
  const cats=[...new Set(DATA.filter(p=>p.country===c).map(p=>p.category))];
  // Always list Retail first, then the rest alphabetically.
  cats.sort((a,b)=>(a==='Retail'?-1:b==='Retail'?1:a.localeCompare(b)));
  $('fCategory').innerHTML=cats.map(x=>'<option>'+x+'</option>').join('');
}
function populateDuration(){
  const c=$('fCountry').value,cat=$('fCategory').value;
  const ds=[...new Set(DATA.filter(p=>p.country===c&&p.category===cat).map(p=>p.duration))].sort((a,b)=>a-b);
  $('fDuration').innerHTML=ds.map(x=>'<option value="'+x+'">'+x+' months</option>').join('');
}
function populateDays(){
  const c=$('fCountry').value,cat=$('fCategory').value,d=+$('fDuration').value;
  const dys=[...new Set(DATA.filter(p=>p.country===c&&p.category===cat&&p.duration===d).map(p=>p.days))].sort((a,b)=>a-b);
  $('fDays').innerHTML=dys.map(x=>'<option value="'+x+'">'+x+' days</option>').join('');
}
function current(){
  const c=$('fCountry').value,cat=$('fCategory').value,d=+$('fDuration').value,dy=+$('fDays').value;
  return DATA.find(p=>p.country===c&&p.category===cat&&p.duration===d&&p.days===dy);
}

function draw(){
  let p=current();
  // Selector state can momentarily point at a combo that doesn't exist right
  // after changing Country/Category/Duration (e.g. old 'days' not valid for the
  // new duration). Fall back to the first matching combo so we never leave a
  // stale "Insufficient data" message from a previously viewed combo on screen.
  if(!p){
    const c=$('fCountry').value,cat=$('fCategory').value,d=+$('fDuration').value;
    p=DATA.find(x=>x.country===c&&x.category===cat&&x.duration===d)
      ||DATA.find(x=>x.country===c&&x.category===cat)
      ||DATA.find(x=>x.country===c);
    if(!p) return;
  }
  $('bcCombo').textContent=p.country_name+' / '+p.category+' / '+p.duration+'M / '+p.days+'d';
  // Latest observed data month (from contributions, else last observed fan point)
  let latestYM='';
  if(p.contrib&&p.contrib.period) latestYM=p.contrib.period;
  else if(p.has_output&&p.obs_dates.length) latestYM=p.obs_dates[p.obs_dates.length-1];
  $('latestPill').textContent=latestYM?('Latest data: '+monFull(latestYM)):'Latest data';
  // Model-dependent panels: show the chart when there is forecast output,
  // otherwise keep the card visible with a "No data available" message.
  $('cardFan').style.display='';
  $('cardObs').style.display='';
  $('cardHeat').style.display='';
  // Always wipe the containers first. Plotly.newPlot() does NOT remove a stray
  // "Insufficient data" <p> left in #chartFan by a previous combo — it just
  // draws the chart above it — so the message would linger. Purge/clear here.
  if(window.Plotly) Plotly.purge('chartFan');
  $('chartFan').innerHTML='';
  $('obsTable').innerHTML='';
  $('chartHeat').innerHTML='';
  const noData='<p class="nodata">Insufficient data to produce a forecast for this combination</p>';
  if(p.has_output){
    drawFan(p);drawObsTable(p);drawHeatmap(p);
  }else{
    $('chartFan').innerHTML=noData;
    $('obsTable').innerHTML=noData;
    $('chartHeat').innerHTML=noData;
  }
  drawContrib(p);
  drawShares(p);
}
"""


JS2 = r"""
function drawFan(p){
  const lastObsD=p.obs_dates[p.obs_dates.length-1];
  const lastObsV=p.obs_pdr[p.obs_pdr.length-1];
  const fcD=[lastObsD].concat(p.fc_dates);
  const mean=[lastObsV].concat(p.fc_mean);
  const ciColors={ci_90:'#FFEBEE',ci_75:'#FFCDD2',ci_60:'#EF9A9A',ci_45:'#E53935'};
  const ciLabels={ci_90:'90% CI',ci_75:'75% CI',ci_60:'60% CI',ci_45:'45% CI'};
  const traces=[];
  const nan=[null];
  // 1) Observed (legend entry: blue line)
  traces.push({x:p.obs_dates,y:p.obs_pdr,mode:'lines',name:'<b>Observed</b>',
    customdata:p.obs_dates.map(monLabel),
    line:{color:'#0047FF',width:2.5},
    hovertemplate:'%{customdata} · %{y:.2f}<extra>Observed</extra>'});
  // 2) Legend-only swatches for the CI bands (filled squares), order 90 -> 45
  ['ci_90','ci_75','ci_60','ci_45'].forEach(k=>{
    traces.push({x:nan,y:nan,mode:'markers',name:'<b>'+ciLabels[k]+'</b>',
      marker:{symbol:'square',size:14,color:ciColors[k]},hoverinfo:'skip',showlegend:true});
  });
  // 3) Actual CI fills (not in legend), widest first so narrower ones sit on top
  ['ci_90','ci_75','ci_60','ci_45'].forEach(k=>{
    const lo=[lastObsV].concat(p[k+'_lower']);
    const hi=[lastObsV].concat(p[k+'_upper']);
    traces.push({x:fcD,y:hi,mode:'lines',line:{width:0},showlegend:false,hoverinfo:'skip'});
    traces.push({x:fcD,y:lo,mode:'lines',line:{width:0},fill:'tonexty',fillcolor:ciColors[k],
      showlegend:false,hoverinfo:'skip'});
  });
  // 4) Ensemble Forecast (legend entry: dashed red line with marker)
  traces.push({x:fcD,y:mean,mode:'lines+markers',name:'<b>Ensemble Forecast</b>',
    customdata:fcD.map(monLabel),
    line:{color:'#B71C1C',width:2.5,dash:'dash'},
    marker:{size:7,color:'#B71C1C',line:{color:'#fff',width:1.5}},
    hovertemplate:'%{customdata} · %{y:.2f}<extra>Forecast</extra>'});
  // Last observed point highlighted in blue (not in legend)
  traces.push({x:[lastObsD],y:[lastObsV],mode:'markers',name:'Last observed',
    customdata:[monLabel(lastObsD)],
    marker:{size:8,color:'#0047FF',line:{color:'#fff',width:1.5}},showlegend:false,
    hovertemplate:'%{customdata} · %{y:.2f}<extra>Last observed</extra>'});
  const midFcD=p.fc_dates[Math.floor((p.fc_dates.length-1)/2)]||p.fc_dates[p.fc_dates.length-1];
  const layout={margin:{t:16,l:45,r:20,b:60},paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'#fff',
    font:{family:'Inter',size:10,color:'#334155'},
    xaxis:{gridcolor:'#edf2f7',tickfont:{size:10,weight:700}},
    yaxis:{title:{text:'<b>PDR (%)</b>'},gridcolor:'#edf2f7',hoverformat:'.2f',tickfont:{size:10,weight:700}},
    legend:{orientation:'h',x:0.5,y:-0.22,xanchor:'center',yanchor:'top',font:{size:10,weight:700}},
    height:340,
    shapes:[{type:'line',x0:lastObsD,x1:lastObsD,yref:'paper',y0:0,y1:1,
      line:{color:'#757575',width:1,dash:'dash'}}],
    annotations:[{x:midFcD,y:1.0,xref:'x',yref:'paper',yanchor:'bottom',showarrow:false,
      text:'<b>FORECAST</b>',font:{size:11,color:'#B71C1C'}}]};
  Plotly.newPlot('chartFan',traces,layout,cfg);
}

function drawObsTable(p){
  const NOBS=10;
  const obsD=p.obs_dates.slice(-NOBS),obsV=p.obs_pdr.slice(-NOBS);
  let head='<tr><th class="corner"></th>';
  obsD.forEach(d=>head+='<th>'+monLabel(d)+'</th>');
  p.fc_dates.forEach(d=>head+='<th class="fc-head fc-col">'+monLabel(d)+'</th>');
  head+='</tr>';
  let pdr='<tr><td>PDR</td>';
  obsV.forEach(v=>pdr+='<td>'+v.toFixed(2)+'</td>');
  p.fc_mean.forEach(v=>pdr+='<td class="fc-col" style="color:#dc2626;font-weight:800">'+v.toFixed(2)+'</td>');
  pdr+='</tr>';
  const ciRow=(label,lo,hi)=>{
    let row='<tr class="ci-row"><td>'+label+'</td>';
    obsD.forEach(()=>row+='<td></td>');
    p.fc_dates.forEach((d,i)=>row+='<td class="fc-col">['+lo[i].toFixed(1)+','+hi[i].toFixed(1)+']</td>');
    return row+'</tr>';
  };
  let body=pdr;
  body+=ciRow('CI45',p.ci_45_lower,p.ci_45_upper);
  body+=ciRow('CI60',p.ci_60_lower,p.ci_60_upper);
  body+=ciRow('CI75',p.ci_75_lower,p.ci_75_upper);
  body+=ciRow('CI90',p.ci_90_lower,p.ci_90_upper);
  $('obsTable').innerHTML='<table class="mini-table"><thead>'+head+'</thead><tbody>'+body+'</tbody></table>';
}

function drawHeatmap(p){
  if(!p.hm_dates.length){$('cardHeat').style.display='none';return;}
  // Colorless grid (white background, black text; bold when >50%),
  // dashed vertical separator before the first forecast column.
  const fcIdx=p.hm_is_fc.indexOf(true);
  const nFc=p.hm_is_fc.filter(Boolean).length;
  const nObs=p.hm_dates.length-nFc;
  // Top label row: blank over the observed span, "FORECAST" over the forecast span
  let labelRow='<tr class="dc-label"><td></td>';
  if(fcIdx>0 && nFc>0){
    labelRow+='<td colspan="'+nObs+'"></td>';
    labelRow+='<td colspan="'+nFc+'" class="fc-label fc-sep">FORECAST</td>';
  } else {
    labelRow+='<td colspan="'+p.hm_dates.length+'"></td>';
  }
  labelRow+='</tr>';
  let head='<tr><th></th>';
  p.hm_dates.forEach((d,i)=>{
    let cls=[];
    if(i===fcIdx) cls.push('fc-sep');
    if(p.hm_is_fc[i]) cls.push('fc-col');
    const clsAttr=cls.length?(' class="'+cls.join(' ')+'"'):'';
    head+='<th'+clsAttr+'>'+d+'</th>';
  });
  head+='</tr>';
  const rows=[['Up',p.hm_up],['Flat',p.hm_flat],['Down',p.hm_down]];
  let body='';
  rows.forEach(([label,vals])=>{
    body+='<tr><td>'+label+'</td>';
    vals.forEach((v,i)=>{
      const isFc=p.hm_is_fc[i];
      let cls='dc';
      if(i===fcIdx) cls+=' fc-sep';
      if(isFc) cls+=' fc-col';
      const bold=v>50?'font-weight:900':'font-weight:600';
      body+='<td class="'+cls+'" style="'+bold+'">'+v.toFixed(0)+'%</td>';
    });
    body+='</tr>';
  });
  $('chartHeat').innerHTML='<table class="dc-table"><thead>'+labelRow+head+'</thead><tbody>'+body+'</tbody></table>';
}

// Compact currency: $1.2M, $840K, $2.1B
function money(v){
  const a=Math.abs(v);
  if(a>=1e9) return '$'+(v/1e9).toFixed(1)+'B';
  if(a>=1e6) return '$'+(v/1e6).toFixed(1)+'M';
  if(a>=1e3) return '$'+(v/1e3).toFixed(0)+'K';
  return '$'+v.toFixed(0);
}

function drawContrib(p){
  const c=p.contrib;
  if(!c){$('contribTable').innerHTML='<p class="nodata">No grade data</p>';$('contribTitle').textContent=p.country_name+': Delinquency Rate and Contributions ('+p.category+', '+p.duration+' months)';return;}
  $('contribTitle').textContent=p.country_name+': Delinquency Rate and Contributions ('+p.category+', '+p.duration+' months, '+c.period+')';
  const maxC=Math.max(...c.rows.map(r=>r.contribution));
  let body='';
  c.rows.forEach(r=>{
    const hl=(r.contribution===maxC&&r.contribution>0)?' class="highlight-yellow"':'';
    body+='<tr'+hl+'><td>'+r.grade+'</td><td>'+r.share.toFixed(2)+'</td><td>'+r.loss_rate.toFixed(2)+'</td><td>'+r.contribution.toFixed(2)+'</td></tr>';
  });
  body+='<tr class="total-row"><td>Total</td><td>100.00</td><td>'+c.total_loss.toFixed(2)+'</td><td>'+c.total_contrib.toFixed(2)+'</td></tr>';
  $('contribTable').innerHTML='<table class="mini-table"><thead><tr><th>Grade</th><th>Share (%)</th><th>Delinquency Rate (%)</th><th>Contribution (%)</th></tr></thead><tbody>'+body+'</tbody></table>';
}

function drawShares(p){
  const w=p.market;
  if(!w){$('sharesTable').innerHTML='<p class="nodata">No market data</p>';$('sharesTitle').textContent=p.country_name+': Market Size';return;}
  $('sharesTitle').textContent=p.country_name+': Market Size ('+monFull(w.period)+')';
  const group=(view,label)=>{
    const R=view.Retail||{principal:0,share:0}, D=view.Devices||{principal:0,share:0};
    return '<tr class="grp-row"><td colspan="3">'+label+'</td></tr>'
      +'<tr><td>Retail</td><td>'+R.share.toFixed(1)+'</td><td>'+money(R.principal)+'</td></tr>'
      +'<tr><td>Devices</td><td>'+D.share.toFixed(1)+'</td><td>'+money(D.principal)+'</td></tr>';
  };
  const body=group(w.duration,p.duration+' months')
            +group(w.country,'All Durations');
  $('sharesTable').innerHTML='<table class="mini-table"><thead><tr><th>Category</th><th>Share (%)</th><th>Principal ($)</th></tr></thead><tbody>'+body+'</tbody></table>';
}

window.onload=init;
"""


def build_html(data_json):
    script_open = "<script>"
    script_close = "<" + "/script>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AMP Ensemble Forecast — By Combination</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800;900&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js">{script_close}
<style>{CSS}</style></head>
<body>
<div class="app">
  <div class="sidebar-backdrop" id="sidebarBackdrop" onclick="toggleSidebar(false)"></div>
  <aside class="sidebar" id="sidebar">
    <div class="logo"><div class="amazon">amazon</div><div class="smile"></div>
      <div class="internal">CP Installments | Internal</div></div>
    <div class="section-title">Amazon Monthly Payment</div>
    <div class="field"><label>Country</label><select id="fCountry"></select></div>
    <div class="field"><label>Category</label><select id="fCategory"></select></div>
    <div class="field"><label>Duration</label><select id="fDuration"></select></div>
    <div class="field"><label>Enrollment Age (Days)</label><select id="fDays"></select></div>
    <div class="nav-block">
      <div class="nav-title">Sections</div>
      <ul class="nav-list">
        <li><a class="nav-item" data-target="cardFan" onclick="goSection(event,'cardFan')">Fan Chart</a></li>
        <li><a class="nav-item" data-target="cardObs" onclick="goSection(event,'cardObs')">Observations &amp; Forecast</a></li>
        <li><a class="nav-item" data-target="cardHeat" onclick="goSection(event,'cardHeat')">Directional Consensus</a></li>
        <li><a class="nav-item" data-target="cardContrib" onclick="goSection(event,'cardContrib')">Contributions</a></li>
        <li><a class="nav-item" data-target="cardShares" onclick="goSection(event,'cardShares')">Market Size</a></li>
      </ul>
    </div>
  </aside>
  <main class="main">
    <header class="topbar">
      <div style="display:flex;align-items:center;gap:12px;min-width:0">
        <button class="menu-toggle" id="menuToggle" onclick="toggleSidebar()" aria-label="Toggle menu">☰</button>
        <div class="title"><h1>AMP Forecast Report</h1>
          <div class="breadcrumb">Amazon Monthly Payment / <span id="bcCombo"></span></div></div>
      </div>
      <div class="top-pill" id="latestPill">Latest data</div>
    </header>
    <section class="content">
      <div class="card" id="cardFan">
        <h2>Fan Chart: Observed &amp; Ensemble Forecast</h2>
        <div id="chartFan" class="chart"></div>
      </div>
      <div class="card" id="cardObs">
        <h2>Observations &amp; Forecast</h2>
        <div class="sub">Forecast values and 45 / 60 / 75 / 90% confidence intervals in red</div>
        <div id="obsTable"></div>
      </div>
      <div class="card" id="cardHeat">
        <h2>Directional Consensus</h2>
        <div class="sub">Share of models projecting Up / Flat / Down each month</div>
        <div id="chartHeat" class="chart"></div>
      </div>
      <div class="contrib-row">
        <div class="card" id="cardContrib">
          <h2 id="contribTitle">Delinquency Rate and Contributions</h2>
          <div id="contribTable"></div>
        </div>
        <div class="card" id="cardShares">
          <h2 id="sharesTitle">Category Shares</h2>
          <div id="sharesTable"></div>
        </div>
      </div>
      <div class="footer">
        <span>Source: Haver Analytics &amp; AMP delinquency data. Data subject to revision.</span>
        <span>Ensemble Forecast Report | CP Installments</span>
      </div>
    </section>
  </main>
</div>
{script_open}
window.DATA={data_json};
{JS}
{JS2}
{script_close}
</body></html>"""


def main():
    print("Generating beamer dashboard HTML...")

    delq = pd.read_csv(DELQ_PATH)
    delq['date'] = pd.to_datetime(delq['vintage_month'], errors='coerce', utc=True)
    # Drop timezone so comparisons with tz-naive Timestamps work in every env
    # (SageMaker parses these as tz-aware; local as tz-naive).
    delq['date'] = delq['date'].dt.tz_localize(None)
    delq = delq[delq['date'].notna()].copy()

    fc = pd.read_csv(FC_PATH)
    tbl = pd.read_csv(TBL_PATH)
    hm = pd.read_csv(HM_PATH)

    # Selected-variables lookup (only to annotate variables where available)
    sel_vars = {}
    if VARS_PATH.exists():
        with open(VARS_PATH) as f:
            for s in json.load(f):
                sel_vars[(s['country'], s['category'], s['duration'], s['days'])] = s.get('variables', [])

    # ── Controls are driven by the delinquency DATABASE, restricted to the
    #    project's countries. Only combinations that have data appear in the
    #    selectors. ──
    ALLOWED_COUNTRIES = ['JP', 'US', 'CA', 'UK', 'FR']
    dq = delq[delq['date'] >= pd.Timestamp('2022-01-01')].copy()
    dq = dq[dq['country'].isin(ALLOWED_COUNTRIES)].copy()

    obs_counts = {}
    for _, grp in dq.groupby(['country', 'category', 'duration_months', 'enrollment_age_days']):
        r0 = grp.iloc[0]
        agg = grp.groupby('date').agg(principal=('adjusted_principal_amount', 'sum')).reset_index()
        agg = agg[agg['principal'] > 0]
        obs_counts[(r0['country'], r0['category'], int(r0['duration_months']),
                    int(r0['enrollment_age_days']))] = len(agg)

    # Combos shown in the selectors = every combination the pipeline was asked
    # to model (selected_variables.json), restricted to the project's countries.
    # Those that produced a valid forecast show the full report; those that were
    # in scope but yielded no model (insufficient data) still appear, with an
    # "insufficient data" message instead of being silently dropped.
    fc_valid = fc[fc['country'].isin(ALLOWED_COUNTRIES)].copy()
    fc_valid = fc_valid[~fc_valid['winner'].astype(str).isin(['nan', 'N/A', ''])]
    fc_combos = {(r['country'], r['category'], int(r['duration']), int(r['days']))
                 for _, r in fc_valid[['country', 'category', 'duration', 'days']]
                 .drop_duplicates().iterrows()}

    scope_combos = {k for k in sel_vars.keys() if k[0] in ALLOWED_COUNTRIES}
    combos = sorted(fc_combos | scope_combos, key=lambda x: (x[0], x[1], x[2], x[3]))

    payloads = []
    n_out = 0
    for country, category, duration, days in combos:
        item = {'country': country, 'category': category, 'duration': duration,
                'days': days, 'variables': sel_vars.get((country, category, duration, days), [])}
        p = build_combo_payload(item, delq, fc, tbl, hm, obs_counts)
        payloads.append(p)
        if p['has_output']:
            n_out += 1
    print(f"  {len(payloads)} combinations ({n_out} with model output)")

    # Default view: France / Retail / 4 months / 40 days. Move it to the front
    # so the dashboard opens on it (the JS selects the first combo on load).
    DEFAULT = ('FR', 'Retail', 4, 40)
    payloads.sort(key=lambda p: (p['country'], p['category'], p['duration'], p['days']) != DEFAULT)
    if payloads and (payloads[0]['country'], payloads[0]['category'],
                     payloads[0]['duration'], payloads[0]['days']) == DEFAULT:
        print(f"  Default combo set to {DEFAULT}")
    else:
        print(f"  WARNING: default combo {DEFAULT} not found; opening on first available")

    data_json = json.dumps(payloads, ensure_ascii=False)
    OUTPUT_PATH.write_text(build_html(data_json), encoding='utf-8')
    print(f"\n  Written: {OUTPUT_PATH}")
    print("DONE!")


if __name__ == '__main__':
    main()
