import os
import json
from datetime import datetime, timezone
import requests
import pandas as pd
import yfinance as yf

FRED_API_KEY = os.environ.get("FRED_API_KEY", "").strip()

# 10대 거시지표
MACRO_INDICATORS = [
    {"id": "INDPRO", "name": "산업생산"},
    {"id": "PAYEMS", "name": "비농업고용"},
    {"id": "UNRATE", "name": "실업률(역)"},
    {"id": "RSAFS", "name": "소매판매"},
    {"id": "UMCSENT", "name": "소비자심리"},
    {"id": "HOUST", "name": "주택착공"},
    {"id": "PERMIT", "name": "건축허가"},
    {"id": "DGORDER", "name": "내구재주문"},
    {"id": "T10Y2Y", "name": "장단기금리차"},
    {"id": "CPIAUCSL", "name": "소비자물가"},
]

# 미국 국채 수익률 곡선 (만기별 FRED 시리즈)
TREASURY_MATURITIES = [
    {"id": "DGS3MO", "label": "3M"},
    {"id": "DGS1", "label": "1Y"},
    {"id": "DGS2", "label": "2Y"},
    {"id": "DGS5", "label": "5Y"},
    {"id": "DGS7", "label": "7Y"},
    {"id": "DGS10", "label": "10Y"},
    {"id": "DGS20", "label": "20Y"},
    {"id": "DGS30", "label": "30Y"},
]

# 1. 주식 ETF: S&P 500 벤치마크(SPY) + SPDR (XL) 11개 전체 섹터
EQUITY_ETFS = [
    {"ticker": "SPY", "name": "S&P 500 지수", "phase": "시장 벤치마크", "is_benchmark": True},
    {"ticker": "XLK", "name": "기술", "phase": "상승기", "is_benchmark": False},
    {"ticker": "XLI", "name": "산업재", "phase": "상승기", "is_benchmark": False},
    {"ticker": "XLB", "name": "소재", "phase": "상승기", "is_benchmark": False},
    {"ticker": "XLY", "name": "임의소비재", "phase": "회복기", "is_benchmark": False},
    {"ticker": "XLF", "name": "금융", "phase": "회복기", "is_benchmark": False},
    {"ticker": "XLRE", "name": "부동산", "phase": "회복기", "is_benchmark": False},
    {"ticker": "XLC", "name": "커뮤니케이션", "phase": "상승기", "is_benchmark": False},
    {"ticker": "XLE", "name": "에너지", "phase": "하강기", "is_benchmark": False},
    {"ticker": "XLP", "name": "필수소비재", "phase": "하강기", "is_benchmark": False},
    {"ticker": "XLV", "name": "헬스케어", "phase": "수축기", "is_benchmark": False},
    {"ticker": "XLU", "name": "유틸리티", "phase": "수축기", "is_benchmark": False},
]

# 섹터 규모 폴백용 기본값 (단위: 십억 달러, B)
DEFAULT_SECTOR_MCAP_B = {
    "XLK": 17500.0,
    "XLF": 6950.0,
    "XLV": 5520.0,
    "XLY": 5470.0,
    "XLC": 4940.0,
    "XLI": 4260.0,
    "XLP": 3150.0,
    "XLE": 1790.0,
    "XLU": 1100.0,
    "XLRE": 1000.0,
    "XLB": 890.0,
}

# 2. 채권 ETF: iShares 미국 국채 시리즈 8종 전체
BOND_ETFS = [
    {"ticker": "SGOV", "name": "초단기 국채 (0~3개월)", "phase": "상승기·파킹"},
    {"ticker": "SHV", "name": "단기국고채 (1년 이하)", "phase": "상승기·파킹"},
    {"ticker": "SHY", "name": "단기 국채 (1~3년)", "phase": "하강기·수축기"},
    {"ticker": "IEI", "name": "중기 국채 (3~7년)", "phase": "하강기·수축기"},
    {"ticker": "IEF", "name": "중장기 국채 (7~10년)", "phase": "수축기"},
    {"ticker": "TLH", "name": "장기 국채 (10~20년)", "phase": "수축기"},
    {"ticker": "TLT", "name": "초장기 국채 (20년 이상)", "phase": "수축기"},
    {"ticker": "GOVT", "name": "전 만기 통합 (1~30년)", "phase": "수축기·분산"},
]

