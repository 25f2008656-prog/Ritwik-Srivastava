import datetime
import sqlite3
from functools import wraps

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = "supersecretkey"#In a production environment, use a secure and random secret key, and keep it confidential
DATABASE = "database.db"

COMPANY_APPROVAL = {
    0: "Pending",
    1: "Approved",
    2: "Rejected",
}
APPLICATION_STATUS = {"Applied", "Shortlisted", "Selected", "Rejected"}


def get_db():#Establish a database connection
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_column(cursor, table, column, ddl):#Checks if a column exists in a table, and adds it if missing
    cursor.execute(f"PRAGMA table_info({table})")#Fetches the schema information for the specified table to check if the column already exists
    existing = {row[1] for row in cursor.fetchall()}
    if column not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def parse_date(date_text):#Parses a date string in YYYY-MM-DD format and returns a date object, or None if invalid
    try:
        return datetime.datetime.strptime(date_text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def login_required(view_func):#Decorator to ensure user is logged in
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapper


def role_required(*roles):#Decorator to ensure user has one of the specified roles
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            if session.get("user_role") not in roles:
                abort(403)
            return view_func(*args, **kwargs)

        return wrapper

    return decorator


def init_db():#Initialize the database and create tables if they don't exist
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            is_approved INTEGER DEFAULT 0,
            is_active INTEGER DEFAULT 1,
            name TEXT,
            contact TEXT,
            company_name TEXT,
            hr_contact TEXT,
            website TEXT,
            resume_path TEXT,
            created_at TEXT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS drives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            job_title TEXT NOT NULL,
            job_description TEXT NOT NULL,
            eligibility TEXT NOT NULL,
            deadline TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            location TEXT,
            ctc TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            drive_id INTEGER NOT NULL,
            applied_on TEXT,
            status TEXT DEFAULT 'Applied',
            notes TEXT,
            UNIQUE(student_id, drive_id)
        )
        """
    )
    # Add missing columns if they don't exist (for backward compatibility)
    ensure_column(cursor, "users", "name", "TEXT")
    ensure_column(cursor, "users", "contact", "TEXT")
    ensure_column(cursor, "users", "company_name", "TEXT")
    ensure_column(cursor, "users", "hr_contact", "TEXT")
    ensure_column(cursor, "users", "website", "TEXT")
    ensure_column(cursor, "users", "resume_path", "TEXT")
    ensure_column(cursor, "users", "created_at", "TEXT")
    ensure_column(cursor, "drives", "location", "TEXT")
    ensure_column(cursor, "drives", "ctc", "TEXT")
    ensure_column(cursor, "drives", "created_at", "TEXT")
    ensure_column(cursor, "drives", "updated_at", "TEXT")
    ensure_column(cursor, "applications", "notes", "TEXT")
    # Create default admin user if not exists
    cursor.execute(
        """
        INSERT OR IGNORE INTO users (id, email, password, role, is_approved, is_active, name, created_at)
        VALUES (1, 'admin@portal.com', 'admin123', 'admin', 1, 1, 'Placement Admin', ?)
        """,
        (datetime.datetime.now().isoformat(),),
    )
    conn.commit()
    conn.close()


@app.route("/")
def home():
    return redirect(url_for("login"))

# Login route to authenticate users and redirect them to their respective dashboards based on role and account status
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"].strip()
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM users
            WHERE email = ? AND password = ? AND is_active = 1
            """,
            (email, password),
        )
        user = cursor.fetchone()
        conn.close()
        if not user:
            flash("Invalid credentials or deactivated account.", "danger")#danger is bootstrap red alert
            return render_template("login.html")
        if user["role"] == "company" and user["is_approved"] != 1:
            msg = (
                "Company is pending admin approval."
                if user["is_approved"] == 0
                else "Company registration has been rejected by admin."
            )
            flash(msg, "warning")
            return render_template("login.html")

        session["user_id"] = user["id"]
        session["user_role"] = user["role"]
        session["user_name"] = user["name"] or user["email"]
        # Role based redirection after login
        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        if user["role"] == "company":
            return redirect(url_for("company_dashboard"))
        return redirect(url_for("student_dashboard"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("login"))

# Student registration route
@app.route("/register/student", methods=["GET", "POST"])
def student_register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        contact = request.form["contact"].strip()
        password = request.form["password"].strip()
        resume_path = request.form.get("resume_path", "").strip()#Optional fields to avoid empty string insertion in database

        conn = get_db()
        cursor = conn.cursor()
        try:
            #Insert new student record with role 'student', approved and active by default, and optional name, contact, and resume path
            cursor.execute(
                """
                INSERT INTO users
                (email, password, role, is_approved, is_active, name, contact, resume_path, created_at)
                VALUES (?, ?, 'student', 1, 1, ?, ?, ?, ?)
                """,
                (email, password, name, contact, resume_path, datetime.datetime.now().isoformat()),
            )
            conn.commit()
            flash("Student registration successful. Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already registered. Use a different email.", "danger")
        finally:
            conn.close()

    return render_template("register_student.html")

# Company registration route
@app.route("/company/register", methods=["GET", "POST"])
def company_register():
    if request.method == "POST":
        company_name = request.form["company_name"].strip()
        email = request.form["email"].strip().lower()
        hr_contact = request.form["hr_contact"].strip()
        website = request.form.get("website", "").strip()
        password = request.form["password"].strip()

        conn = get_db()
        cursor = conn.cursor()
        try:
            cursor.execute(#Inserts new company record with role 'company', pending approval, active by default, and optional website field. The company name is also stored in the name field for easier display purposes.
                """
                INSERT INTO users
                (email, password, role, is_approved, is_active, company_name, hr_contact, website, name, created_at)
                VALUES (?, ?, 'company', 0, 1, ?, ?, ?, ?, ?)
                """,
                (
                    email,
                    password,
                    company_name,
                    hr_contact,
                    website,
                    company_name,
                    datetime.datetime.now().isoformat(),
                ),
            )
            conn.commit()
            flash("Company registration submitted. Wait for admin approval.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already registered. Use a different email.", "danger")
        finally:
            conn.close()

    return render_template("register_company.html")

# Admin dashboard route
@app.route("/admin/dashboard")
@login_required#User must be logged in to access this route
@role_required("admin")#User must have admin role to access this route
def admin_dashboard():
    conn = get_db()
    cursor = conn.cursor()
    stats = {}#Stores dashboard numbers like total students, companies, drives, applications, pending approvals
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='student'")#Fetches total number of students
    stats["students"] = cursor.fetchone()[0]#Total number of students
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='company'")
    stats["companies"] = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM drives")
    stats["drives"] = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM applications")
    stats["applications"] = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users WHERE role='company' AND is_approved=0")
    stats["pending_companies"] = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM drives WHERE status='Pending'")
    stats["pending_drives"] = cursor.fetchone()[0]
    conn.close()
    return render_template("admin_dashboard.html", stats=stats)

# Admin route to view and manage student accounts, with search functionality
@app.route("/admin/students")
@login_required
@role_required("admin")
def admin_students():
    query = request.args.get("q", "").strip()#Gets data from URL(GET Parameters)
    conn = get_db()
    cursor = conn.cursor()
    if query:#If user typed in search bar
        cursor.execute(#Fetches all student records matching the search query and we cast id to text for the comparison because SQLite does not support direct comparison of integers and strings
            """
            SELECT * FROM users
            WHERE role='student' AND (
                CAST(id AS TEXT) LIKE ? OR
                name LIKE ? OR
                email LIKE ? OR
                contact LIKE ?
            )
            ORDER BY id DESC
            """,
            (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"),
        )
    else:
        cursor.execute("SELECT * FROM users WHERE role='student' ORDER BY id DESC")
    students = cursor.fetchall()
    conn.close()
    return render_template("admin_students.html", students=students, query=query)

# Admin route to update student details
@app.route("/admin/student/<int:user_id>/update", methods=["POST"])
@login_required
@role_required("admin")
def admin_update_student(user_id):#Recives ID from URL and updates name and contact of student with that ID
    name = request.form.get("name", "").strip()
    contact = request.form.get("contact", "").strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE users
        SET name=?, contact=?
        WHERE id=? AND role='student'
        """,
        (name or None, contact or None, user_id),
    )#Updates the student record with the new name and contact
    conn.commit()
    conn.close()
    flash("Student details updated.", "success")
    return redirect(url_for("admin_students"))

# Admin route to toggle student account active status
@app.route("/admin/student/<int:user_id>/toggle-active", methods=["POST"])
@login_required
@role_required("admin")
def admin_toggle_student(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT is_active FROM users WHERE id=? AND role='student'", (user_id,))
    row = cursor.fetchone()
    if row:
        next_state = 0 if row["is_active"] else 1#Toggles the active status of the student account
        cursor.execute("UPDATE users SET is_active=? WHERE id=?", (next_state, user_id))
        flash("Student status updated.", "success")
        conn.commit()
    conn.close()
    return redirect(url_for("admin_students"))

# Admin route to view and manage company accounts, with search functionality and filtering by approval status
@app.route("/admin/companies")
@login_required
@role_required("admin")
def admin_companies():
    query = request.args.get("q", "").strip()#Search query for company records
    status = request.args.get("status", "all")#all refers to no filtering, 0 for pending, 1 for approved, 2 for rejected
    clauses = ["role='company'"]
    params = []#Parameters for the SQL query
    if query:
        clauses.append("(CAST(id AS TEXT) LIKE ? OR company_name LIKE ? OR email LIKE ? OR hr_contact LIKE ?)")#Adds search conditions to the SQL query for company ID, name, email, and HR contact
        params.extend([f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"])#Adds the search query parameters for the SQL query
    if status in {"0", "1", "2"}:#Adds filtering condition to the SQL query based on the selected approval status
        clauses.append("is_approved=?")
        params.append(int(status))
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        f"SELECT * FROM users WHERE {' AND '.join(clauses)} ORDER BY id DESC",
        tuple(params),
    )#Fetches company records based on the constructed SQL query with search and filter conditions, ordered by most recent companies first
    companies = cursor.fetchall()
    conn.close()
    return render_template(
        "admin_companies.html",
        companies=companies,
        query=query,
        status=status,
        approval_map=COMPANY_APPROVAL,
    )

# Admin route to update company details
@app.route("/admin/company/<int:user_id>/update", methods=["POST"])
@login_required
@role_required("admin")
def admin_update_company(user_id):
    company_name = request.form.get("company_name", "").strip()
    hr_contact = request.form.get("hr_contact", "").strip()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Updates the company record with the new company name and HR contact
        """
        UPDATE users
        SET company_name=?, hr_contact=?, name=?
        WHERE id=? AND role='company'
        """,
        (company_name or None, hr_contact or None, company_name or None, user_id),
    )
    conn.commit()
    conn.close()
    flash("Company details updated.", "success")
    return redirect(url_for("admin_companies"))

# Admin route to approve company registration
@app.route("/admin/company/<int:user_id>/approve", methods=["POST"])
@login_required
@role_required("admin")
def approve_company(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Updates the company record to set is_approved to 1 (Approved) for the specified company ID
        "UPDATE users SET is_approved=1 WHERE id=? AND role='company'",
        (user_id,),
    )
    conn.commit()
    conn.close()
    flash("Company approved.", "success")
    return redirect(url_for("admin_companies"))

# Admin route to reject company registration
@app.route("/admin/company/<int:user_id>/reject", methods=["POST"])
@login_required
@role_required("admin")
def reject_company(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Updates the company record to set is_approved to 2 (Rejected) for the specified company ID
        "UPDATE users SET is_approved=2 WHERE id=? AND role='company'",
        (user_id,),
    )
    conn.commit()
    conn.close()
    flash("Company rejected.", "warning")
    return redirect(url_for("admin_companies"))

# Admin route to toggle company account active status
@app.route("/admin/company/<int:user_id>/toggle-active", methods=["POST"])
@login_required
@role_required("admin")
def admin_toggle_company(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT is_active FROM users WHERE id=? AND role='company'", (user_id,))#Fetches the current active status of the company account
    row = cursor.fetchone()
    if row:
        next_state = 0 if row["is_active"] else 1#Toggles the active status of the company account
        cursor.execute("UPDATE users SET is_active=? WHERE id=?", (next_state, user_id))
        flash("Company active status updated.", "success")
        conn.commit()
    conn.close()
    return redirect(url_for("admin_companies"))

# Admin route to view and manage drives, with filtering by approval status
@app.route("/admin/drives")
@login_required
@role_required("admin")
def admin_drives():
    status = request.args.get("status", "all")#No filter
    conn = get_db()
    cursor = conn.cursor()
    if status == "all":
        cursor.execute(#Fetches all drive records along with the associated company email and name, ordered by most recent drives first
            """
            SELECT drives.*, users.email, users.company_name
            FROM drives
            JOIN users ON drives.company_id = users.id
            ORDER BY drives.id DESC
            """
        )
    else:
        cursor.execute(#Fetches drive records filtered by the specified status along with the associated company email and name, ordered by most recent drives first
            """
            SELECT drives.*, users.email, users.company_name
            FROM drives
            JOIN users ON drives.company_id = users.id
            WHERE drives.status = ?
            ORDER BY drives.id DESC
            """,
            (status,),
        )
    drives = cursor.fetchall()
    conn.close()
    return render_template("admin_drives.html", drives=drives, status=status)

# Admin route to approve drive
@app.route("/admin/drive/<int:drive_id>/approve", methods=["POST"])
@login_required
@role_required("admin")
def approve_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Updates the drive record to set status to 'Approved' for the specified drive ID
        """
        UPDATE drives
        SET status='Approved', updated_at=?
        WHERE id=?
        """,
        (datetime.datetime.now().isoformat(), drive_id),
    )
    conn.commit()
    conn.close()
    flash("Drive approved.", "success")
    return redirect(url_for("admin_drives"))

# Admin route to reject drive
@app.route("/admin/drive/<int:drive_id>/reject", methods=["POST"])
@login_required
@role_required("admin")
def reject_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Updates the drive record to set status to 'Rejected' for the specified drive ID
        """
        UPDATE drives
        SET status='Rejected', updated_at=?
        WHERE id=?
        """,
        (datetime.datetime.now().isoformat(), drive_id),
    )
    conn.commit()
    conn.close()
    flash("Drive rejected.", "warning")
    return redirect(url_for("admin_drives"))

# Admin route to view all applications with student and drive details
@app.route("/admin/applications")
@login_required
@role_required("admin")
def admin_applications():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches all application records along with the associated student, drive, and company details
        """
        SELECT a.*, s.email AS student_email, s.name AS student_name,
               d.job_title, c.company_name, c.email AS company_email
        FROM applications a
        JOIN users s ON a.student_id = s.id
        JOIN drives d ON a.drive_id = d.id
        JOIN users c ON d.company_id = c.id
        ORDER BY a.id DESC
        """
    )
    applications = cursor.fetchall()
    conn.close()
    return render_template("admin_applications.html", applications=applications)

# Company dashboard route to show company details, drive stats, and application stats
@app.route("/company/dashboard")
@login_required
@role_required("company")
def company_dashboard():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))#Fetches the company record for the logged-in company 
    company = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM drives WHERE company_id=?", (session["user_id"],))
    drives_count = cursor.fetchone()[0]#Fetches the total number of drives posted by the company
    cursor.execute(#Fetches the total number of applications submitted for drives posted by the company
        """
        SELECT COUNT(*)
        FROM applications a
        JOIN drives d ON a.drive_id=d.id
        WHERE d.company_id=?
        """,
        (session["user_id"],),
    )
    applications_count = cursor.fetchone()[0]#Fetches the total number of applications submitted for drives posted by the company
    conn.close()
    return render_template(
        "company_dashboard.html",
        company=company,
        drives_count=drives_count,
        applications_count=applications_count,
        approval_map=COMPANY_APPROVAL,
    )

# Company profile route to view and update company details
@app.route("/company/profile", methods=["GET", "POST"])
@login_required
@role_required("company")
def company_profile():
    conn = get_db()
    cursor = conn.cursor()
    if request.method == "POST":
        company_name = request.form["company_name"].strip()
        hr_contact = request.form["hr_contact"].strip()
        website = request.form.get("website", "").strip()
        cursor.execute(#Updates the company record with the new company name, HR contact, and website for the logged-in company
            """
            UPDATE users
            SET company_name=?, hr_contact=?, website=?, name=?
            WHERE id=? AND role='company'
            """,
            (company_name, hr_contact, website, company_name, session["user_id"]),
        )
        conn.commit()
        flash("Company profile updated.", "success")
    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))
    company = cursor.fetchone()
    conn.close()
    return render_template("company_profile.html", company=company)

# Company route to view and manage drives posted by the company, with applicant counts for each drive
@app.route("/company/drives")
@login_required
@role_required("company")
def company_drives():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches all drive records posted by the logged-in company along with the count of applicants for each drive, ordered by most recent drives first
        """
        SELECT d.*,
               (SELECT COUNT(*) FROM applications a WHERE a.drive_id = d.id) AS applicants_count
        FROM drives d
        WHERE d.company_id = ?
        ORDER BY d.id DESC
        """,
        (session["user_id"],),
    )
    drives = cursor.fetchall()
    conn.close()
    return render_template("company_drives.html", drives=drives)

# Company route to create a new drive, with validation for company approval status and drive details
@app.route("/company/drives/create", methods=["GET", "POST"])
@login_required
@role_required("company")
def create_drive():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT is_approved, is_active FROM users WHERE id=?", (session["user_id"],))#Fetches the approval and active status of the logged-in company to validate if they can create a drive
    company = cursor.fetchone()
    if not company or company["is_approved"] != 1 or company["is_active"] != 1:
        conn.close()
        flash("Only approved and active companies can create drives.", "danger")
        return redirect(url_for("company_dashboard"))

    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        eligibility = request.form["eligibility"].strip()
        deadline = request.form["deadline"].strip()
        location = request.form.get("location", "").strip()
        ctc = request.form.get("ctc", "").strip()

        parsed_deadline = parse_date(deadline)
        if not parsed_deadline:#Validates the deadline format and checks if it's a valid date
            conn.close()
            flash("Invalid deadline format.", "danger")
            return render_template("create_drive.html")
        if parsed_deadline < datetime.date.today():#Checks if the deadline is in the past, which is not allowed for creating a drive
            conn.close()
            flash("Deadline cannot be in the past.", "danger")
            return render_template("create_drive.html")

        now = datetime.datetime.now().isoformat()
        cursor.execute(#Inserts a new drive record into the database with the specified details and sets the status to 'Pending' for admin approval
            """
            INSERT INTO drives
            (company_id, job_title, job_description, eligibility, deadline, status, location, ctc, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?)
            """,
            (
                session["user_id"],
                title,
                description,
                eligibility,
                deadline,
                location,
                ctc,
                now,
                now,
            ),
        )
        conn.commit()
        conn.close()
        flash("Drive created and sent for admin approval.", "success")
        return redirect(url_for("company_drives"))
    conn.close()
    return render_template("create_drive.html")

# Company route to edit an existing drive, with validation for company ownership, drive details, and automatic status change to Pending for admin re-approval
@app.route("/company/drives/<int:drive_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("company")
def edit_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM drives WHERE id=? AND company_id=?", (drive_id, session["user_id"]))
    drive = cursor.fetchone()
    if not drive:
        conn.close()
        abort(404)

    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        eligibility = request.form["eligibility"].strip()
        deadline = request.form["deadline"].strip()
        location = request.form.get("location", "").strip()
        ctc = request.form.get("ctc", "").strip()
        parsed_deadline = parse_date(deadline)
        if not parsed_deadline:
            flash("Invalid deadline format.", "danger")
            conn.close()
            return render_template("edit_drive.html", drive=drive)

        cursor.execute(#Updates the drive record with the new details and sets the status to 'Pending' for admin re-approval
            """
            UPDATE drives
            SET job_title=?, job_description=?, eligibility=?, deadline=?, location=?, ctc=?, status='Pending', updated_at=?
            WHERE id=? AND company_id=?
            """,
            (
                title,
                description,
                eligibility,
                deadline,
                location,
                ctc,
                datetime.datetime.now().isoformat(),
                drive_id,
                session["user_id"],
            ),
        )
        conn.commit()
        conn.close()
        flash("Drive updated and moved to Pending for admin re-approval.", "success")
        return redirect(url_for("company_drives"))

    conn.close()
    return render_template("edit_drive.html", drive=drive)

# Company route to delete a drive, with validation for company ownership and cascading deletion of related applications
@app.route("/company/drives/<int:drive_id>/delete", methods=["POST"])
@login_required
@role_required("company")
def delete_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM drives WHERE id=? AND company_id=?", (drive_id, session["user_id"]))
    conn.commit()
    conn.close()
    flash("Drive removed.", "info")
    return redirect(url_for("company_drives"))

# Company route to close a drive, which changes its status to Closed and prevents new applications, with validation for company ownership
@app.route("/company/drives/close/<int:drive_id>", methods=["POST"])
@login_required
@role_required("company")
def close_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE drives
        SET status='Closed', updated_at=?
        WHERE id=? AND company_id=?
        """,
        (datetime.datetime.now().isoformat(), drive_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Drive closed.", "success")
    return redirect(url_for("company_drives"))

# Company route to view applicants for a specific drive, with validation for company ownership and display of applicant details and application status
@app.route("/company/applicants/<int:drive_id>")
@login_required
@role_required("company")
def company_applicants_active(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM drives WHERE id=? AND company_id=?", (drive_id, session["user_id"]))
    drive = cursor.fetchone()
    if not drive:
        conn.close()
        abort(404)
    cursor.execute(#Fetches all application records for the specified drive along with the associated student details, ordered by most recent applications first
        """
        SELECT a.*, u.email, u.name, u.contact, u.resume_path
        FROM applications a
        JOIN users u ON a.student_id = u.id
        WHERE a.drive_id = ?
        ORDER BY a.id DESC
        """,
        (drive_id,),
    )
    applicants = cursor.fetchall()
    conn.close()
    return render_template("company_applicants_active.html", applicants=applicants, drive=drive)

# Company route to update application status for an applicant, with validation for company ownership, valid status values, and redirection back to the applicants list
@app.route("/company/application/<int:app_id>/status", methods=["POST"])
@login_required
@role_required("company")
def company_application_update(app_id):
    new_status = request.form.get("status", "").strip()
    if new_status not in APPLICATION_STATUS:
        flash("Invalid application status.", "danger")
        return redirect(request.referrer or url_for("company_drives"))

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches the company ID associated with the application to validate ownership before allowing status update
        """
        SELECT a.id, d.company_id
        FROM applications a
        JOIN drives d ON a.drive_id = d.id
        WHERE a.id = ?
        """,
        (app_id,),
    )
    row = cursor.fetchone()
    if not row or row["company_id"] != session["user_id"]:
        conn.close()
        abort(403)
    cursor.execute("UPDATE applications SET status=? WHERE id=?", (new_status, app_id))
    conn.commit()
    conn.close()
    flash("Application status updated.", "success")
    return redirect(request.referrer or url_for("company_drives"))

# Student dashboard route to show student details, available drives count, applied drives count, and selected drives count
@app.route("/student/dashboard")
@login_required
@role_required("student")
def student_dashboard():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))
    student = cursor.fetchone()

    cursor.execute(#Fetches the count of available drives that are approved and associated with active and approved companies, which the student can apply for
        """
        SELECT COUNT(*)
        FROM drives d
        JOIN users c ON d.company_id = c.id
        WHERE d.status='Approved' AND c.is_active=1 AND c.is_approved=1
        """
    )
    available_drives = cursor.fetchone()[0]#Fetches the count of drives that the student has applied for, regardless of application status
    cursor.execute("SELECT COUNT(*) FROM applications WHERE student_id=?", (session["user_id"],))
    applied_count = cursor.fetchone()[0]#Fetches the count of drives for which the student has been selected
    cursor.execute(#Fetches the count of drives for which the student has been selected
        "SELECT COUNT(*) FROM applications WHERE student_id=? AND status='Selected'",
        (session["user_id"],),
    )
    selected_count = cursor.fetchone()[0]#Fetches the count of drives for which the student has been selected
    conn.close()
    return render_template(
        "student_dashboard.html",
        student=student,
        available_drives=available_drives,
        applied_count=applied_count,
        selected_count=selected_count,
    )

# Student profile route to view and update student details, with validation for student role and updating of name, contact, and resume path
@app.route("/student/profile", methods=["GET", "POST"])
@login_required
@role_required("student")
def student_profile():
    conn = get_db()
    cursor = conn.cursor()
    if request.method == "POST":
        name = request.form["name"].strip()
        contact = request.form["contact"].strip()
        resume_path = request.form.get("resume_path", "").strip()
        cursor.execute(#Updates the student record with the new name, contact, and resume path for the logged-in student
            """
            UPDATE users
            SET name=?, contact=?, resume_path=?
            WHERE id=? AND role='student'
            """,
            (name, contact, resume_path, session["user_id"]),
        )
        conn.commit()
        flash("Student profile updated.", "success")

    cursor.execute("SELECT * FROM users WHERE id=?", (session["user_id"],))#Fetches the student record for the logged-in student to display their profile details
    student = cursor.fetchone()
    conn.close()
    return render_template("student_profile.html", student=student)

# Student route to view available drives, with validation for student role and display of drive details, company details, application status, and expiration status
@app.route("/student/drives")
@login_required
@role_required("student")
def student_drives():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches all approved drive records along with the associated company email and name, and checks if the logged-in student has already applied for each drive, ordered by deadline ascending
        """
        SELECT d.*, c.email, c.company_name,
               EXISTS(
                   SELECT 1 FROM applications a
                   WHERE a.drive_id = d.id AND a.student_id = ?
               ) AS already_applied
        FROM drives d
        JOIN users c ON d.company_id = c.id
        WHERE d.status = 'Approved' AND c.is_active = 1 AND c.is_approved = 1
        ORDER BY d.deadline ASC
        """,
        (session["user_id"],),
    )
    rows = cursor.fetchall()
    now = datetime.date.today()
    drives = []
    for row in rows:
        deadline = parse_date(row["deadline"])
        drives.append(
            {#Processes each drive record to determine if the application deadline has passed and if the student has already applied, and prepares a list of drives with all necessary details for rendering in the template
                "id": row["id"],
                "job_title": row["job_title"],
                "job_description": row["job_description"],
                "eligibility": row["eligibility"],
                "deadline": row["deadline"],
                "location": row["location"],
                "ctc": row["ctc"],
                "company_email": row["email"],
                "company_name": row["company_name"] or row["email"],
                "is_expired": deadline is None or deadline < now,
                "already_applied": bool(row["already_applied"]),
            }
        )
    conn.close()
    return render_template("student_drives.html", drives=drives)

