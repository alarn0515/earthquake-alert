import json
import math
import os
import requests

API_KEY = os.environ["CWA_API_KEY"]
NTFY_TOPIC = os.environ["NTFY_TOPIC"]
TEST_MODE = os.environ.get("TEST_MODE", "false").lower() == "true"

MY_COUNTY = "花蓮縣"
MY_LAT = 23.9911
MY_LON = 121.6112
MIN_MAGNITUDE = 1.0

STATE_FILE = "seen_eq.json"
ENDPOINTS = {
    "顯著有感": "https://opendata.cwa.gov.tw/api/v1/rest/datastore/E-A0015-001",
    "小區域有感": "https://opendata.cwa.gov.tw/api/v1/rest/datastore/E-A0016-001",
}
INTENSITY_MAP = {
    "1級": 1.0, "2級": 2.0, "3級": 3.0, "4級": 4.0,
    "5弱": 5.0, "5強": 5.5, "6弱": 6.0, "6強": 6.5, "7級": 7.0
}


def load_seen_ids() -> list[str]:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_seen_ids(seen_ids: list[str]):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(seen_ids[-50:], f, ensure_ascii=False, indent=2)


def calc_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_local_intensity(eq_record: dict, target_county: str) -> tuple[str, float]:
    areas = eq_record.get("Intensity", {}).get("ShakingArea", [])
    for area in areas:
        if target_county in area.get("CountyName", "") or target_county in area.get("AreaDesc", ""):
            raw_str = area.get("AreaIntensity", "0級")
            return raw_str, INTENSITY_MAP.get(raw_str, 0.0)
    return "無感/未達1級", 0.0


def send_mobile_push(title: str, message: str):
    res = requests.post(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers={
            "Title": title.encode("utf-8"),
            "Priority": "high",
            "Tags": "warning,rotating_light"
        },
        timeout=10
    )
    res.raise_for_status()


def main():
    seen_ids = load_seen_ids()
    updated = False

    for category, url in ENDPOINTS.items():
        params = {"Authorization": API_KEY, "limit": 1, "format": "JSON"}
        res = requests.get(url, params=params, timeout=15)
        res.raise_for_status()
        earthquakes = res.json().get("records", {}).get("Earthquake", [])
        if not earthquakes:
            continue

        latest_eq = earthquakes[0]
        eq_no = str(latest_eq.get("EarthquakeNo"))

        info = latest_eq["EarthquakeInfo"]
        mag = float(info["EarthquakeMagnitude"]["MagnitudeValue"])
        depth = float(info["FocalDepth"])
        origin_time = info["OriginTime"]
        location = info["Epicenter"]["Location"]
        eq_lat = float(info["Epicenter"]["EpicenterLatitude"])
        eq_lon = float(info["Epicenter"]["EpicenterLongitude"])

        dist_km = calc_distance_km(MY_LAT, MY_LON, eq_lat, eq_lon)
        local_int_str, local_int_val = get_local_intensity(latest_eq, MY_COUNTY)

        if TEST_MODE and category == "顯著有感":
            test_lines = [
                "花蓮縣監控規則測試成功",
                f"最新報告時間: {origin_time}",
                f"規模 {mag} | {location}",
                f"{MY_COUNTY}震度: {local_int_str}",
            ]
            send_mobile_push("地震系統連線測試成功", "\n".join(test_lines))
            print(">>> 測試推播已發送至手機")
            return

        if eq_no in seen_ids:
            print(f"[{category}] 編號 {eq_no} 已檢查過，跳過。")
            continue

        seen_ids.append(eq_no)
        updated = True
        print(f"新地震 [{origin_time}] 規模:{mag} | {MY_COUNTY}震度:{local_int_str} | {location}")

        is_hualien_epicenter = MY_COUNTY in location
        is_hualien_felt = local_int_val >= 1.0

        if (mag >= MIN_MAGNITUDE) and (is_hualien_epicenter or is_hualien_felt):
            alert_lines = [
                f"{MY_COUNTY}震度: {local_int_str}",
                f"芮氏規模: {mag} (深度 {depth} km)",
                f"震央位置: {location}",
                f"距離花蓮市區: {dist_km:.1f} 公里",
                f"發生時間: {origin_time}",
            ]
            send_mobile_push(f"花蓮地震告警 (規模 {mag} | {local_int_str})", "\n".join(alert_lines))
            print(">>> 符合花蓮縣規模 >= 1.0 條件，已發送手機推播")

    if updated:
        save_seen_ids(seen_ids)


if __name__ == "__main__":
    main()
