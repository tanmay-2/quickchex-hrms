# ==============================================================================
# Commented-out reference template showing how models are registered in init_db.py.
# Connected modules: app.db.base, app.db.init_db, app.models.*.
# ==============================================================================

# Reference snippet (inactive; kept for documentation only)
# app/db/init_db.py

# from app.db.base import Base

# Import all models at the top of init_db.py before create_all
# from app.models.user import User
# from app.models.attendance import Attendance
# from app.models.role import Role
# from app.models.otp import OTP
# from app.models.regularization import Regularization
# from app.models.location import Location
# from app.models.task_model import DailyTask
# from app.models.monthly_sheet_model import MonthlySheet
# from app.models.profile_model import Profile

# ... the rest of your existing init_db.py code ...
# (e.g., Base.metadata.create_all(bind=engine))