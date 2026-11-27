import os
import json
from datetime import datetime
import requests
import pandas as pd

FRED_API_KEY = os.environ.get("FRED_API_KEY", "").strip()

# 미국 경기순환 핵심 지표 (FRED 시리즈 ID)
# INDPRO: 산업생산지수(동행), PAYEMS: 비농업고용(동행), UMCSENT: 미시간대 소비자심리지수(선행), T10Y2Y: 장단기금리차(선행)
SERIES_IDS = {
    "INDPRO": "INDPRO",
    "PAYEMS": "PAYEMS",
    "UMCSENT": "UMCSENT",
    "T10Y2Y": "T10Y2Y",
}


def fetch_fred_series(series_id: str, limit: int = 36) -> pd.Series:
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
    s = pd.Series(records).sort_index()
    return s


def determine_phase(level: float, momentum: float) -> dict:
    if level >= 100 and momentum >= 0:
        return {
            "phase": "Expansion",
            "phase_kr": "확장기 (호황)",
            "description": "경기가 장기 추세를 웃돌며 상승 모멘텀이 지속되는 국면입니다.",
            "recommended_sectors": ["기술(XLK)", "산업재(XLI)", "임의소비재(XLY)"],
        }
    elif level >= 100 and momentum < 0:
        return {
            "phase": "Slowdown",
            "phase_kr": "둔화기 (후퇴)",
            "description": "경기 수준은 아직 높지만 상승 탄력이 둔화되며 정점을 지나는 국면입니다.",
            "recommended_sectors": ["필수소비재(XLP)", "헬스케어(XLV)", "에너지(XLE)"],
        }
    elif level < 100 and momentum < 0:
        return {
            "phase": "Recession",
            "phase_kr": "침체기 (수축)",
            "description": "경기가 장기 추세를 밑돌며 하락세가 이어지는 방어적 국면입니다.",
            "recommended_sectors": ["유틸리티(XLU)", "헬스케어(XLV)", "국채(TLT)"],
        }
    else:
        return {
            "phase": "Recovery",
            "phase_kr": "회복기 (반등)",
            "description": "경기가 저점을 통과해 장기 추세를 향해 반등하는 초기 국면입니다.",
            "recommended_sectors": ["금융(XLF)", "부동산(XLRE)", "중소형주(IWM)"],
        }


def main():
    df = pd.DataFrame()
    for name, sid in SERIES_IDS.items():
        df[name] = fetch_fred_series(sid, limit=48)

    df = df.ffill().dropna()

    # 전년 동월 대비 변화율(YoY) 및 표준화(Z-score -> 100 기준 CLI 지수 변환)
    yoy = pd.DataFrame()
    yoy["INDPRO"] = df["INDPRO"].pct_change(12) * 100
    yoy["PAYEMS"] = df["PAYEMS"].pct_change(12) * 100
    yoy["UMCSENT"] = df["UMCSENT"].pct_change(12) * 100
    yoy["T10Y2Y"] = df["T10Y2Y"]
    yoy = yoy.dropna()

    z_scores = (yoy - yoy.mean()) / yoy.std(ddof=0)
    composite_z = z_scores.mean(axis=1)

    # 100 기준 진폭(Amplitude) 및 전월 대비 모멘텀(Momentum) 계산
    cli_level = 100 + (composite_z * 1.5)
    cli_momentum = cli_level.diff().fillna(0)

    history = []
    for date_str in cli_level.index[-24:]:
        lvl = round(float(cli_level.loc[date_str]), 2)
        mom = round(float(cli_momentum.loc[date_str]), 3)
        phase_info = determine_phase(lvl, mom)
        history.append({
            "date": date_str,
            "level": lvl,
            "momentum": mom,
            "phase": phase_info["phase"],
            "phase_kr": phase_info["phase_kr"],
        })

    latest = history[-1]
    latest_phase = determine_phase(latest["level"], latest["momentum"])

    output = {
        "updated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "current": {
            "date": latest["date"],
            "level": latest["level"],
            "momentum": latest["momentum"],
            **latest_phase,
        },
        "indicators": {
            "INDPRO": round(float(df["INDPRO"].iloc[-1]), 2),
            "PAYEMS": round(float(df["PAYEMS"].iloc[-1]), 2),
            "UMCSENT": round(float(df["UMCSENT"].iloc[-1]), 2),
            "T10Y2Y": round(float(df["T10Y2Y"].iloc[-1]), 2),
        },
        "history": history,
    }

    os.makedirs("data", exist_ok=True)
    with open("data/cycle_history.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Successfully generated data/cycle_history.json (Latest: {latest['date']})")


if __name__ == "__main__":
    main()
