# ==============================================================================
# QUICKCHEX HRMS BACKEND - TASK_REPO.PY
# Path: Attendance-portal/backend/app/repositories/task_repo.py
# Purpose: Data-access repository with helper functions to create and query task records in the database.
# Connects to: sqlalchemy.orm (Session) and app/models/task_model.py (Task). Note: task_model.py currently defines DailyTask rather than Task.
# Primary Functions:
#   • create_task()
#   • get_tasks_by_user()
#   • get_all_tasks()
#   • get_task_by_id()
# ==============================================================================

# Import SQLAlchemy Session type and Task ORM model.
from sqlalchemy.orm import Session
from app.models.task_model import Task
 
 
# Function: create_task
# Purpose: Insert a new task record into the database and return it with generated fields populated.
# Inputs: db (Session), task (Task ORM instance).
# Outputs: Persisted and refreshed Task instance.
def create_task(db: Session, task: Task):
    # Stage, commit, and refresh the new task row so database-generated fields are loaded.
    db.add(task)
    db.commit()
    db.refresh(task)
    return task
 
 
# Function: get_tasks_by_user
# Purpose: Fetch all tasks assigned to a specific user ID.
# Inputs: db (Session), user_id (int).
# Outputs: List of matching Task instances.
def get_tasks_by_user(db: Session, user_id: int):
    # Query tasks filtered by the assignee's user ID.
    return db.query(Task).filter(Task.assigned_to == user_id).all()
 
 
# Function: get_all_tasks
# Purpose: Fetch every task record in the table.
# Inputs: db (Session).
# Outputs: List of all Task instances.
def get_all_tasks(db: Session):
    # Query all task rows without filters.
    return db.query(Task).all()
 
 
# Function: get_task_by_id
# Purpose: Fetch a single task record by its primary key ID.
# Inputs: db (Session), task_id (int).
# Outputs: Matching Task instance, or None if not found.
def get_task_by_id(db: Session, task_id: int):
    # Query the task table for the matching primary key ID.
    return db.query(Task).filter(Task.id == task_id).first()
 