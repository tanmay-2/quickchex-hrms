# ==============================================================================
# File: Attendance-portal/backend/app/models/profile_model.py
# Purpose: Defines the SQLAlchemy ORM model for employee master profiles, including
#          personal details, employment history, statutory flags, and login credentials.
# Connected modules/tables:
#   - Inherits Base from app.db.base
#   - Maps to table: profile_master
#   - Relationships: MonthlySheet (monthly_sheets), LeaveRequest (leave_requests)
# ==============================================================================

# Import SQLAlchemy ORM relationship, column types, and shared declarative Base
from sqlalchemy.orm import relationship
from sqlalchemy import Column, Integer, String, Date, Boolean
from app.db.base import Base

# Purpose: Represent an employee's master HR profile, statutory settings, and credentials.
# Inputs: Employee personal, employment, statutory, and authentication column values.
# Outputs: Profile ORM instance mapped to the 'profile_master' table.
class Profile(Base):
    # Target database table name
    __tablename__ = "profile_master"

    # Primary key and unique employee code
    id = Column(Integer, primary_key=True, index=True)

    emp_code = Column(String, unique=True, index=True)

    # Personal identity, contact, and demographic fields
    first_name = Column(String)
    middle_name = Column(String)
    last_name = Column(String)
    email = Column(String)

    mobile_no = Column(String)

    gender = Column(String)
    dob = Column(Date)
    marital_status = Column(String)
    blood_group = Column(String, nullable=True)

    # Government ID numbers, family details, and residential address
    pan_no = Column(String)
    aadhar_no = Column(String)

    father_name=Column(String)
    mother_name=Column(String)
    family_contact=Column(String)

    address1=Column(String)
    address2=Column(String)
    country=Column(String)
    state=Column(String)
    city=Column(String)
    pincode=Column(String)

    # Employment type, effective dates, confirmation, job role, and reporting hierarchy
    employment_type=Column(String)
    skill_level=Column(String)
    emp_effective_from=Column(String)
    emp_effective_to=Column(String)
    confirmation_due=Column(String)
    confirmation_date=Column(String)
    employment_status=Column(String)
    job_effective_from=Column(String)
    job_effective_to=Column(String)
    branch_location=Column(String)
    role=Column(String)
    designation = Column(String)
    department = Column(String)
    reporting_supervisor=Column(String)
    
    
    emp_join_date = Column(Date)
    about = Column(String, nullable=True)

    

    # Statutory compliance applicability flags and tax regime details
    pf_applicable = Column(Boolean)
    esic_applicable = Column(Boolean)
    pt_applicable = Column(Boolean)
    lwf_applicable = Column(Boolean)
    it_applicable = Column(Boolean)
    gratuity_applicable = Column(Boolean)
    nps_applicable = Column(Boolean)
    pran_number = Column(Boolean)
    tax_regime = Column(String)
    tax_regime_updated_at = Column(Date)
    tax_regime_updated_by = Column(String)
    decimal_rates_allowed = Column(Boolean)
    tax_no_on_pan = Column(Boolean)

    # Authentication credentials and optional profile image path
    password_hash = Column(String(255), nullable=False)
    must_change_password = Column(Boolean, default=True, nullable=False)
    profile_image = Column(String(255), nullable=True)

    # Bidirectional ORM relationships to monthly attendance sheets and leave requests
    sheets = relationship("MonthlySheet", back_populates="employee")
    leaves = relationship("LeaveRequest", back_populates="employee")