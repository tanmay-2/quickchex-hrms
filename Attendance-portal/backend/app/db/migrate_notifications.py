# ==============================================================================
# Creates or updates the notifications table and adds notification-read flags to
# dynamic leave and regularization tables.
# Connected modules/tables: app.db.session, app.db.base,
#   app.models.notification_model (Notification), notifications,
#   regularization*, leave*.
# ==============================================================================

# Logging, SQLAlchemy schema inspection, engine, and Notification model imports
import logging
from sqlalchemy import inspect, text
from app.db.session import engine
from app.db.base import Base
from app.models.notification_model import Notification

# Logger for reporting schema migration actions and warnings
logger = logging.getLogger("uvicorn.error")

# Purpose: Ensure the notifications table and dynamic leave/regularization read flags exist.
# Inputs: None (uses the configured SQLAlchemy engine).
# Outputs: None (creates or alters database tables in place).
def migrate_notification_table():
    """Ensure the notifications table exists and has all required fields."""
    # Create the notifications table from its ORM definition if it is missing
    inspector = inspect(engine)
    if not inspector.has_table("notifications"):
        Notification.__table__.create(bind=engine, checkfirst=True)
        logger.info("Created 'notifications' table successfully.")
        return

    # Collect existing column names and define columns that may need to be added
    existing = {column["name"] for column in inspector.get_columns("notifications")}
    additions = {
        "recipient_user_id": "INTEGER",
        "recipient_emp_code": "VARCHAR(50)",
        "recipient_role": "VARCHAR(50)",
        "notification_type": "VARCHAR(50) DEFAULT 'POLICY_UPDATED'",
        "title": "VARCHAR(255)",
        "message": "TEXT",
        "reference_type": "VARCHAR(50) DEFAULT 'POLICY'",
        "reference_id": "INTEGER",
        "metadata": "JSON",
        "is_read": "BOOLEAN DEFAULT 0",
        "created_at": "TIMESTAMP",
        "read_at": "TIMESTAMP",
    }
    # Apply missing columns to notifications and dynamic leave/regularization tables
    with engine.begin() as connection:
        # Add each missing column to the notifications table
        for column_name, column_definition in additions.items():
            if column_name not in existing:
                try:
                    connection.execute(text(
                        f"ALTER TABLE notifications ADD COLUMN {column_name} {column_definition}"
                    ))
                    logger.info(f"Added column {column_name} to 'notifications' table.")
                except Exception as e:
                    logger.warning(f"Could not add column {column_name} to 'notifications': {e}")

        # Ensure all dynamic regularization and leave tables have an is_notif_read flag
        all_tables = inspector.get_table_names()
        dynamic_targets = [
            t for t in all_tables 
            if t.startswith("regularization") or t.startswith("leave")
        ]
        for tbl in dynamic_targets:
            tbl_cols = {c["name"] for c in inspector.get_columns(tbl)}
            if "is_notif_read" not in tbl_cols:
                try:
                    connection.execute(text(f"ALTER TABLE {tbl} ADD COLUMN is_notif_read BOOLEAN DEFAULT FALSE"))
                    logger.info(f"Added 'is_notif_read' column to '{tbl}' table.")
                except Exception as e:
                    logger.warning(f"Could not add 'is_notif_read' to '{tbl}': {e}")