# 3. 원자재 ETF (기존 DB 시리즈 6종)
COMMODITY_ETFS = [
    {"ticker": "DBC", "name": "종합 원자재", "phase": "상승기"},
    {"ticker": "DBE", "name": "에너지 (원유·가스)", "phase": "상승기"},
    {"ticker": "DBO", "name": "WTI 원유", "phase": "상승기"},
    {"ticker": "DBB", "name": "산업용 금속 (구리·알루미늄)", "phase": "회복기"},
    {"ticker": "DBP", "name": "귀금속 (금·은)", "phase": "수축기·하강기"},
    {"ticker": "DBA", "name": "농산물 (곡물·소프트)", "phase": "하강기"},
]

# 4. 원자재-상세 ETF (분야별 규모 1위 정예 8종)
COMMODITY_DETAIL_ETFS = [
    {"ticker": "PDBC", "name": "종합 원자재 (AUM 1위)", "phase": "상승기"},
    {"ticker": "USO", "name": "WTI 원유 (AUM 1위)", "phase": "상승기"},
    {"ticker": "UNG", "name": "천연가스 (AUM 1위)", "phase": "상승기"},
    {"ticker": "GLD", "name": "금 현물 (AUM 1위)", "phase": "수축기·하강기"},
    {"ticker": "SLV", "name": "은 현물 (AUM 1위)", "phase": "하강기·수축기"},
    {"ticker": "CPER", "name": "구리 단일 (AUM 1위)", "phase": "회복기"},
    {"ticker": "DBB", "name": "비철금속 종합 (AUM 1위)", "phase": "회복기"},
    {"ticker": "DBA", "name": "농산물 종합 (AUM 1위)", "phase": "하강기"},
]

START_MONTH = "2018-07"


def fetch_fred_series(series_id: str, limit: int = 150) -> pd.Series:
    if not FRED_API_KEY:
        raise ValueError("FRED_API_KEY 환경 변수가 설정되지 않았습니다.")
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "sort_order": "desc",
        "limit": limit,
        "frequency": "m",
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    obs = resp.json().get("observations", [])
    records = {}
    for item in obs:
        val = item.get("value", ".")
        if val != ".":
            records[item["date"][:7]] = float(val)
    return pd.Series(records).sort_index()


def fetch_fred_daily_series(series_id: str, start_date: str = "2018-06-01") -> pd.Series:
    if not FRED_API_KEY:
        raise ValueError("FRED_API_KEY 환경 변수가 설정되지 않았습니다.")
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "observation_start": start_date,
        "sort_order": "asc",
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    obs = resp.json().get("observations", [])
    records = {}
    for item in obs:
        val = item.get("value", ".")
        if val != ".":
            records[item["date"]] = float(val)
    s = pd.Series(records)
    if len(s) > 0:
        s.index = pd.to_datetime(s.index)
        s = s.sort_index()
    return s


def fetch_krw_fallback_daily(start_date: str = "2018-06-01") -> pd.Series:
    try:
        hist = yf.Ticker("KRW=X").history(start=start_date, interval="1d")
        hist = hist.dropna(subset=["Close"])
        s = hist["Close"]
        s.index = pd.to_datetime(s.index.strftime("%Y-%m-%d"))
        return s[~s.index.duplicated(keep="last")].sort_index()
    except Exception:
        return pd.Series(dtype=float)


def get_value_as_of_date(daily_series: pd.Series, target_date_str: str):
    if daily_series is None or len(daily_series) == 0:
        return None
    target_dt = pd.to_datetime(target_date_str)
    valid = daily_series[daily_series.index <= target_dt]
    if len(valid) == 0:
        return float(daily_series.iloc[0])
    return float(valid.iloc[-1])


