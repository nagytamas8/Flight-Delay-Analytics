# Flight Delay BI: weather vs. network position

End-to-end BI system that asks: **how much of flight delay is explained by weather and by an airport's / route's position in the network, and which airports and routes are riskiest?**

## Demo video

A narrated screen recording of the code, the full pipeline and the dashboards is included in this repository:

**[docs/NagyTamas-JJILXY.mp4](docs/NagyTamas-JJILXY.mp4)**

## How to run

Requirements: Docker + Docker Compose, about 8 GB RAM for the full 5.8 M-row dataset.

1. **Create the settings file**
   Create a `.env` from `.env.example`. Edit the passwords there if you want.

2. **Get the data**

   ```bash
   make data
   ```

   Downloads OpenFlights and the Kaggle dataset `usdot/flight-delays` (needs a Kaggle token in `~/.kaggle/kaggle.json`). The weather data is downloaded by the pipeline from the Open-Meteo API (the first run takes a while, later runs use the cache).

   Offline alternative with synthetic sample data: `make sample`, then set `WEATHER_MODE=synthetic` and `ML_SAMPLE_MOD=1` in `.env`.

3. **Start the services** (PostgreSQL, Airflow, Superset)

   ```bash
   docker compose up -d --build
   ```

4. **Run the pipeline**

   Open Airflow at <http://localhost:8080> (admin / admin) and trigger the DAG `flight_bi_pipeline`, or run `make trigger`.
   Wait until all tasks are green. The last task builds the Superset dashboard.

5. **Open the dashboard**

   Superset: <http://127.0.0.1:8088> (admin / admin) → dashboard **Flight Delay Risk**.
   (If login fails, use `127.0.0.1` instead of `localhost` or an incognito window, because Airflow and Superset share a cookie name on `localhost`.)

6. **Query the warehouse (optional)**

   ```bash
   docker compose exec postgres psql -U admin -d warehouse
   ```

   Database `warehouse`, schemas `raw`, `staging`, `mart`, `analytics`. The user and password are the ones in your `.env`.

On Windows without WSL, run the commands in PowerShell and use the PowerShell equivalents of `make` targets (`docker compose ...`).
