# Purpose: Provides CRUD operations for company policy records.
# Connected modules/tables: app.models.policy_model (Policy table), sqlalchemy.orm.Session.

# Database session, model, and standard library imports
from sqlalchemy.orm import Session
from app.models.policy_model import Policy
import datetime
import os

# Purpose: Service class encapsulating policy query, creation, and deletion methods.
# Inputs: Static methods accept SQLAlchemy Session and policy fields/ID.
# Outputs: Policy model instances, lists of Policy records, or deletion boolean.
class PolicyService:
    
    # Purpose: Fetch all company policies from the database.
    # Inputs: db (Session).
    # Outputs: List of Policy model objects.
    @staticmethod
    def get_all_policies(db: Session):
        """Combines Repo logic (query) and Service logic (returning data)"""
        return db.query(Policy).all()

    # Purpose: Create and persist a new company policy record with its relative file path.
    # Inputs: db (Session), name, dept, desc, file_name, and optional metadata fields.
    # Outputs: Newly created Policy model instance.
    @staticmethod
    def create_policy(
        db: Session, name: str, dept: str, desc: str, file_name: str,
        category: str = "General", publish_date: str = None,
        updated_date: str = None, version_number: str = "1.0", status: str = "Published",
    ):
        # Build forward-slash relative path matching the mounted static uploads directory
        relative_path = f"uploads/policies/{file_name}"
        
        # Construct and save the Policy record
        db_policy = Policy(
            name=name,
            department=dept,
            description=desc,
            file_path=relative_path, # Matches app.mount static path
            created_date=datetime.date.today(),
            category=category,
            publish_date=publish_date or None,
            updated_date=updated_date or None,
            version_number=version_number,
            status=status,
        )
        db.add(db_policy)
        db.commit()
        db.refresh(db_policy)
        return db_policy

    # Purpose: Delete a policy record by ID if it exists.
    # Inputs: db (Session), policy_id (int).
    # Outputs: True if deleted, False if not found.
    @staticmethod
    def delete_policy(db: Session, policy_id: int):
        """Finds and deletes a record in one place"""
        # Look up the target policy and remove it if present
        policy = db.query(Policy).filter(Policy.id == policy_id).first()
        if policy:
          db.delete(policy)
          db.commit()
          return True
        return False