def get_curve_status(spread_10_2) -> dict:
    if spread_10_2 is None:
        return {"status": "데이터 확인 중", "color": "#64748B", "bg": "#F1F5F9"}
    if spread_10_2 < 0:
        return {"status": "장단기 역전", "color": "#DC2626", "bg": "#FEF2F2"}
    elif spread_10_2 < 0.5:
        return {"status": "커브 평탄화", "color": "#D97706", "bg": "#FFFBEB"}
    else:
        return {"status": "정상 우상향", "color": "#059669", "bg": "#ECFDF5"}


def map_dividend_date_to_cycle_month(div_dt) -> str:
    """
    실제 배당일(div_dt)을 앱의 매월 10일 기준일(YYYY-MM-10)에 매핑:
    - 해당 월 10일 이전(day <= 10) 배당 발생 -> 당월(YYYY-MM) 10일에 반영
    - 해당 월 10일 이후(day > 10, 예: 1월 30일, 4월 30일, 7월 31일, 10월 30일) 배당 발생
      -> 다음 달(YYYY-(MM+1)) 10일(2월 10일, 5월 10일, 8월 10일, 11월 10일)에 반영
    """
    y = div_dt.year
    m = div_dt.month
    if div_dt.day > 10:
        m += 1
        if m > 12:
            m = 1
            y += 1
    return f"{y:04d}-{m:02d}"


def fetch_monthly_etf_history(etf_list: list, current_ym: str) -> dict:
    etf_monthly = {}
    for etf in etf_list:
        ticker = etf["ticker"]
        try:
            t_obj = yf.Ticker(ticker)
            # 가격 변동을 왜곡하지 않는 실제 종가(auto_adjust=False) 및 실제 배당금(Dividends) 분리 조회
            daily_hist = t_obj.history(start="2018-05-01", interval="1d", auto_adjust=False)
            daily_hist = daily_hist.dropna(subset=["Close"])

            # 일봉에서 월말 종가 추출
            month_close_series = daily_hist["Close"].resample("ME").last().dropna()
            month_close_series.index = month_close_series.index.strftime("%Y-%m")
            month_close_series = month_close_series[~month_close_series.index.duplicated(keep="last")]
            pct = month_close_series.pct_change() * 100

            # 실제 배당 이벤트 추출 및 다음 10일 기준월(cycle_ym) 매핑
            div_by_cycle_ym = {}
            if "Dividends" in daily_hist.columns:
                div_events = daily_hist[daily_hist["Dividends"] > 0]
                for dt_idx, row in div_events.iterrows():
                    div_amt = float(row["Dividends"])
                    ex_px = float(row["Close"])
                    if div_amt <= 0 or ex_px <= 0:
                        continue
                    cycle_ym = map_dividend_date_to_cycle_month(dt_idx)
                    ex_date_str = dt_idx.strftime("%Y-%m-%d")
                    yield_pct = (div_amt / ex_px) * 100.0

                    if cycle_ym not in div_by_cycle_ym:
                        div_by_cycle_ym[cycle_ym] = {
                            "div_amount": 0.0,
                            "div_yield_pct": 0.0,
                            "div_ex_dates": [],
                        }
                    div_by_cycle_ym[cycle_ym]["div_amount"] = round(
                        div_by_cycle_ym[cycle_ym]["div_amount"] + div_amt, 4
                    )
                    div_by_cycle_ym[cycle_ym]["div_yield_pct"] = round(
                        div_by_cycle_ym[cycle_ym]["div_yield_pct"] + yield_pct, 4
                    )
                    div_by_cycle_ym[cycle_ym]["div_ex_dates"].append(ex_date_str)

            month_map = {}
            all_yms = sorted(set(list(month_close_series.index) + [current_ym]))
            for m in all_yms:
                if m in month_close_series.index:
                    price = round(float(month_close_series.loc[m]), 2)
                    mom = round(float(pct.loc[m]), 2) if pd.notna(pct.loc[m]) else 0.0
                elif len(month_map) > 0:
                    prev_m = sorted(month_map.keys())[-1]
                    price = month_map[prev_m]["price"]
                    mom = 0.0
                else:
                    continue

                d_info = div_by_cycle_ym.get(m)
                month_map[m] = {
                    "price": price,
                    "mom_pct": mom,
                    "div_amount": d_info["div_amount"] if d_info else 0.0,
                    "div_yield_pct": d_info["div_yield_pct"] if d_info else 0.0,
                    "div_ex_dates": d_info["div_ex_dates"] if d_info else [],
                }

            etf_monthly[ticker] = month_map
        except Exception:
            etf_monthly[ticker] = {}
    return etf_monthly


