# ==============================================================================
# QUICKCHEX HRMS BACKEND - USER_REPO.PY
# Path: Attendance-portal/backend/app/repositories/user_repo.py
# Purpose: Data-access repository providing database read and write operations for User records.
# Connects to: sqlalchemy.orm (Session), app/models/user.py (User), and app/services/user_service.py.
# Primary Functions:
#   • get_user_by_email()
#   • get_user_by_id()
#   • get_all_users()
#   • create_user()
# ==============================================================================

# Import SQLAlchemy Session type and User ORM model.
from sqlalchemy.orm import Session
from app.models.user import User



# Function: get_user_by_email
# Purpose: Look up a user record by email address.
# Inputs: db (Session), email (str).
# Outputs: Matching User instance, or None if not found.
def get_user_by_email(db: Session, email: str):
    # Query the users table for the first record matching the given email.
    return db.query(User).filter(User.email == email).first()


# Function: get_user_by_id
# Purpose: Look up a user record by primary key ID.
# Inputs: db (Session), user_id (int).
# Outputs: Matching User instance, or None if not found.
def get_user_by_id(db: Session, user_id: int):
    # Query the users table for the first record matching the given user ID.
    return db.query(User).filter(User.id == user_id).first()


# Function: get_all_users
# Purpose: Fetch all user records from the database.
# Inputs: db (Session).
# Outputs: List of all User instances.
def get_all_users(db: Session):
    # Query all rows from the users table.
    return db.query(User).all()


# Function: create_user
# Purpose: Persist a new User record to the database and reload generated fields.
# Inputs: db (Session), user (User ORM instance).
# Outputs: Persisted and refreshed User instance.
def create_user(db: Session, user: User):
    # Stage, commit, and refresh the new user row in the database session.
    db.add(user)
    db.commit()
    db.refresh(user)
    return user