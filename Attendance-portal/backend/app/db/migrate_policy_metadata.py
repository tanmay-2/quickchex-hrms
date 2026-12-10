# Migration helper that adds policy metadata columns to the `policies` table.
# Connected to: `app.db.session.engine` and the `policies` database table.

# SQLAlchemy schema inspection and raw SQL helpers, plus the shared DB engine
from sqlalchemy import inspect, text

from app.db.session import engine


# Purpose: Add missing metadata columns (`category`, dates, version, `status`) to `policies`.
# Inputs: None.
# Outputs: None (updates the `policies` table schema in place if it exists).
def migrate_policy_metadata():
    """Add the policy fields used by the live portal to existing databases."""
    # Inspect the database and skip migration if the `policies` table does not exist yet
    inspector = inspect(engine)
    if not inspector.has_table("policies"):
        return

    # Collect existing column names and define the metadata columns to backfill
    existing = {column["name"] for column in inspector.get_columns("policies")}
    additions = {
        "category": "VARCHAR(100) NOT NULL DEFAULT 'General'",
        "publish_date": "VARCHAR(20)",
        "updated_date": "VARCHAR(20)",
        "version_number": "VARCHAR(30) NOT NULL DEFAULT '1.0'",
        "status": "VARCHAR(30) NOT NULL DEFAULT 'Published'",
    }
    # Run an atomic transaction to add each missing column to `policies`
    with engine.begin() as connection:
        for column_name, column_definition in additions.items():
            if column_name not in existing:
                connection.execute(text(
                    f"ALTER TABLE policies ADD COLUMN {column_name} {column_definition}"
                ))