def compute_auto_sector_mcap_ranking(sector_etfs: list, equity_monthly: dict, target_month: str) -> list:
    raw_caps = {}
    for etf in sector_etfs:
        ticker = etf["ticker"]
        cap_val = None
        try:
            t_obj = yf.Ticker(ticker)
            fast_cap = getattr(t_obj.fast_info, "market_cap", None)
            if fast_cap and float(fast_cap) > 0:
                cap_val = float(fast_cap) / 1e9
            else:
                info_dict = t_obj.info or {}
                total_assets = info_dict.get("totalAssets") or info_dict.get("marketCap")
                if total_assets and float(total_assets) > 0:
                    cap_val = float(total_assets) / 1e9
        except Exception:
            cap_val = None

        if cap_val is None or cap_val <= 0:
            cap_val = DEFAULT_SECTOR_MCAP_B.get(ticker, 1000.0)

        month_info = equity_monthly.get(ticker, {}).get(target_month)
        if month_info and month_info.get("mom_pct") is not None:
            mom_factor = 1.0 + (float(month_info["mom_pct"]) / 100.0)
            if mom_factor > 0.1:
                cap_val = cap_val * mom_factor

        raw_caps[ticker] = round(cap_val, 2)

    total_cap = sum(raw_caps.values()) or 1.0
    sorted_tickers = sorted(raw_caps.keys(), key=lambda tk: raw_caps[tk], reverse=True)

    ranking = []
    for idx, tk in enumerate(sorted_tickers):
        cap_b = raw_caps[tk]
        share_pct = round((cap_b / total_cap) * 100, 1)
        ranking.append({
            "ticker": tk,
            "mcap_rank": idx + 1,
            "mcap_b": cap_b,
            "share_pct": share_pct,
        })
    return ranking


def get_phase_label(x: float, y: float) -> dict:
    if x >= 0 and y >= 0:
        return {"phase": "상승기", "color": "#DC2626", "bg": "#FEF2F2", "desc": "경기 확장 및 상승 탄력 지속"}
    elif x < 0 and y >= 0:
        return {"phase": "하강기", "color": "#D97706", "bg": "#FFFBEB", "desc": "고점 통과 후 상승 둔화"}
    elif x < 0 and y < 0:
        return {"phase": "수축기", "color": "#2563EB", "bg": "#EFF6FF", "desc": "경기 침체 및 방어적 국면"}
    else:
        return {"phase": "회복기", "color": "#059669", "bg": "#ECFDF5", "desc": "저점 통과 후 반등 시작"}


def build_month_snapshot(etf_list: list, monthly_map: dict, target_month: str) -> list:
    results = []
    for etf in etf_list:
        ticker = etf["ticker"]
        t_map = monthly_map.get(ticker, {})
        info = t_map.get(target_month)
        if info is None and t_map:
            sorted_keys = sorted(t_map.keys())
            if target_month > sorted_keys[-1]:
                last_info = t_map[sorted_keys[-1]]
                info = {
                    "price": last_info["price"],
                    "mom_pct": 0.0,
                    "div_amount": 0.0,
                    "div_yield_pct": 0.0,
                    "div_ex_dates": [],
                }
        results.append({
            "ticker": ticker,
            "name": etf["name"],
            "phase": etf["phase"],
            "is_benchmark": etf.get("is_benchmark", False),
            "current_price": info["price"] if info else None,
            "mom_pct": info["mom_pct"] if info else None,
            "div_amount": info.get("div_amount", 0.0) if info else 0.0,
            "div_yield_pct": info.get("div_yield_pct", 0.0) if info else 0.0,
            "div_ex_dates": info.get("div_ex_dates", []) if info else [],
        })
    return results


def build_month_range_inclusive(start_ym: str, end_ym: str) -> list:
    if start_ym > end_ym:
        return [end_ym]
    months = pd.period_range(start=start_ym, end=end_ym, freq="M")
    return [str(p) for p in months]


