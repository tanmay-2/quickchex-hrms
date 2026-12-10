# ==============================================================================
# QUICKCHEX HRMS BACKEND - PROFILE_REPOSITORY.PY
# Path: Attendance-portal/backend/app/repositories/profile_repository.py
# Purpose: Data access repository for looking up, creating, and updating employee
#          profile records.
# Connected Modules / Tables:
#   - app.models.profile_model.Profile (ORM model)
#   - profile_master (database table mapped by Profile)
# ==============================================================================

# Import SQLAlchemy session and the Profile ORM model
from sqlalchemy.orm import Session
from app.models.profile_model import Profile


# Look up a single employee profile by email address.
# Inputs: db (SQLAlchemy Session), email (str).
# Outputs: Matching Profile instance, or None if not found.
def get_profile_by_email(db: Session, email: str):
    # Query profile_master filtering by email
    return db.query(Profile).filter(Profile.email == email).first()


# Look up a single employee profile by its numeric primary key ID.
# Inputs: db (SQLAlchemy Session), user_id (int).
# Outputs: Matching Profile instance, or None if not found.
def get_profile_by_id(db: Session, user_id: int):
    # Query profile_master filtering by id
    return db.query(Profile).filter(Profile.id == user_id).first()

# Look up a single employee profile by employee code.
# Inputs: db (SQLAlchemy Session), emp_code (str).
# Outputs: Matching Profile instance, or None if not found.
def get_by_emp_code(db: Session, emp_code: str):
    # Query profile_master filtering by emp_code
    return db.query(Profile).filter(Profile.emp_code == emp_code).first()


# Create and persist a new employee profile record from field data.
# Inputs: db (SQLAlchemy Session), data (dict of Profile column values).
# Outputs: Newly created and refreshed Profile model instance.
def create_profile(db: Session, data):
    # Instantiate, add, commit, and refresh the new Profile row
    profile = Profile(**data)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


# Update an existing employee profile with non-None fields from a dictionary.
# Inputs: db (SQLAlchemy Session), profile (Profile instance), data (dict of fields to update).
# Outputs: Updated and refreshed Profile model instance.
def update_profile(db: Session, profile: Profile, data: dict):
    # Apply only non-None values so omitted/null fields do not overwrite existing data
    for key, value in data.items():
        if value is not None:
            setattr(profile, key, value)

    # Persist changes and reload updated attributes from the database
    db.commit()
    db.refresh(profile)
    return profile