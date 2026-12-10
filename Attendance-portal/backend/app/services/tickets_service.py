# Purpose: Handles support ticket creation, retrieval, status updates, and priority calculation.
# Connected modules/tables: app.models.ticket_model (Ticket table), app.repositories.profile_repository.

# Repository, ORM session, and Ticket model imports
from app.repositories.profile_repository import get_profile_by_email

from sqlalchemy.orm import Session
from app.models.ticket_model import Ticket

# Purpose: Insert a new Ticket record into the database.
# Inputs: db (Session), data (dict of Ticket fields).
# Outputs: Newly created Ticket instance.
def create_ticket(db, data):
    ticket = Ticket(**data)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket

# Purpose: Retrieve all support tickets.
# Inputs: db (Session).
# Outputs: List of all Ticket objects.
def get_all_tickets(db):
    return db.query(Ticket).all()

# Purpose: Retrieve all tickets created by a specific user email.
# Inputs: db (Session), email (str).
# Outputs: List of Ticket objects matching created_by.
def get_user_tickets(db, email):
    return db.query(Ticket).filter(Ticket.created_by == email).all()

# Purpose: Update the status of an existing ticket by ID.
# Inputs: db (Session), ticket_id (int), status (str).
# Outputs: Updated Ticket object, or None if not found.
def update_ticket_status(db, ticket_id, status):
    # Look up ticket and update status if found
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        ticket.status = status
        db.commit()
    return ticket

# Purpose: Build ticket payload from user and request schema and create the ticket.
# Inputs: db (Session), user (User-like object with email), data (ticket request object).
# Outputs: Newly created Ticket instance.
def create_ticket_service(db, user, data):
    ticket_data = {
        "title": data.title,
        "description": data.description,
        "created_by": user.email,
    }
    return create_ticket(db, ticket_data)

# Purpose: Determine ticket priority from impact and urgency levels.
# Inputs: impact (str), urgency (str) — expected "High", "Medium", or "Low".
# Outputs: Priority string ("Critical", "High", "Medium", or "Low").
def calculate_priority(impact: str, urgency: str) -> str:
    # Impact-by-urgency priority lookup table
    matrix = {
        "High": {"High": "Critical", "Medium": "High", "Low": "Medium"},
        "Medium": {"High": "High", "Medium": "Medium", "Low": "Low"},
        "Low": {"High": "Medium", "Medium": "Low", "Low": "Low"}
    }
    
    # Default to "Low" when impact or urgency is unrecognized
    return matrix.get(impact, {}).get(urgency, "Low")