def main():
    now_utc = datetime.now(timezone.utc)
    current_ym = now_utc.strftime("%Y-%m")

    raw_series = {}
    last_actual_dates = {}

    for item in MACRO_INDICATORS:
        sid = item["id"]
        s = fetch_fred_series(sid, limit=150)
        raw_series[sid] = s
        last_actual_dates[sid] = s.index[-1] if len(s) > 0 else ""

    treasury_daily_map = {}
    for mat in TREASURY_MATURITIES:
        tid = mat["id"]
        treasury_daily_map[tid] = fetch_fred_daily_series(tid, start_date="2018-06-01")

    us_rate_daily = fetch_fred_daily_series("DFEDTARU", start_date="2018-06-01")
    kr_rate_monthly = fetch_fred_series("IR3TIB01KRM156N", limit=150)

    fx_daily_fred = fetch_fred_daily_series("DEXKOUS", start_date="2018-06-01")
    fx_daily_yf = fetch_krw_fallback_daily(start_date="2018-06-01")
    if len(fx_daily_fred) > 0 and len(fx_daily_yf) > 0:
        extra_yf = fx_daily_yf[fx_daily_yf.index > fx_daily_fred.index[-1]]
        fx_daily = pd.concat([fx_daily_fred, extra_yf]).sort_index()
    elif len(fx_daily_fred) > 0:
        fx_daily = fx_daily_fred
    else:
        fx_daily = fx_daily_yf

    df = pd.DataFrame(raw_series).sort_index()
    max_raw_ym = df.index[-1] if len(df) > 0 else current_ym
    upper_ym = max(max_raw_ym, current_ym)
    full_ym_index = build_month_range_inclusive(df.index[0] if len(df) > 0 else "2017-01", upper_ym)

    df_reindexed = df.reindex(full_ym_index).ffill().dropna()

    norm_df = pd.DataFrame(index=df_reindexed.index)
    for item in MACRO_INDICATORS:
        sid = item["id"]
        if sid in ["T10Y2Y", "UNRATE"]:
            val = -df_reindexed[sid] if sid == "UNRATE" else df_reindexed[sid]
        else:
            val = df_reindexed[sid].pct_change(12) * 100
        norm_df[sid] = val

    norm_df = norm_df.dropna()
    z_level = (norm_df - norm_df.mean()) / norm_df.std(ddof=0)
    z_momentum = z_level.diff().fillna(0)

    equity_monthly = fetch_monthly_etf_history(EQUITY_ETFS, current_ym)
    bond_monthly = fetch_monthly_etf_history(BOND_ETFS, current_ym)
    commodity_monthly = fetch_monthly_etf_history(COMMODITY_ETFS, current_ym)
    commodity_detail_monthly = fetch_monthly_etf_history(COMMODITY_DETAIL_ETFS, current_ym)

    xl_sector_etfs = [e for e in EQUITY_ETFS if not e.get("is_benchmark")]

    target_months = [m for m in z_level.index if m >= START_MONTH and m <= current_ym]
    timeline = []
    prev_fx_val = None

    for m in target_months:
        view_date_10th = f"{m}-10"
        clock_items = []
        xs, ys = [], []
        for item in MACRO_INDICATORS:
            sid = item["id"]
            x_val = round(float(z_momentum.loc[m, sid]), 3)
            y_val = round(float(z_level.loc[m, sid]), 3)
            xs.append(x_val)
            ys.append(y_val)
            is_estimated = m > last_actual_dates.get(sid, "")
            clock_items.append({
                "id": sid,
                "name": item["name"],
                "x": x_val,
                "y": y_val,
                "status": "추정치" if is_estimated else "확정치",
            })

        avg_x = round(sum(xs) / len(xs), 3)
        avg_y = round(sum(ys) / len(ys), 3)
        overall_phase = get_phase_label(avg_x, avg_y)

        curve_points = []
        y2_val = None
        y10_val = None
        for mat in TREASURY_MATURITIES:
            tid = mat["id"]
            lbl = mat["label"]
            val = get_value_as_of_date(treasury_daily_map[tid], view_date_10th)
            val_round = round(val, 2) if val is not None else None
            if lbl == "2Y":
                y2_val = val_round
            elif lbl == "10Y":
                y10_val = val_round
            curve_points.append({
                "maturity": lbl,
                "rate": val_round,
            })

        spread_10_2 = (
            round(y10_val - y2_val, 2)
            if (y10_val is not None and y2_val is not None)
            else None
        )
        curve_meta = get_curve_status(spread_10_2)

        us_rate_val = get_value_as_of_date(us_rate_daily, view_date_10th)
        us_rate_round = round(us_rate_val, 2) if us_rate_val is not None else None

        if len(kr_rate_monthly) > 0:
            valid_kr = kr_rate_monthly[kr_rate_monthly.index <= m]
            kr_rate_val = float(valid_kr.iloc[-1]) if len(valid_kr) > 0 else float(kr_rate_monthly.iloc[0])
            kr_rate_round = round(kr_rate_val, 2)
        else:
            kr_rate_round = None

        rate_spread = (
            round(kr_rate_round - us_rate_round, 2)
            if (kr_rate_round is not None and us_rate_round is not None)
            else None
        )

        fx_val = get_value_as_of_date(fx_daily, view_date_10th)
        fx_round = round(fx_val, 2) if fx_val is not None else None
        fx_mom_pct = (
            round(((fx_round - prev_fx_val) / prev_fx_val) * 100, 2)
            if (fx_round is not None and prev_fx_val is not None and prev_fx_val > 0)
            else 0.0
        )
        if fx_round is not None:
            prev_fx_val = fx_round

        month_equities = build_month_snapshot(EQUITY_ETFS, equity_monthly, m)
        month_bonds = build_month_snapshot(BOND_ETFS, bond_monthly, m)
        month_commodities = build_month_snapshot(COMMODITY_ETFS, commodity_monthly, m)
        month_comm_details = build_month_snapshot(COMMODITY_DETAIL_ETFS, commodity_detail_monthly, m)
        sector_mcap_ranking = compute_auto_sector_mcap_ranking(xl_sector_etfs, equity_monthly, m)

        sector_only = [e for e in month_equities if not e.get("is_benchmark") and e["mom_pct"] is not None]
        top3_equities = sorted(sector_only, key=lambda x: x["mom_pct"], reverse=True)[:3]

        bond_valid = [b for b in month_bonds if b["mom_pct"] is not None]
        top3_bonds = sorted(bond_valid, key=lambda x: x["mom_pct"], reverse=True)[:3]

        comm_valid = [c for c in month_commodities if c["mom_pct"] is not None]
        top3_commodities = sorted(comm_valid, key=lambda x: x["mom_pct"], reverse=True)[:3]

        comm_detail_valid = [c for c in month_comm_details if c["mom_pct"] is not None]
        top3_comm_details = sorted(comm_detail_valid, key=lambda x: x["mom_pct"], reverse=True)[:3]

        timeline.append({
            "view_date": view_date_10th,
            "macro_month": m,
            "yield_curve": {
                "as_of_date": view_date_10th,
                "points": curve_points,
                "spread_10_2": spread_10_2,
                **curve_meta,
            },
            "rates_fx": {
                "as_of_date": view_date_10th,
                "us_rate": us_rate_round,
                "kr_rate": kr_rate_round,
                "spread": rate_spread,
                "usd_krw": fx_round,
                "fx_mom_pct": fx_mom_pct,
            },
            "summary": {
                "avg_x": avg_x,
                "avg_y": avg_y,
                **overall_phase,
            },
            "clock": clock_items,
            "sector_mcap_ranking": sector_mcap_ranking,
            "top3_etfs": top3_equities,
            "etfs": month_equities,
            "top3_bonds": top3_bonds,
            "bonds": month_bonds,
            "top3_commodities": top3_commodities,
            "commodities": month_commodities,
            "top3_commodity_details": top3_comm_details,
            "commodity_details": month_comm_details,
        })

    output = {
        "updated_at": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "timeline": timeline,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/cycle_history.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated {len(timeline)} months up to {current_ym}.")


if __name__ == "__main__":
    main()
