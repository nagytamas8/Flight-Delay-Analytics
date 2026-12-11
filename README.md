# Flight Delay BI: weather vs. network position

End-to-end BI system that asks: **how much of flight delay is explained by weather and by an airport's / route's position in the network, and which airports and routes are riskiest?**

## Demo video

A narrated screen recording of the code, the full pipeline and the dashboards is included in this repository:

**[docs/NagyTamas-JJILXY.mp4](docs/NagyTamas-JJILXY.mp4)**

## How to run

Requirements: Docker Desktop (with Docker Compose), Python 3, about 8 GB RAM for the full 5.8 M-row dataset.
All commands below are for **Windows PowerShell**, run in the project root folder (where `docker-compose.yml` is). No `make` or WSL is needed.

### 1. Create the settings file

```powershell
Copy-Item .env.example .env
```

Edit the passwords in `.env` if you want.

### 2. Get the data

OpenFlights (public files):

```powershell
New-Item -ItemType Directory -Force data/raw/openflights, data/raw/bts, data/cache, artifacts | Out-Null
$base = "https://raw.githubusercontent.com/jpatokal/openflights/master/data"
foreach ($f in "airports","airlines","routes") {
  Invoke-WebRequest "$base/$f.dat" -OutFile "data/raw/openflights/$f.dat"
}
```

BTS flights (Kaggle dataset `usdot/flight-delays`). This needs a free Kaggle API token saved as `C:\Users\<you>\.kaggle\kaggle.json`:

```powershell
pip install kaggle six
kaggle datasets download -d usdot/flight-delays -p data/raw/bts --unzip
```

Alternatively, download the dataset manually from <https://www.kaggle.com/datasets/usdot/flight-delays> and unzip `flights.csv`, `airports.csv` and `airlines.csv` into `data/raw/bts/`.

The weather data is downloaded by the pipeline itself from the Open-Meteo API (the first run takes a while, later runs use the cache).

*Offline alternative with synthetic sample data (minutes instead of hours):*

```powershell
python scripts/generate_sample_data.py --out data/raw --days 120 --flights-per-day 1500
```

then set `WEATHER_MODE=synthetic` and `ML_SAMPLE_MOD=1` in `.env`.

### 3. Start the services (PostgreSQL, Airflow, Superset)

```powershell
docker compose up -d --build
```

### 4. Run the pipeline

Open Airflow at <http://localhost:8080> (admin / admin), unpause and trigger the DAG `flight_bi_pipeline` (play button), or run:

```powershell
docker compose exec airflow-scheduler airflow dags trigger flight_bi_pipeline
```

Wait until all tasks are green. The last task builds the Superset dashboard.

### 5. Open the dashboard

Superset: <http://127.0.0.1:8088> (admin / admin) → dashboard **Flight Delay Risk**.

If login fails, use `127.0.0.1` instead of `localhost`, or an incognito window (Airflow and Superset share a cookie name on `localhost`).

### 6. Query the warehouse (optional)

```powershell
docker compose exec postgres psql -U <POSTGRES_USER from .env> -d warehouse
```

Database `warehouse`, schemas `raw`, `staging`, `mart`, `analytics`.

### Stop

```powershell
docker compose down
```
