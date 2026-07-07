import requests

FRED_API_KEY = "10e2bcfbd7566945bec05776b647aa8f"


def get_series(series_id):
    url = "https://api.stlouisfed.org/fred/series/observations"

    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json"
    }

    r = requests.get(url, params=params)

    print("\n--- FRED DEBUG ---")
    print("STATUS:", r.status_code)
    print("RESPONSE:", r.text[:500])

    data = r.json()

    if "observations" not in data:
        raise Exception(f"FRED ERROR for {series_id}: {data}")

    return [float(x["value"]) for x in data["observations"] if x["value"] != "."]


def build_dataset():
    return {
        "unrate": get_series("UNRATE"),
        "cpi": get_series("CPIAUCSL"),
        "dgs2": get_series("DGS2"),
        "dgs10": get_series("DGS10"),
        "hys": get_series("BAMLH0A0HYM2"),
    }