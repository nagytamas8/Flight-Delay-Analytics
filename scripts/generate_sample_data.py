#!/usr/bin/env python3
"""Generate a synthetic dataset in the *real* file formats (OpenFlights .dat + Kaggle/BTS CSV).

Lets you run the whole pipeline offline in minutes. Delays are driven by the same synthetic
weather the loader produces in WEATHER_MODE=synthetic, by hub effects and by time of day, so the
dashboards/model have genuine signal to find. NOT real data: never report these numbers.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flightbi.ingest.weather import synthetic_weather  # noqa: E402

# iata, name, city, state, lat, lon, tz, traffic weight, delay hub effect, country
AIRPORTS = [
    ("ATL", "Hartsfield Jackson Atlanta International Airport", "Atlanta", "GA", 33.6367, -84.4281, "America/New_York", 10, 0.15),
    ("ORD", "Chicago O'Hare International Airport", "Chicago", "IL", 41.9786, -87.9048, "America/Chicago", 9, 0.45),
    ("DFW", "Dallas Fort Worth International Airport", "Dallas-Fort Worth", "TX", 32.8998, -97.0403, "America/Chicago", 8, 0.10),
    ("DEN", "Denver International Airport", "Denver", "CO", 39.8561, -104.6737, "America/Denver", 7, 0.15),
    ("LAX", "Los Angeles International Airport", "Los Angeles", "CA", 33.9425, -118.4081, "America/Los_Angeles", 8, 0.0),
    ("JFK", "John F Kennedy International Airport", "New York", "NY", 40.6398, -73.7789, "America/New_York", 5, 0.45),
    ("LGA", "La Guardia Airport", "New York", "NY", 40.7772, -73.8726, "America/New_York", 5, 0.5),
    ("EWR", "Newark Liberty International Airport", "Newark", "NJ", 40.6925, -74.1687, "America/New_York", 4, 0.6),
    ("SFO", "San Francisco International Airport", "San Francisco", "CA", 37.6189, -122.3750, "America/Los_Angeles", 5, 0.45),
    ("SEA", "Seattle Tacoma International Airport", "Seattle", "WA", 47.4489, -122.3094, "America/Los_Angeles", 5, -0.05),
    ("LAS", "McCarran International Airport", "Las Vegas", "NV", 36.0840, -115.1537, "America/Los_Angeles", 6, -0.15),
    ("PHX", "Phoenix Sky Harbor International Airport", "Phoenix", "AZ", 33.4343, -112.0116, "America/Phoenix", 5, -0.25),
    ("MCO", "Orlando International Airport", "Orlando", "FL", 28.4294, -81.3089, "America/New_York", 5, 0.05),
    ("MIA", "Miami International Airport", "Miami", "FL", 25.7932, -80.2906, "America/New_York", 4, 0.1),
    ("BOS", "General Edward Lawrence Logan International Airport", "Boston", "MA", 42.3643, -71.0052, "America/New_York", 5, 0.25),
    ("MSP", "Minneapolis-St Paul International Airport", "Minneapolis", "MN", 44.8820, -93.2218, "America/Chicago", 5, 0.0),
    ("DTW", "Detroit Metropolitan Wayne County Airport", "Detroit", "MI", 42.2124, -83.3534, "America/Detroit", 4, 0.0),
    ("CLT", "Charlotte Douglas International Airport", "Charlotte", "NC", 35.2140, -80.9431, "America/New_York", 5, 0.0),
    ("PHL", "Philadelphia International Airport", "Philadelphia", "PA", 39.8719, -75.2411, "America/New_York", 4, 0.2),
    ("IAH", "George Bush Intercontinental Houston Airport", "Houston", "TX", 29.9844, -95.3414, "America/Chicago", 5, 0.1),
    ("SLC", "Salt Lake City International Airport", "Salt Lake City", "UT", 40.7884, -111.9778, "America/Denver", 4, -0.2),
    ("BWI", "Baltimore Washington International Airport", "Baltimore", "MD", 39.1774, -76.6684, "America/New_York", 3, 0.0),
    ("DCA", "Ronald Reagan Washington National Airport", "Washington", "DC", 38.8521, -77.0377, "America/New_York", 3, 0.15),
    ("SAN", "San Diego International Airport", "San Diego", "CA", 32.7336, -117.1897, "America/Los_Angeles", 3, -0.1),
    ("TPA", "Tampa International Airport", "Tampa", "FL", 27.9755, -82.5332, "America/New_York", 3, -0.1),
    ("PDX", "Portland International Airport", "Portland", "OR", 45.5887, -122.5975, "America/Los_Angeles", 3, -0.1),
    ("STL", "Lambert St Louis International Airport", "St Louis", "MO", 38.7487, -90.3700, "America/Chicago", 3, 0.0),
    ("MCI", "Kansas City International Airport", "Kansas City", "MO", 39.2976, -94.7139, "America/Chicago", 3, -0.1),
    ("ANC", "Ted Stevens Anchorage International Airport", "Anchorage", "AK", 61.1743, -149.9983, "America/Anchorage", 2, 0.0),
    ("HNL", "Honolulu International Airport", "Honolulu", "HI", 21.3187, -157.9224, "Pacific/Honolulu", 2, -0.3),
]
# non-US airports only appear in the OpenFlights files (to make the route network realistic)
INTL = [
    ("LHR", "London Heathrow Airport", "London", "United Kingdom", 51.4706, -0.4619, "Europe/London", "EGLL"),
    ("YYZ", "Lester B. Pearson International Airport", "Toronto", "Canada", 43.6772, -79.6306, "America/Toronto", "CYYZ"),
    ("CDG", "Charles de Gaulle International Airport", "Paris", "France", 49.0097, 2.5479, "Europe/Paris", "LFPG"),
    ("MEX", "Licenciado Benito Juarez International Airport", "Mexico City", "Mexico", 19.4363, -99.0721, "America/Mexico_City", "MMMX"),
]
AIRLINES = [  # code, name, weight
    ("AA", "American Airlines Inc.", 0.20), ("DL", "Delta Air Lines Inc.", 0.22),
    ("UA", "United Air Lines Inc.", 0.17), ("WN", "Southwest Airlines Co.", 0.18),
    ("B6", "JetBlue Airways", 0.07), ("AS", "Alaska Airlines Inc.", 0.06),
    ("NK", "Spirit Air Lines", 0.05), ("F9", "Frontier Airlines Inc.", 0.05),
]
AIRLINE_EFFECT = {"AA": 0.05, "DL": -0.2, "UA": 0.15, "WN": 0.0, "B6": 0.3, "AS": -0.25, "NK": 0.35, "F9": 0.25}


def haversine_miles(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def hhmm(minutes: np.ndarray) -> np.ndarray:
    m = np.mod(minutes, 1440).astype(int)
    return (m // 60) * 100 + (m % 60)


def write_reference_files(out: Path, routes: pd.DataFrame) -> None:
    of, bts = out / "openflights", out / "bts"
    of.mkdir(parents=True, exist_ok=True)
    bts.mkdir(parents=True, exist_ok=True)

    with open(of / "airports.dat", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_NONNUMERIC)
        i = 1
        for iata, name, city, _st, lat, lon, tz, *_ in AIRPORTS:
            w.writerow([i, name, city, "United States", iata, "K" + iata, lat, lon, 100, -5, "A", tz, "airport", "OurAirports"]); i += 1
        for iata, name, city, country, lat, lon, tz, icao in INTL:
            w.writerow([i, name, city, country, iata, icao, lat, lon, 80, 0, "E", tz, "airport", "OurAirports"]); i += 1

    with open(of / "airlines.dat", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        for i, (code, name, _) in enumerate(AIRLINES, start=1):
            w.writerow([i, name, "\\N", code, code + "X", name.split()[0].upper(), "United States", "Y"])

    airline_id = {c: i for i, (c, _, _) in enumerate(AIRLINES, start=1)}
    airport_id = {a[0]: i for i, a in enumerate(AIRPORTS + [(x[0],) for x in INTL], start=1)}
    with open(of / "routes.dat", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        for r in routes.itertuples():
            w.writerow([r.airline, airline_id[r.airline], r.origin, airport_id[r.origin],
                        r.dest, airport_id[r.dest], "", 0, "738"])
        rng = np.random.default_rng(1)
        hubs = ["JFK", "ORD", "ATL", "LAX", "SFO", "EWR", "BOS"]
        for dst in INTL:
            for h in hubs:
                for a in ("AA", "DL", "UA"):
                    if rng.random() < 0.6:
                        w.writerow([a, airline_id[a], h, airport_id[h], dst[0], airport_id[dst[0]], "", 0, "777"])
                        w.writerow([a, airline_id[a], dst[0], airport_id[dst[0]], h, airport_id[h], "", 0, "777"])

    pd.DataFrame(
        [(a[0], a[1], a[2], a[3], "USA", a[4], a[5]) for a in AIRPORTS],
        columns=["IATA_CODE", "AIRPORT", "CITY", "STATE", "COUNTRY", "LATITUDE", "LONGITUDE"],
    ).to_csv(bts / "airports.csv", index=False)
    pd.DataFrame([(c, n) for c, n, _ in AIRLINES], columns=["IATA_CODE", "AIRLINE"]).to_csv(bts / "airlines.csv", index=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--flights-per-day", type=int, default=1500)
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    out = Path(args.out)
    rng = np.random.default_rng(args.seed)

    air = pd.DataFrame(AIRPORTS, columns=["iata", "name", "city", "state", "lat", "lon", "tz", "w", "hub_eff"])
    n_air = len(air)
    n = args.days * args.flights_per_day
    start = pd.Timestamp(args.start)

    # ---- weather grid (same function the loader uses in WEATHER_MODE=synthetic)
    wx_start, wx_end = start - pd.Timedelta(days=1), start + pd.Timedelta(days=args.days)
    wx = {}
    for r in air.itertuples():
        d = synthetic_weather(r.iata, r.lat, wx_start, wx_end)
        d["time"] = pd.to_datetime(d["time_utc"])
        wx[r.iata] = d.set_index("time")

    # ---- draw flights
    day = np.concatenate([[0, args.days - 1], rng.integers(0, args.days, n - 2)])
    o = rng.choice(n_air, n, p=air.w / air.w.sum())
    d = rng.choice(n_air, n, p=air.w / air.w.sum())
    same = d == o
    d[same] = (o[same] + 1 + rng.integers(0, n_air - 1, same.sum())) % n_air
    hours = np.arange(5, 23)
    hp = np.exp(-((hours - 13) ** 2) / (2 * 4.5 ** 2)); hp /= hp.sum()
    dep_h = rng.choice(hours, n, p=hp)
    dep_m = rng.choice(np.arange(0, 60, 5), n)
    airline = rng.choice([a[0] for a in AIRLINES], n, p=[a[2] for a in AIRLINES])

    df = pd.DataFrame({
        "o": o, "d": d, "day": day, "dep_h": dep_h, "dep_m": dep_m, "airline": airline,
        "flight_number": rng.integers(1, 3000, n),
    })
    df["origin"] = air.iata.to_numpy()[o]
    df["dest"] = air.iata.to_numpy()[d]
    df["distance"] = haversine_miles(air.lat.to_numpy()[o], air.lon.to_numpy()[o],
                                     air.lat.to_numpy()[d], air.lon.to_numpy()[d]).round().astype(int)
    df["local"] = start + pd.to_timedelta(df["day"], unit="D") + pd.to_timedelta(df["dep_h"] * 60 + df["dep_m"], unit="m")

    # ---- local -> UTC per origin tz, then join the origin weather at the nearest UTC hour
    wcols = ["wind_gusts_10m", "wind_speed_10m", "precipitation", "snowfall", "temperature_2m"]
    for c in wcols:
        df[c] = np.nan
    for iata, idx in df.groupby("origin").groups.items():
        tz = air.loc[air.iata == iata, "tz"].iloc[0]
        loc = df.loc[idx, "local"].dt.tz_localize(tz, ambiguous=np.ones(len(idx), dtype=bool), nonexistent="shift_forward")
        utc_hour = (loc.dt.tz_convert("UTC").dt.tz_localize(None) + pd.Timedelta(minutes=30)).dt.floor("h")
        w = wx[iata].reindex(utc_hour.to_numpy())
        for c in wcols:
            df.loc[idx, c] = w[c].to_numpy()

    gust, precip, snow = df["wind_gusts_10m"], df["precipitation"], df["snowfall"]
    severity = (np.clip(gust - 30, 0, None) / 25 + np.clip(precip, 0, 8) / 4 + (snow > 0.1) * 1.0).to_numpy()

    # ---- delay model
    logit = (
        -2.1
        + 1.6 * severity
        + air.hub_eff.to_numpy()[o]
        + 0.12 * np.log(air.w.to_numpy()[o])
        + np.array([AIRLINE_EFFECT[a] for a in airline])
        + 0.07 * (df["dep_h"].to_numpy() - 5)                 # delays snowball during the day
    )
    p_late = 1 / (1 + np.exp(-logit))
    late = rng.random(n) < p_late
    dep_delay = np.where(
        late, 15 + rng.exponential(28, n) * (1 + 0.25 * severity), np.round(rng.normal(-4, 5, n))
    ).round().clip(-25, 1500).astype(int)

    cancelled = rng.random(n) < (0.008 + 0.03 * np.clip(severity, 0, 3) / 3)
    diverted = (~cancelled) & (rng.random(n) < 0.002)
    arr_delay = (dep_delay + np.round(rng.normal(-3, 9, n))).astype(int)

    sched_dep_min = (df["dep_h"] * 60 + df["dep_m"]).to_numpy()
    sched_time = (df["distance"].to_numpy() / 7.5 + 28).round().astype(int)
    taxi_out = rng.integers(8, 30, n)
    taxi_in = rng.integers(3, 15, n)
    elapsed = sched_time + np.round(rng.normal(0, 6, n)).astype(int) + (arr_delay - dep_delay)
    air_time = np.clip(elapsed - taxi_out - taxi_in, 20, None)
    dep_min = sched_dep_min + dep_delay
    arr_min = sched_dep_min + sched_time + arr_delay

    # delay-cause split, only when arrival delay >= 15 (as in the BTS data)
    reason = arr_delay >= 15
    wts = np.column_stack([
        np.full(n, 1.0),                                  # airline
        np.full(n, 0.8),                                  # air system
        np.full(n, 0.02),                                 # security
        0.3 + 0.18 * (df["dep_h"].to_numpy() - 5),        # late aircraft
        0.15 + 3.0 * severity,                            # weather
    ])
    shares = wts / wts.sum(axis=1, keepdims=True)
    parts = np.floor(shares * arr_delay[:, None]).clip(0, None)
    parts[:, 0] += np.clip(arr_delay - parts.sum(axis=1), 0, None)       # remainder -> airline
    cause_cols = ["AIRLINE_DELAY", "AIR_SYSTEM_DELAY", "SECURITY_DELAY", "LATE_AIRCRAFT_DELAY", "WEATHER_DELAY"]

    flights = pd.DataFrame({
        "YEAR": (start + pd.to_timedelta(df["day"], unit="D")).dt.year,
        "MONTH": (start + pd.to_timedelta(df["day"], unit="D")).dt.month,
        "DAY": (start + pd.to_timedelta(df["day"], unit="D")).dt.day,
        "DAY_OF_WEEK": (start + pd.to_timedelta(df["day"], unit="D")).dt.day_of_week + 1,
        "AIRLINE": df["airline"],
        "FLIGHT_NUMBER": df["flight_number"],
        "TAIL_NUMBER": "N" + rng.integers(100, 999, n).astype(str) + "XX",
        "ORIGIN_AIRPORT": df["origin"], "DESTINATION_AIRPORT": df["dest"],
        "SCHEDULED_DEPARTURE": hhmm(sched_dep_min),
        "DEPARTURE_TIME": hhmm(dep_min),
        "DEPARTURE_DELAY": dep_delay.astype(float),
        "TAXI_OUT": taxi_out.astype(float),
        "WHEELS_OFF": hhmm(dep_min + taxi_out),
        "SCHEDULED_TIME": sched_time.astype(float),
        "ELAPSED_TIME": elapsed.astype(float),
        "AIR_TIME": air_time.astype(float),
        "DISTANCE": df["distance"],
        "WHEELS_ON": hhmm(arr_min - taxi_in),
        "TAXI_IN": taxi_in.astype(float),
        "SCHEDULED_ARRIVAL": hhmm(sched_dep_min + sched_time),
        "ARRIVAL_TIME": hhmm(arr_min),
        "ARRIVAL_DELAY": arr_delay.astype(float),
        "DIVERTED": diverted.astype(int),
        "CANCELLED": cancelled.astype(int),
        "CANCELLATION_REASON": np.where(cancelled, rng.choice(["A", "B", "C", "D"], n, p=[0.3, 0.45, 0.2, 0.05]), None),
    })
    for i, c in enumerate(cause_cols):
        flights[c] = np.where(reason, parts[:, i], np.nan)

    # blank out fields that do not exist for cancelled / diverted flights
    gone = ["DEPARTURE_TIME", "DEPARTURE_DELAY", "TAXI_OUT", "WHEELS_OFF", "ELAPSED_TIME", "AIR_TIME",
            "WHEELS_ON", "TAXI_IN", "ARRIVAL_TIME", "ARRIVAL_DELAY"] + cause_cols
    flights.loc[cancelled, gone] = np.nan
    flights.loc[diverted, ["WHEELS_ON", "TAXI_IN", "ARRIVAL_TIME", "ARRIVAL_DELAY", "ELAPSED_TIME", "AIR_TIME"] + cause_cols] = np.nan
    # first-delay-cause columns are only populated for arrival delays >= 15
    flights = flights.sort_values(["MONTH", "DAY", "SCHEDULED_DEPARTURE"], kind="stable").reset_index(drop=True)

    (out / "bts").mkdir(parents=True, exist_ok=True)
    flights.to_csv(out / "bts" / "flights.csv", index=False)
    routes = df[["airline", "origin", "dest"]].drop_duplicates()
    write_reference_files(out, routes)
    print(f"wrote {len(flights):,} flights, {len(routes):,} airline routes to {out}/")
    print(f"delayed>15 share: {(dep_delay[~cancelled] > 15).mean():.3f}, cancelled: {cancelled.mean():.3f}")


if __name__ == "__main__":
    main()
