import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = os.environ["SUPERSET_DB_URI"]
MAPBOX_API_KEY = os.environ.get("MAPBOX_API_KEY", "")

# Allow the bootstrap script to talk to the REST API without a browser session.
WTF_CSRF_ENABLED = True
WTF_CSRF_EXEMPT_LIST = []
TALISMAN_ENABLED = False
ROW_LIMIT = 100000
SQL_MAX_ROW = 200000
FEATURE_FLAGS = {"DASHBOARD_NATIVE_FILTERS": True}
