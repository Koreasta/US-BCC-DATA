import os
import json
from datetime import datetime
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

# 2. 원자재 ETF (기존 DB 시리즈 6종)
COMMODITY_ETFS = [
    {"ticker": "DBC", "name": "종합 원자재", "phase": "상승기"},
    {"ticker": "DBE", "name": "에너지 (원유·가스)", "phase": "상승기"},
    {"ticker": "DBO", "name": "WTI 원유", "phase": "상승기"},
    {"ticker": "DBB", "name": "산업용 금속 (구리·알루미늄)", "phase": "회복기"},
    {"ticker": "DBP", "name": "귀금속 (금·은)", "phase": "수축기·하강기"},
    {"ticker": "DBA", "name": "농산물 (곡물·소프트)", "phase": "하강기"},
]

# 3. 원자재-상세 ETF (분야별 규모 1위 정예 8종)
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


def fetch_fred_series(series_id: str, limit: int = 130) -> pd.Series:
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


def fetch_monthly_etf_history(etf_list: list) -> dict:
    etf_monthly = {}
    for etf in etf_list:
        ticker = etf["ticker"]
        try:
            hist = yf.Ticker(ticker).history(start="2018-05-01", interval="1mo")
            hist = hist.dropna(subset=["Close"])
            hist.index = hist.index.strftime("%Y-%m")
            hist = hist[~hist.index.duplicated(keep="last")]
            pct = hist["Close"].pct_change() * 100
            month_map = {}
            for m in hist.index:
                price = round(float(hist.loc[m, "Close"]), 2)
                mom = round(float(pct.loc[m]), 2) if pd.notna(pct.loc[m]) else 0.0
                month_map[m] = {"price": price, "mom_pct": mom}
            etf_monthly[ticker] = month_map
        except Exception:
            etf_monthly[ticker] = {}
    return etf_monthly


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
        info = monthly_map.get(ticker, {}).get(target_month)
        if info is None and monthly_map.get(ticker):
            last_k = sorted(monthly_map[ticker].keys())[-1]
            info = monthly_map[ticker][last_k]
        results.append({
            "ticker": ticker,
            "name": etf["name"],
            "phase": etf["phase"],
            "is_benchmark": etf.get("is_benchmark", False),
            "current_price": info["price"] if info else None,
            "mom_pct": info["mom_pct"] if info else None,
        })
    return results


def main():
    raw_series = {}
    last_actual_dates = {}

    for item in MACRO_INDICATORS:
        sid = item["id"]
        s = fetch_fred_series(sid, limit=130)
        raw_series[sid] = s
        last_actual_dates[sid] = s.index[-1] if len(s) > 0 else ""

    df = pd.DataFrame(raw_series).sort_index()
    df_filled = df.ffill().dropna()

    norm_df = pd.DataFrame(index=df_filled.index)
    for item in MACRO_INDICATORS:
        sid = item["id"]
        if sid in ["T10Y2Y", "UNRATE"]:
            val = -df_filled[sid] if sid == "UNRATE" else df_filled[sid]
        else:
            val = df_filled[sid].pct_change(12) * 100
        norm_df[sid] = val

    norm_df = norm_df.dropna()
    z_level = (norm_df - norm_df.mean()) / norm_df.std(ddof=0)
    z_momentum = z_level.diff().fillna(0)

    equity_monthly = fetch_monthly_etf_history(EQUITY_ETFS)
    commodity_monthly = fetch_monthly_etf_history(COMMODITY_ETFS)
    commodity_detail_monthly = fetch_monthly_etf_history(COMMODITY_DETAIL_ETFS)

    target_months = [m for m in z_level.index if m >= START_MONTH]
    timeline = []

    for m in target_months:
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

        month_equities = build_month_snapshot(EQUITY_ETFS, equity_monthly, m)
        month_commodities = build_month_snapshot(COMMODITY_ETFS, commodity_monthly, m)
        month_comm_details = build_month_snapshot(COMMODITY_DETAIL_ETFS, commodity_detail_monthly, m)

        sector_only = [e for e in month_equities if not e.get("is_benchmark") and e["mom_pct"] is not None]
        top3_equities = sorted(sector_only, key=lambda x: x["mom_pct"], reverse=True)[:3]

        comm_valid = [c for c in month_commodities if c["mom_pct"] is not None]
        top3_commodities = sorted(comm_valid, key=lambda x: x["mom_pct"], reverse=True)[:3]

        comm_detail_valid = [c for c in month_comm_details if c["mom_pct"] is not None]
        top3_comm_details = sorted(comm_detail_valid, key=lambda x: x["mom_pct"], reverse=True)[:3]

        timeline.append({
            "view_date": f"{m}-10",
            "macro_month": m,
            "summary": {
                "avg_x": avg_x,
                "avg_y": avg_y,
                **overall_phase,
            },
            "clock": clock_items,
            "top3_etfs": top3_equities,
            "etfs": month_equities,
            "top3_commodities": top3_commodities,
            "commodities": month_commodities,
            "top3_commodity_details": top3_comm_details,
            "commodity_details": month_comm_details,
        })

    output = {
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "timeline": timeline,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/cycle_history.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated {len(timeline)} months with SPY, DB6, and Top8 Commodities.")


if __name__ == "__main__":
    main()
