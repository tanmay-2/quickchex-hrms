# ==============================================================================
# Defines the shared SQLAlchemy declarative Base class for all ORM models.
# Connected modules: sqlalchemy.orm, app.models.*, app.db.init_db.
# ==============================================================================

# SQLAlchemy declarative base factory
from sqlalchemy.orm import declarative_base

# Base class inherited by every SQLAlchemy model in app/models/
Base = declarative_base()

# Do not import ORM models here; keep model imports in init_db.py to prevent circular imports.
