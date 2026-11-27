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

# SPDR (XL) 11개 전체 섹터 ETF (2018년 6월 XLC 상장으로 11개 체계 완성)
SECTOR_ETFS = [
    {"ticker": "XLK", "name": "기술", "phase": "상승기"},
    {"ticker": "XLI", "name": "산업재", "phase": "상승기"},
    {"ticker": "XLB", "name": "소재", "phase": "상승기"},
    {"ticker": "XLY", "name": "임의소비재", "phase": "회복기"},
    {"ticker": "XLF", "name": "금융", "phase": "회복기"},
    {"ticker": "XLRE", "name": "부동산", "phase": "회복기"},
    {"ticker": "XLC", "name": "커뮤니케이션", "phase": "상승기"},
    {"ticker": "XLE", "name": "에너지", "phase": "하강기"},
    {"ticker": "XLP", "name": "필수소비재", "phase": "하강기"},
    {"ticker": "XLV", "name": "헬스케어", "phase": "수축기"},
    {"ticker": "XLU", "name": "유틸리티", "phase": "수축기"},
]

START_MONTH = "2018-07"


def fetch_fred_series(series_id: str, limit: int = 120) -> pd.Series:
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


def fetch_monthly_etf_history() -> dict:
    # 2018년 6월부터 현재까지 월말 종가 기준 월간 수익률 계산
    etf_monthly = {}
    for etf in SECTOR_ETFS:
        ticker = etf["ticker"]
        try:
            hist = yf.Ticker(ticker).history(start="2018-05-01", interval="1mo")
            hist = hist.dropna(subset=["Close"])
            hist.index = hist.index.strftime("%Y-%m")
            # 중복 월 제거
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
    # x: 모멘텀(변화율), y: 진폭(수준)
    if x >= 0 and y >= 0:
        return {"phase": "상승기", "color": "#DC2626", "bg": "#FEF2F2", "desc": "경기 확장 및 상승 탄력 지속"}
    elif x < 0 and y >= 0:
        return {"phase": "하강기", "color": "#D97706", "bg": "#FFFBEB", "desc": "고점 통과 후 상승 둔화"}
    elif x < 0 and y < 0:
        return {"phase": "수축기", "color": "#2563EB", "bg": "#EFF6FF", "desc": "경기 침체 및 방어적 국면"}
    else:
        return {"phase": "회복기", "color": "#059669", "bg": "#ECFDF5", "desc": "저점 통과 후 반등 시작"}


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

    etf_monthly = fetch_monthly_etf_history()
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

        # 해당 월의 11개 ETF 데이터 구성 및 수익률 순위 계산
        month_etfs = []
        for etf in SECTOR_ETFS:
            ticker = etf["ticker"]
            info = etf_monthly.get(ticker, {}).get(m)
            # 최신 월에 월말 데이터가 아직 없으면 가장 최근 유효 월 데이터 사용
            if info is None and etf_monthly.get(ticker):
                last_k = sorted(etf_monthly[ticker].keys())[-1]
                info = etf_monthly[ticker][last_k]
            month_etfs.append({
                "ticker": ticker,
                "name": etf["name"],
                "phase": etf["phase"],
                "current_price": info["price"] if info else None,
                "mom_pct": info["mom_pct"] if info else None,
            })

        # 수익률 기준 정렬하여 1~3등 추출
        ranked = sorted(
            [e for e in month_etfs if e["mom_pct"] is not None],
            key=lambda item: item["mom_pct"],
            reverse=True
        )
        top3 = ranked[:3]

        timeline.append({
            "view_date": f"{m}-10",
            "macro_month": m,
            "summary": {
                "avg_x": avg_x,
                "avg_y": avg_y,
                **overall_phase,
            },
            "clock": clock_items,
            "top3_etfs": top3,
            "etfs": month_etfs,
        })

    output = {
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "timeline": timeline,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/cycle_history.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated {len(timeline)} months from {START_MONTH}.")


if __name__ == "__main__":
    main()
