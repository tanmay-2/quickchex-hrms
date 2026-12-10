# Daily task management and Excel export service.
# Connected files: app/models/task_model.py (DailyTask ORM model), app/api/v1/endpoints/ (task routes),
# and openpyxl for generating downloadable monthly task spreadsheets.

# Standard library, FastAPI, SQLAlchemy, and Excel export imports
from sqlalchemy.orm import Session
from datetime import date, datetime
from fastapi import HTTPException
from app.models.task_model import DailyTask
import calendar
from io import BytesIO
from openpyxl import Workbook
from typing import Optional, Iterable


# Purpose: Lightweight in-memory binary stream wrapper backed by BytesIO, supporting context management.
# Inputs: Optional initial bytes on construction.
# Outputs: File-like stream object exposing read/write/seek/getvalue methods.
class stream:
    # Purpose: Initialize the underlying BytesIO buffer with optional starting bytes.
    # Inputs: initial (Optional[bytes]).
    # Outputs: None.
    def __init__(self, initial: Optional[bytes] = None):
        self._buf = BytesIO(initial) if initial is not None else BytesIO()

    # Purpose: Read up to size bytes from the buffer.
    # Inputs: size (int, -1 reads all remaining bytes).
    # Outputs: bytes read from the buffer.
    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    # Purpose: Write bytes into the buffer.
    # Inputs: data (bytes).
    # Outputs: Number of bytes written (int).
    def write(self, data: bytes) -> int:
        return self._buf.write(data)

    # Purpose: Move the current stream cursor position.
    # Inputs: offset (int) and whence (int, default 0).
    # Outputs: New cursor position (int).
    def seek(self, offset: int, whence: int = 0) -> int:
        return self._buf.seek(offset, whence)

    # Purpose: Return the current cursor offset in the buffer.
    # Inputs: None.
    # Outputs: Current byte position (int).
    def tell(self) -> int:
        return self._buf.tell()

    # Purpose: Close and release the underlying BytesIO buffer.
    # Inputs: None.
    # Outputs: None.
    def close(self) -> None:
        self._buf.close()

    # Purpose: Return all bytes currently stored in the buffer.
    # Inputs: None.
    # Outputs: Full buffer contents as bytes.
    def getvalue(self) -> bytes:
        return self._buf.getvalue()

    # Purpose: Read bytes directly into a pre-allocated writable buffer.
    # Inputs: b (writable bytes-like object).
    # Outputs: Number of bytes read (int).
    def readinto(self, b) -> int:
        return self._buf.readinto(b)

    # Purpose: Read a single line from the buffer.
    # Inputs: None.
    # Outputs: Next line as bytes.
    def readline(self) -> bytes:
        return self._buf.readline()

    # Purpose: Read all remaining lines from the buffer.
    # Inputs: None.
    # Outputs: List of byte lines.
    def readlines(self) -> list:
        return self._buf.readlines()

    # Purpose: Write a sequence of byte chunks to the buffer.
    # Inputs: lines (Iterable[bytes]).
    # Outputs: None.
    def writelines(self, lines: Iterable[bytes]) -> None:
        self._buf.writelines(lines)

    # Purpose: Flush any buffered writes.
    # Inputs: None.
    # Outputs: None.
    def flush(self) -> None:
        return self._buf.flush()

    # Purpose: Report whether random-access seeking is supported.
    # Inputs: None.
    # Outputs: True if seekable (bool).
    def seekable(self) -> bool:
        return self._buf.seekable()

    # Purpose: Enter a `with` context block returning this stream instance.
    # Inputs: None.
    # Outputs: self.
    def __enter__(self):
        return self

    # Purpose: Close the stream automatically when exiting a `with` block.
    # Inputs: exc_type, exc, tb exception details if raised.
    # Outputs: False so exceptions propagate normally.
    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
 
 
# Purpose: Create a new daily task entry or update the existing one for a given sheet and date.
# Inputs: db (SQLAlchemy Session), data (request payload with monthly_sheet_id, task_date, task_title, description), user (current user object with role).
# Outputs: Saved DailyTask ORM record; raises HTTPException(400) if an employee targets a date other than today.
def create_or_update_task(db: Session, data, user):
    today = date.today()
 
    # Employees may only log or edit tasks for today; managers/admins are unrestricted
    if user.role.lower() == "employee" and data.task_date != today:
        raise HTTPException(
            status_code=400,
            detail="You can only create/update today's task"
        )
 
    # Check whether a task record already exists for this monthly sheet and date
    existing = db.query(DailyTask).filter(
        DailyTask.monthly_sheet_id == data.monthly_sheet_id,
        DailyTask.task_date == data.task_date
    ).first()
 
    # Update existing task in place if found
    if existing:
        existing.task_title = data.task_title
        existing.description = data.description
        db.commit()
        db.refresh(existing)
        return existing
 
    # Otherwise create and persist a new DailyTask row
    new_task = DailyTask(
        monthly_sheet_id=data.monthly_sheet_id,
        task_date=data.task_date,
        task_title=data.task_title,
        description=data.description
    )
 
    db.add(new_task)
    db.commit()
    db.refresh(new_task)
    return new_task
 
 
