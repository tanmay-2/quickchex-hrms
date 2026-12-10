# Purpose: Business logic for creating users and fetching formatted user records.
# Connected modules/tables: app.repositories.user_repo, app.models.user (User), app.models.role (Role), app.schemas.user, app.core.security.

# SQLAlchemy, FastAPI, repository, model, schema, and security imports
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.repositories.user_repo import (
    create_user,
    get_user_by_email,
    get_user_by_id,
    get_all_users,
)
from app.models.user import User
from app.models.role import Role
from app.schemas.user import UserCreate
from app.core.security import hash_password


# Purpose: Serialize a User ORM object into the API response dictionary.
# Inputs: user (User).
# Outputs: Dict with id, name, email, role name, and is_active.
def format_user_response(user: User):
    return {
        "id": user.id,
        "name": user.username,   # Map stored username to response name field
        "email": user.email,
        "role": user.role.name if user.role else None,
        "is_active": user.is_active,
    }

# Purpose: Validate uniqueness and role, hash password, and create a new user.
# Inputs: db (Session), data (UserCreate).
# Outputs: Formatted user dict; raises HTTPException(400) on duplicate email or invalid role.
def create_user_service(db: Session, data: UserCreate):
    # Reject duplicate email registration
    existing_user = get_user_by_email(db, data.email)
    if existing_user:
        raise HTTPException(status_code=400, detail="User already exists")

    # Verify the requested role exists
    role = db.query(Role).filter(Role.name == data.role).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role")

    # Build and persist the new User record
    user = User(
        username=data.name,
        email=data.email,
        password=hash_password(data.password),
        role_id=role.id,
        is_active=True,
    )

    user = create_user(db, user)

    return format_user_response(user)


# Purpose: Fetch the current user profile by ID.
# Inputs: db (Session), user_id (int).
# Outputs: Formatted user dict; raises HTTPException(404) if not found.
def get_me_service(db: Session, user_id: int):
    # Look up user by primary key
    user = get_user_by_id(db, user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return format_user_response(user)


# Purpose: Retrieve and format all users in the system.
# Inputs: db (Session).
# Outputs: List of formatted user dicts.
def get_users_service(db: Session):
    users = get_all_users(db)
    return [format_user_response(user) for user in users]