# Student route to apply for a drive, with validation for student role, drive existence, application deadline, drive status, company status, and prevention of duplicate applications
@app.route("/student/apply/<int:drive_id>", methods=["POST"])
@login_required
@role_required("student")
def apply_drive(drive_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches the drive details along with the company status to validate if the drive is open for applications and if the company is active and approved before allowing the student to apply
        """
        SELECT d.*, c.is_active AS company_active, c.is_approved AS company_approved
        FROM drives d
        JOIN users c ON d.company_id = c.id
        WHERE d.id = ?
        """,
        (drive_id,),
    )
    drive = cursor.fetchone()
    if not drive:
        conn.close()
        flash("Drive not found.", "danger")
        return redirect(url_for("student_drives"))

    deadline = parse_date(drive["deadline"])
    if deadline is None or deadline < datetime.date.today():
        conn.close()
        flash("Application deadline has passed.", "warning")
        return redirect(url_for("student_drives"))

    if drive["status"] != "Approved" or drive["company_active"] != 1 or drive["company_approved"] != 1:
        conn.close()
        flash("Drive is not open for applications.", "warning")
        return redirect(url_for("student_drives"))

    try:
        cursor.execute(#Inserts a new application record for the logged-in student and the specified drive, with the status set to 'Applied' and the current timestamp as the application time. If the student has already applied for this drive, an IntegrityError will be raised due to the UNIQUE constraint on (student_id, drive_id) in the applications table.
            """
            INSERT INTO applications (student_id, drive_id, applied_on, status)
            VALUES (?, ?, ?, 'Applied')
            """,
            (session["user_id"], drive_id, datetime.datetime.now().isoformat()),
        )
        conn.commit()
        flash("Application submitted successfully.", "success")
    except sqlite3.IntegrityError:
        flash("You have already applied for this drive.", "warning")
    finally:
        conn.close()
    return redirect(url_for("student_drives"))

# Student route to view applications made by the student, with validation for student role and display of application details, drive details, company details, application status, and sorting by most recent applications
@app.route("/student/applications")
@login_required
@role_required("student")
def student_applications():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(#Fetches all application records for the logged-in student along with the associated drive details and company details, ordered by most recent applications first
        """
        SELECT a.*, d.job_title, d.deadline, d.location, d.ctc,
               c.company_name, c.email AS company_email
        FROM applications a
        JOIN drives d ON a.drive_id = d.id
        JOIN users c ON d.company_id = c.id
        WHERE a.student_id = ?
        ORDER BY a.id DESC
        """,
        (session["user_id"],),
    )
    applications = cursor.fetchall()
    conn.close()
    return render_template("student_applications.html", applications=applications)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
