FROM apache/superset:4.0.2

USER root
RUN pip install --no-cache-dir psycopg2-binary
COPY docker/superset/superset_config.py /app/pythonpath/superset_config.py
USER superset
