# ==============================================================================
# QUICKCHEX HRMS BACKEND - TICKET_MODEL.PY
# Path: Attendance-portal/backend/app/models/ticket_model.py
# Purpose: Defines the SQLAlchemy ORM model for the 'tickets' table and Pydantic
#          request/response schemas for creating, updating, and reading helpdesk tickets.
# Connected Modules / Tables:
#   - app.db.base.Base (ORM base class)
#   - tickets (database table mapped by Ticket)
#   - profile_master (referenced externally to resolve employee_name in responses)
# ==============================================================================

# Import SQLAlchemy column types, SQL functions, ORM Base, Pydantic models, and typing helpers
from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.sql import func
from app.db.base import Base 
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional

# SQLAlchemy ORM model for support/HR helpdesk tickets stored in the 'tickets' table.
# Inputs/Outputs: Maps columns in the 'tickets' table to Python object attributes.
class Ticket(Base):
    # Target database table name
    __tablename__ = "tickets"

    # Primary key and basic ticket content columns
    id = Column(Integer, primary_key=True, index=True)
    created_by = Column(String) 
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String, default="Open")

    # Ticket classification and triage columns
    impact = Column(String, nullable=True)
    urgency = Column(String, nullable=True)
    priority = Column(String, nullable=True)
    category = Column(String, nullable=True, default="General Query")

    # File attachment metadata and ticket closure details
    attachment_name = Column(String, nullable=True)
    attachment_path = Column(String, nullable=True)
    close_reason = Column(Text, nullable=True)
    closed_by = Column(String, nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Creation and modification timestamps (default=func.now() populates created_at immediately in Python)
    created_at = Column(DateTime(timezone=True), default=func.now(), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())



# Pydantic request schema for creating a new ticket.
# Inputs: title, and optional description, category, impact, and urgency.
# Outputs: Validated ticket creation payload.
class TicketCreate(BaseModel):
    # Required ticket title and optional details with sensible defaults
    title: str
    description: str | None = ""
    category: str | None = "General Query"
    impact: str | None = "Low"
    urgency: str | None = "Low"

# Pydantic request schema for changing a ticket's status or closing it.
# Inputs: status, and optional reason / close_reason text.
# Outputs: Validated status-update payload.
class TicketUpdateStatus(BaseModel):
    # New status and optional closure explanation fields
    status: str
    reason: str | None = None
    close_reason: str | None = None

# Pydantic response schema returned when reading or listing tickets.
# Inputs: Ticket ORM attributes (via Config.from_attributes) plus resolved display fields.
# Outputs: Serialized ticket response object for the frontend.
class TicketResponse(BaseModel):
    # Core ticket details and author information
    id: int
    title: str
    description: str
    category: str | None = "General Query"
    status: str
    created_by: str
    # Employee name resolved from profile_master
    employee_name: str | None = None
    created_at: datetime | None = None
    
    # Triage priority fields, attachment info, and closure metadata
    impact: str | None = None
    urgency: str | None = None
    priority: str | None = None
    attachment_name: str | None = None
    attachment_url: str | None = None
    close_reason: str | None = None
    closed_by: str | None = None
    closed_at: datetime | None = None

    # Pydantic model configuration allowing construction directly from ORM instances.
    # Inputs/Outputs: Enables from_attributes so SQLAlchemy Ticket models serialize cleanly.
    class Config:
        # Read fields from ORM model attributes instead of requiring a dict
        from_attributes = True
