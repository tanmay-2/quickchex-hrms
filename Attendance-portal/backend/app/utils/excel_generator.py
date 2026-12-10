# Purpose: Generates formatted monthly task Excel reports in memory for download endpoints.
# Connected modules/tables: pandas, xlsxwriter engine, io.BytesIO; consumes task query result rows.

# Standard library and pandas imports
import io
import pandas as pd
 
# Purpose: Convert task report rows into a formatted in-memory Excel workbook stream.
# Inputs: data (iterable of row objects with emp_code, employee_name, department, designation, task_date, task_title, description, status).
# Outputs: io.BytesIO stream positioned at byte 0 containing the .xlsx workbook.
def generate_monthly_excel(data):
    """
    Transforms database results into a formatted Excel byte stream.
    Requirement: All employees, Employee Name, Task Description, Date.
    """
    # Map each query row into a column-labeled dictionary
    report_list = []
    for row in data:
        report_list.append({
            "EMP Code": row.emp_code,
            "Employee Name": row.employee_name,
            "Department": row.department,
            "Designation": row.designation,
            "Task Date": row.task_date,
            "Task Title": row.task_title,
            "Description": row.description,
            "Status": row.status
        })
 
    # Build DataFrame and allocate in-memory output buffer
    df = pd.DataFrame(report_list)
 
    output = io.BytesIO()
   
    # Write DataFrame to an Excel sheet and configure column widths using xlsxwriter
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Monthly Tasks')
       
        # Access workbook and worksheet handles for styling
        workbook  = writer.book
        worksheet = writer.sheets['Monthly Tasks']
 
        # Define header cell format
        header_format = workbook.add_format({
            'bold': True,
            'text_wrap': True,
            'valign': 'top',
            'fg_color': '#D7E4BC',
            'border': 1
        })
 
        # Set readable widths per column range
        worksheet.set_column('A:B', 15) # Emp Code & Name
        worksheet.set_column('C:D', 20) # Dept & Designation
        worksheet.set_column('E:E', 12) # Date
        worksheet.set_column('F:G', 40) # Title & Description
        worksheet.set_column('H:H', 12) # Status
 
    # Rewind buffer to the start so callers can stream it directly
    output.seek(0)
    return output
 