# Purpose: Fetch all daily tasks linked to a specific monthly sheet ID.
# Inputs: db (SQLAlchemy Session), sheet_id (int).
# Outputs: List of matching DailyTask ORM objects.
def get_tasks_by_sheet(db: Session, sheet_id: int):
    return db.query(DailyTask).filter(
        DailyTask.monthly_sheet_id == sheet_id
    ).all()
 
 
# Legacy single-sheet get_monthly_tasks implementation kept commented out for reference:
# def get_monthly_tasks(db: Session, sheet_id: int, month: str):
#     """
#     month format: YYYY-MM
#     """
 
#     year, month_num = map(int, month.split("-"))
#     total_days = calendar.monthrange(year, month_num)[1]
 
#     # 🔥 FILTER ONLY MONTH DATA (IMPORTANT FIX)
#     start_date = date(year, month_num, 1)
#     end_date = date(year, month_num, total_days)
 
#     tasks = db.query(DailyTask).filter(
#         DailyTask.monthly_sheet_id == sheet_id,
#         DailyTask.task_date.between(start_date, end_date)
#     ).all()
 
#     task_map = {
#         task.task_date: f"{task.task_title} - {task.description or ''}"
#         for task in tasks
#     }
 
#     result = []
 
#     for day in range(1, total_days + 1):
#         current_date = date(year, month_num, day)
 
#         if current_date.weekday() == 6:
#             task_value = "SUNDAY"
#         elif current_date in task_map:
#             task_value = task_map[current_date]
#         else:
#             task_value = "No Task"
 
#         result.append({
#             "date": current_date,
#             "task": task_value
#         })
 
#     return result
 
 
# Purpose: Build a day-by-day task summary for an entire month, scoped by the user's role.
# Inputs: db (SQLAlchemy Session), user (current user with role), sheet_id (int), month (str in 'YYYY-MM' format).
# Outputs: List of dicts per calendar day with keys 'date' and 'tasks' (marking Sundays and empty days).
def get_monthly_tasks(db: Session, user, sheet_id: int, month: str):
    """
    month format: YYYY-MM
    """
 
    # Parse year and month and compute the first and last calendar date of the month
    year, month_num = map(int, month.split("-"))
    total_days = calendar.monthrange(year, month_num)[1]
 
    start_date = date(year, month_num, 1)
    end_date = date(year, month_num, total_days)
 
    # Query tasks across the month: employees see only their sheet; team leads and admins see all sheets
    role = user.role.lower()
 
    if role == "employee":
        tasks = db.query(DailyTask).filter(
            DailyTask.monthly_sheet_id == sheet_id,
            DailyTask.task_date.between(start_date, end_date)
        ).all()
 
    elif role == "team lead":
        tasks = db.query(DailyTask).filter(
            DailyTask.task_date.between(start_date, end_date)
        ).all()
 
    elif role == "admin":
        tasks = db.query(DailyTask).filter(
            DailyTask.task_date.between(start_date, end_date)
        ).all()
 
    else:
        tasks = []
 
    # Group fetched tasks by date so each day can hold one or more employee entries
    task_map = {}
    for task in tasks:
        task_map.setdefault(task.task_date, []).append({
            "task": f"{task.task_title} - {task.description or ''}",
            "employee_name": getattr(task, "employee_name", "N/A")
        })
 
    # Build one entry for every day of the month, labeling Sundays and days without tasks
    result = []
    for day in range(1, total_days + 1):
        current_date = date(year, month_num, day)
 
        if current_date.weekday() == 6:
            result.append({
                "date": current_date,
                "tasks": [{"task": "SUNDAY", "employee_name": ""}]
            })
            continue
 
        if current_date in task_map:
            result.append({
                "date": current_date,
                "tasks": task_map[current_date]
            })
        else:
            result.append({
                "date": current_date,
                "tasks": [{"task": "No Task", "employee_name": ""}]
            })
 
    return result
 
 
# Purpose: Export the monthly task schedule produced by get_monthly_tasks() into an in-memory .xlsx workbook.
# Inputs: data (list of day dicts with 'date' and 'tasks' from get_monthly_tasks()).
# Outputs: BytesIO stream positioned at byte 0 containing the formatted Excel workbook.
def export_monthly_tasks(data):
    """
    Builds an .xlsx file from the list returned by get_monthly_tasks().
    """
    # Create workbook and write column headers
    wb = Workbook()
    ws = wb.active
    ws.title = "Monthly Tasks"

    ws.append(["Date", "Day", "Employee", "Task"])

    # Populate one Excel row per task entry for each day
    for row in data:
        current = row.get("date")
        day_name = current.strftime("%A") if current else ""
        date_str = current.strftime("%d-%m-%Y") if current else ""

        for item in row.get("tasks", []):
            ws.append([
                date_str,
                day_name,
                item.get("employee_name", ""),
                item.get("task", ""),
            ])

    # Auto-fit column widths based on cell text length (capped at 60 characters)
    for column in ws.columns:
        width = max((len(str(c.value)) for c in column if c.value), default=0)
        ws.column_dimensions[column[0].column_letter].width = min(width + 2, 60)

    # Save workbook to an in-memory binary stream and rewind for download
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream