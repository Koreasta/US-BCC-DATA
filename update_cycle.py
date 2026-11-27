import os
import json
from datetime import datetime
import requests
import pandas as pd
import yfinance as yf

FRED_API_KEY = os.environ.get("FRED_API_KEY", "").strip()

# 10대 거시지표 (FRED 시리즈 ID 및 한글명)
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

# SPDR (XL) 주요 섹터 ETF 목록
SECTOR_ETFS = [
    {"ticker": "XLK", "name": "기술", "phase": "상승기"},
    {"ticker": "XLI", "name": "산업재", "phase": "상승기"},
    {"ticker": "XLY", "name": "임의소비재", "phase": "회복기"},
    {"ticker": "XLF", "name": "금융", "phase": "회복기"},
    {"ticker": "XLE", "name": "에너지", "phase": "하강기"},
    {"ticker": "XLP", "name": "필수소비재", "phase": "하강기"},
    {"ticker": "XLV", "name": "헬스케어", "phase": "수축기"},
    {"ticker": "XLU", "name": "유틸리티", "phase": "수축기"},
]


def fetch_fred_series(series_id: str, limit: int = 48) -> pd.Series:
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


def fetch_etf_data() -> list:
    etf_results = []
    for etf in SECTOR_ETFS:
        ticker = etf["ticker"]
        try:
            hist = yf.Ticker(ticker).history(period="2mo")
            if len(hist) >= 2:
                curr_price = round(float(hist["Close"].iloc[-1]), 2)
                prev_idx = max(0, len(hist) - 22)
                prev_price = float(hist["Close"].iloc[prev_idx])
                mom_pct = round(((curr_price - prev_price) / prev_price) * 100, 2)
            else:
                curr_price, mom_pct = None, None
        except Exception:
            curr_price, mom_pct = None, None

        etf_results.append({
            "ticker": ticker,
            "name": etf["name"],
            "phase": etf["phase"],
            "current_price": curr_price,
            "mom_pct": mom_pct,
        })
    return etf_results


def main():
    raw_series = {}
    last_actual_dates = {}

    for item in MACRO_INDICATORS:
        sid = item["id"]
        s = fetch_fred_series(sid, limit=48)
        raw_series[sid] = s
        last_actual_dates[sid] = s.index[-1] if len(s) > 0 else ""

    df = pd.DataFrame(raw_series).sort_index()
    # 최신 월 미발표 지표는 직전 값으로 보정(Nowcast 추정치 처리)
    df_filled = df.ffill().dropna()

    # 전년 동월 대비 변화율(YoY) 또는 수준 표준화(Z-score) 계산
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

    etf_snapshot = fetch_etf_data()
    recent_months = z_level.index[-12:]
    timeline = []

    for m in recent_months:
        clock_items = []
        for item in MACRO_INDICATORS:
            sid = item["id"]
            # App.js 좌표계: x = 전월대비 모멘텀(변화율), y = 장기추세 대비 수준(진폭)
            x_val = round(float(z_momentum.loc[m, sid]), 3)
            y_val = round(float(z_level.loc[m, sid]), 3)
            is_estimated = m > last_actual_dates.get(sid, "")
            clock_items.append({
                "id": sid,
                "name": item["name"],
                "x": x_val,
                "y": y_val,
                "status": "추정치" if is_estimated else "확정치",
            })

        timeline.append({
            "view_date": f"{m}-10",
            "macro_month": m,
            "clock": clock_items,
            "etfs": etf_snapshot,
        })

    output = {
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "timeline": timeline,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/cycle_history.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated timeline with {len(timeline)} months.")


if __name__ == "__main__":
    main()
