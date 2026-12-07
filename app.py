from re import search

from flask import session
from datetime import datetime
from werkzeug.security import check_password_hash
from functools import wraps
import sqlite3
from flask import (
    Flask, g, render_template, request,
    redirect, url_for, flash, abort
)
from config import Config
from werkzeug.security import generate_password_hash


# 1. Create Flask application
app = Flask(__name__)

# 2. Load configuration
app.config.from_object(Config)


# 3. Database connection
def get_db():

    if "db" not in g:

        g.db = sqlite3.connect(app.config["DATABASE"])

        g.db.row_factory = sqlite3.Row

        g.db.execute("PRAGMA foreign_keys = ON")

    return g.db


EXAMINATION_STATUSES = (
    "Draft", "Slot Creation", "Booking Open", "Closed", "Completed"
)


def _timeline_status(examination, now=None):
    now = now or datetime.now()
    timeline_fields = (
        "slot_creation_start",
        "slot_creation_end",
        "slot_booking_start",
        "slot_booking_end",
    )

    if not all(examination[field] for field in timeline_fields):
        return None

    creation_start, creation_end, booking_start, booking_end = (
        datetime.fromisoformat(examination[field])
        for field in timeline_fields
    )

    if now < creation_start:
        return None
    if now < creation_end:
        return "Slot Creation"
    if now < booking_start:
        return "Closed"
    if now < booking_end:
        return "Booking Open"
    return "Closed"


def _effective_examination_status(examination, now=None):
    status_field = (
        "examination_status"
        if "examination_status" in examination.keys()
        else "status"
    )
    return (
        _timeline_status(examination, now)
        or examination[status_field]
    )


def _manual_status_editable(examination, now=None):
    creation_start = examination["slot_creation_start"]
    return (
        not creation_start
        or (now or datetime.now()) < datetime.fromisoformat(creation_start)
    )


@app.before_request
def synchronize_examination_statuses():
    if request.endpoint in ("home", "login", "register", "logout", "static"):
        return

    db = get_db()
    now = datetime.now()
    examinations = db.execute("""
        SELECT id, status, slot_creation_start, slot_creation_end,
               slot_booking_start, slot_booking_end
        FROM examinations
    """).fetchall()
    changed = False

    for examination in examinations:
        status = _timeline_status(examination, now)
        if status is not None and status != examination["status"]:
            db.execute(
                "UPDATE examinations SET status = ? WHERE id = ?",
                (status, examination["id"])
            )
            changed = True

    if changed:
        db.commit()


# 4. Close database connection
@app.teardown_appcontext
def close_db(error=None):

    db = g.pop("db", None)

    if db is not None:
        db.close()


# 5. Home page
@app.route("/")
def home():
    
    return redirect(url_for("login"))


# 6. Student and Examiner Registration
@app.route("/register", defaults={"role": "student"}, methods=["GET", "POST"])
@app.route("/register/<role>", methods=["GET", "POST"])
def register(role):

    # Only Student and Examiner registration is allowed
    if role not in ("student", "examiner"):
        abort(404)

    display_role = role.capitalize()

    if request.method == "POST":

        # Read submitted form data
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        contact = request.form.get("contact_details", "").strip()
        department = request.form.get("department", "").strip()

        db = get_db()

        # Check required fields
        if not name or not email or not password:
            flash("Please fill in all required fields.")

        elif password != confirm_password:
            flash("Passwords do not match.")

        else:
            
            # Check whether email already exists
            existing_user = db.execute(
                "SELECT id FROM users WHERE email = ?",
                (email,)
            ).fetchone()

            if existing_user:

                flash("This email is already registered.", "danger")

            else:

                # Hash the password
                password_hash = generate_password_hash(password)
                # Student accounts are Active.
                # Examiner accounts require Admin approval.
                status = "Pending" if role == "examiner" else "Active"

                try:

                    # Insert user into database
                    cursor = db.execute(
                        """
                        INSERT INTO users
                        (full_name, email, password_hash, role, status)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            name,
                            email,
                            password_hash,
                            display_role,
                            status
                        )
                    )

                    # Get the newly created user's ID
                    user_id = cursor.lastrowid

                    # Create examiner profile
                    if role == "examiner":

                        db.execute(
                            """
                            INSERT INTO examiner_profiles
                            (user_id, contact_details, department)
                            VALUES (?, ?, ?)
                            """,
                            (user_id, contact, department)
                        )

                    # Save database changes
                    db.commit()

                    if role == "examiner":
                        flash(
                            "Registration successful. "
                            "Wait for Admin approval.",
                            "success"
                        )
                    else:
                        flash(
                            "Student registration successful.",
                            "success"
                        )

                    return redirect(
                        url_for("register", role=role)
                    )

                except sqlite3.IntegrityError:

                    db.rollback()

                    flash(
                        "Registration failed. Please check your details.",
                        "danger"
                    )

    return render_template(
        "register.html",
        role=role,
        display_role=display_role
    )


# Role-based access decorator
def role_required(required_role):

    def decorator(view_function):

        @wraps(view_function)
        def wrapped_view(*args, **kwargs):

            if "user_id" not in session:
                flash("Please log in first.", "warning")
                return redirect(url_for("login"))

            if session.get("role") != required_role:
                abort(403)

            return view_function(*args, **kwargs)

        return wrapped_view

    return decorator


# Login route
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()

        user = db.execute(
            """
            SELECT id, full_name, email, password_hash, role, status
            FROM users
            WHERE email = ?
            """,
            (email,)
        ).fetchone()

        if user is None or not check_password_hash(
            user["password_hash"], password
        ):
            flash("Invalid email or password.", "danger")

        elif user["status"] != "Active":
            flash("Your account is not approved or is inactive.", "danger")

        else:

            session.clear()

            session["user_id"] = user["id"]
            session["name"] = user["full_name"]
            session["role"] = user["role"]

            if user["role"] == "Admin":
                return redirect(url_for("admin_dashboard"))

            elif user["role"] == "Examiner":
                return redirect(url_for("examiner_dashboard"))

            elif user["role"] == "Student":
                return redirect(url_for("student_dashboard"))

    return render_template("login.html")


# Admin dashboard

@app.route("/admin/dashboard")
@role_required("Admin")
def admin_dashboard():
    db = get_db()

    statistics = {
        "students": db.execute("""
            SELECT COUNT(*) FROM users
            WHERE role = 'Student'
        """).fetchone()[0],

        "examiners": db.execute("""
            SELECT COUNT(*) FROM users
            WHERE role = 'Examiner'
        """).fetchone()[0],

        "pending_examiners": db.execute("""
            SELECT COUNT(*) FROM users
            WHERE role = 'Examiner'
              AND status = 'Pending'
        """).fetchone()[0],

        "courses": db.execute("""
            SELECT COUNT(*) FROM courses
        """).fetchone()[0],

        "examinations": db.execute("""
            SELECT COUNT(*) FROM examinations
        """).fetchone()[0],

        "slots": db.execute("""
            SELECT COUNT(*) FROM slots
        """).fetchone()[0],

        "bookings": db.execute("""
            SELECT COUNT(*) FROM bookings
        """).fetchone()[0],

        "evaluations": db.execute("""
            SELECT COUNT(*) FROM evaluations
            WHERE status = 'Published'
        """).fetchone()[0]
    }

    return render_template(
        "/admin/admin_dashboard.html",
        statistics=statistics
    )


# Examiner dashboard
@app.route("/examiner/dashboard")
@role_required("Examiner")
def examiner_dashboard():
    db = get_db()
    examiner_id = session["user_id"]

    statistics = {
        "examinations": db.execute("""
            SELECT COUNT(*)
            FROM examiner_assignments
            WHERE examiner_id = ?
        """, (examiner_id,)).fetchone()[0],
        "slots": db.execute("""
            SELECT COUNT(*)
            FROM slots
            WHERE examiner_id = ?
        """, (examiner_id,)).fetchone()[0],
        "bookings": db.execute("""
            SELECT COUNT(*)
            FROM bookings
            JOIN slots ON bookings.slot_id = slots.id
            WHERE slots.examiner_id = ?
              AND bookings.status = 'Booked'
        """, (examiner_id,)).fetchone()[0],
        "evaluations": db.execute("""
            SELECT COUNT(*)
            FROM evaluations
            JOIN bookings ON evaluations.booking_id = bookings.id
            JOIN slots ON bookings.slot_id = slots.id
            WHERE slots.examiner_id = ?
              AND evaluations.status = 'Published'
        """, (examiner_id,)).fetchone()[0]
    }

    return render_template(
        "examiner/examiner_dashboard.html",
        statistics=statistics
    )


# Student dashboard
@app.route("/student/dashboard")
@role_required("Student")
def student_dashboard():
    db = get_db()
    student_id = session["user_id"]

    statistics = {
        "examinations": db.execute("""
            SELECT COUNT(*)
            FROM examinations
            JOIN courses ON examinations.course_id = courses.id
            WHERE examinations.status != 'Draft'
              AND courses.status = 'Active'
        """).fetchone()[0],
        "bookings": db.execute("""
            SELECT COUNT(*)
            FROM bookings
            WHERE student_id = ?
              AND status = 'Booked'
        """, (student_id,)).fetchone()[0],
        "results": db.execute("""
            SELECT COUNT(*)
            FROM evaluations
            JOIN bookings ON evaluations.booking_id = bookings.id
            WHERE bookings.student_id = ?
              AND evaluations.status = 'Published'
        """, (student_id,)).fetchone()[0]
    }

    return render_template(
        "student/student_dashboard.html",
        statistics=statistics
    )


# Logout
@app.route("/logout")
def logout():

    session.clear()

    flash("You have been logged out.", "success")

    return redirect(url_for("login"))

@app.route("/admin/courses")
@role_required("Admin")
def manage_courses():
    db = get_db()

    courses = db.execute(
        "SELECT * FROM courses ORDER BY id DESC"
    ).fetchall()

    return render_template("admin/courses.html", courses=courses)


@app.route("/admin/courses/add", methods=["POST"])
@role_required("Admin")
def add_course():
    course_code = request.form.get("course_code", "").strip().upper()
    course_name = request.form.get("course_name", "").strip()
    description = request.form.get("description", "").strip()

    if not course_code or not course_name:
        flash("Course code and course name are required.", "danger")
        return redirect(url_for("manage_courses"))

    db = get_db()

    try:
        db.execute(
            """
            INSERT INTO courses (course_code, course_name, description)
            VALUES (?, ?, ?)
            """,
            (course_code, course_name, description)
        )

        db.commit()
        flash("Course added successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash("This course code already exists.", "danger")

    return redirect(url_for("manage_courses"))


@app.route("/admin/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("Admin")
def edit_course(course_id):
    db = get_db()

    course = db.execute(
        "SELECT * FROM courses WHERE id = ?",
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    if request.method == "POST":
        course_code = request.form.get("course_code", "").strip().upper()
        course_name = request.form.get("course_name", "").strip()
        description = request.form.get("description", "").strip()

        if not course_code or not course_name:
            flash("Course code and name are required.", "danger")
            return redirect(url_for("edit_course", course_id=course_id))

        try:
            db.execute(
                """
                UPDATE courses
                SET course_code = ?, course_name = ?, description = ?
                WHERE id = ?
                """,
                (course_code, course_name, description, course_id)
            )
            db.commit()
            flash("Course updated successfully.", "success")
            return redirect(url_for("manage_courses"))

        except sqlite3.IntegrityError:
            db.rollback()
            flash("That course code is already in use.", "danger")

    return render_template("admin/edit_course.html", course=course)


@app.route("/admin/courses/<int:course_id>/toggle-status", methods=["POST"])
@role_required("Admin")
def toggle_course_status(course_id):
    db = get_db()

    course = db.execute(
        "SELECT status FROM courses WHERE id = ?",
        (course_id,)
    ).fetchone()

    if course is None:
        abort(404)

    new_status = "Inactive" if course["status"] == "Active" else "Active"

    db.execute(
        "UPDATE courses SET status = ? WHERE id = ?",
        (new_status, course_id)
    )
    db.commit()

    flash("Course status updated successfully.", "success")
    return redirect(url_for("manage_courses"))



@app.route("/admin/examinations")
@role_required("Admin")
def manage_examinations():
    db = get_db()

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    courses = db.execute("SELECT id, course_code, course_name, status FROM courses ORDER BY course_code").fetchall()
    query = """
        SELECT
            examinations.id,
            examinations.examination_name,
            examinations.examination_type,
            examinations.duration,
            examinations.maximum_marks,
            examinations.status,
            courses.course_code,
            courses.course_name
        FROM examinations
        JOIN courses
            ON examinations.course_id = courses.id
        WHERE 1 = 1
    """

    params = []

    if search:
        query += """
            AND (
                examinations.examination_name LIKE ?
                OR courses.course_code LIKE ?
                OR courses.course_name LIKE ?
            )
        """
        value = f"%{search}%"
        params.extend([value, value, value])

    if status:
        query += " AND examinations.status = ?"
        params.append(status)

    query += " ORDER BY examinations.id DESC"

    examinations = db.execute(query, params).fetchall()

    return render_template(
        "/admin/examinations.html",
        examinations=examinations,
        search=search,
        selected_status=status,
        courses=courses
    )



@app.route("/admin/examinations/add", methods=["POST"])
@role_required("Admin")
def add_examination():
    db = get_db()

    examination_name = request.form.get(
        "examination_name", ""
    ).strip()

    course_id = request.form.get("course_id", "")
    examination_type = request.form.get("examination_type", "")
    duration = request.form.get("duration", "")
    maximum_marks = request.form.get("maximum_marks", "")

    if not all([
        examination_name, course_id, examination_type,
        duration, maximum_marks
    ]):
        flash("Please fill in all required fields.", "danger")
        return redirect(url_for("manage_examinations"))

    try:
        course_id = int(course_id)
        duration = int(duration)
        maximum_marks = int(maximum_marks)

        if duration <= 0 or maximum_marks <= 0:
            raise ValueError

    except ValueError:
        flash("Please enter valid positive numeric values.", "danger")
        return redirect(url_for("manage_examinations"))

    course = db.execute(
        "SELECT id FROM courses WHERE id = ? AND status = 'Active'",
        (course_id,)
    ).fetchone()

    if course is None:
        flash("Please select an active course.", "danger")
        return redirect(url_for("manage_examinations"))

    try:
        db.execute(
            """
            INSERT INTO examinations
            (course_id, examination_name, examination_type, duration,
             maximum_marks, status)
            VALUES (?, ?, ?, ?, ?, 'Draft')
            """,
            (
                course_id,
                examination_name,
                examination_type,
                duration,
                maximum_marks
            )
        )

        db.commit()
        flash("Examination created successfully.", "success")

    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not create the examination.", "danger")

    return redirect(url_for("manage_examinations"))


@app.route("/admin/examinations/<int:exam_id>/edit", methods=["GET", "POST"])
@role_required("Admin")
def edit_examination(exam_id):
    db = get_db()

    examination = db.execute(
        "SELECT * FROM examinations WHERE id = ?",
        (exam_id,)
    ).fetchone()

    if examination is None:
        abort(404)

    courses = db.execute(
        "SELECT * FROM courses ORDER BY course_code"
    ).fetchall()

    if request.method == "POST":
        examination_name = request.form.get("examination_name", "").strip()
        course_id = request.form.get("course_id", "")
        examination_type = request.form.get("examination_type", "").strip()
        duration = request.form.get("duration", "")
        maximum_marks = request.form.get("maximum_marks", "")
        status = request.form.get("status", examination["status"])
        allowed_types = ["Viva", "Practical", "Project Demo", "Assessment"]

        try:
            course_id = int(course_id)
            duration = int(duration)
            maximum_marks = float(maximum_marks)  

            if (
                not examination_name
                or examination_type not in allowed_types
                or duration <= 0
                or maximum_marks <= 0
                or status not in EXAMINATION_STATUSES
            ):
                raise ValueError

        except ValueError:
            flash("Please enter valid examination details.", "danger")
            return redirect(url_for("edit_examination", exam_id=exam_id))

        course = db.execute(
            "SELECT id FROM courses WHERE id = ? AND status = 'Active'",
            (course_id,)
        ).fetchone()

        if course is None:
            flash("Please select an active course.", "danger")
            return redirect(url_for("edit_examination", exam_id=exam_id))

        status_editable = _manual_status_editable(examination)
        if not status_editable:
            timeline_status = _timeline_status(examination)
            status = timeline_status or examination["status"]

        try:
            db.execute(
                """
                UPDATE examinations
                SET course_id = ?, examination_name = ?, examination_type = ?,
                    duration = ?, maximum_marks = ?, status = ?
                WHERE id = ?
                """,
                (
                    course_id,
                    examination_name,
                    examination_type,
                    duration,
                    maximum_marks,
                    status,
                    exam_id
                )
            )

            db.commit()
            flash("Examination updated successfully.", "success")
            if not status_editable:
                flash(
                    "Examination status is controlled by its timeline.",
                    "info"
                )
            return redirect(url_for("manage_examinations"))

        except sqlite3.IntegrityError:
            db.rollback()
            flash("Could not update the examination.", "danger")

    return render_template(
        "admin/edit_examinations.html",
        examination=examination,
        courses=courses,
        status_editable=_manual_status_editable(examination)
    )



@app.route("/admin/examinations/<int:exam_id>/timeline",methods=["GET", "POST"])
@role_required("Admin")
def manage_examination_timeline(exam_id):

    db = get_db()

    examination = db.execute(
        "SELECT * FROM examinations WHERE id = ?",
        (exam_id,)
    ).fetchone()

    if examination is None:
        abort(404)

    if request.method == "POST":

        slot_creation_start = request.form.get(
            "slot_creation_start", ""
        ).strip()

        slot_creation_end = request.form.get(
            "slot_creation_end", ""
        ).strip()

        slot_booking_start = request.form.get(
            "slot_booking_start", ""
        ).strip()

        slot_booking_end = request.form.get(
            "slot_booking_end", ""
        ).strip()

        try:
            if not all([
                slot_creation_start,
                slot_creation_end,
                slot_booking_start,
                slot_booking_end
            ]):
                raise ValueError

            creation_start = datetime.fromisoformat(
                slot_creation_start
            )

            creation_end = datetime.fromisoformat(
                slot_creation_end
            )

            booking_start = datetime.fromisoformat(
                slot_booking_start
            )

            booking_end = datetime.fromisoformat(
                slot_booking_end
            )

            if any(value.tzinfo is not None for value in (
                creation_start, creation_end, booking_start, booking_end
            )):
                raise ValueError

            if not (
                creation_start < creation_end
                <= booking_start < booking_end
            ):
                flash(
                    "Invalid timeline. Slot creation must finish "
                    "before student booking begins, and both periods "
                    "must have a positive duration.",
                    "danger"
                )
                return redirect(
                    url_for(
                        "manage_examination_timeline",
                        exam_id=exam_id
                    )
                )

        except ValueError:
            flash(
                "Please enter valid dates and times.",
                "danger"
            )
            return redirect(
                url_for(
                    "manage_examination_timeline",
                    exam_id=exam_id
                )
            )

        db.execute(
            """
            UPDATE examinations
            SET slot_creation_start = ?,
                slot_creation_end = ?,
                slot_booking_start = ?,
                slot_booking_end = ?
            WHERE id = ?
            """,
            (
                slot_creation_start,
                slot_creation_end,
                slot_booking_start,
                slot_booking_end,
                exam_id
            )
        )

        db.commit()

        flash(
            "Examination timeline saved successfully.",
            "success"
        )

        return redirect(url_for("manage_examinations"))

    return render_template(
        "admin/examination_timeline.html",
        examination=examination
    )


@app.route("/admin/examinations/<int:exam_id>/rubrics")
@role_required("Admin")
def manage_rubrics(exam_id):

    db = get_db()

    examination = db.execute(
        "SELECT * FROM examinations WHERE id = ?",
        (exam_id,)
    ).fetchone()

    if examination is None:
        abort(404)

    rubrics = db.execute(
        "SELECT * FROM rubrics WHERE examination_id = ? ORDER BY id",
        (exam_id,)
    ).fetchall()

    return render_template(
        "admin/rubrics.html",
        examination=examination,
        rubrics=rubrics
    )


@app.route("/admin/rubrics")
@role_required("Admin")
def admin_manage_all_rubrics():
    db = get_db()

    rubrics = db.execute("""
        SELECT
            rubrics.id,
            rubrics.criterion_name,
            rubrics.maximum_marks,
            rubrics.weightage,
            rubrics.description,
            examinations.id AS examination_id,
            examinations.examination_name,
            courses.course_code,
            courses.course_name
        FROM rubrics
        JOIN examinations
            ON rubrics.examination_id = examinations.id
        JOIN courses
            ON examinations.course_id = courses.id
        ORDER BY examinations.examination_name, rubrics.id
    """).fetchall()

    return render_template(
        "/admin/admin_manage_rubrics.html",
        rubrics=rubrics
    )


@app.route("/admin/examinations/<int:exam_id>/rubrics/add",methods=["POST"])
@role_required("Admin")
def add_rubric(exam_id):

    db = get_db()

    examination = db.execute(
        "SELECT id, maximum_marks FROM examinations WHERE id = ?",
        (exam_id,)
    ).fetchone()

    if examination is None:
        abort(404)

    criterion_name = request.form.get(
        "criterion_name", ""
    ).strip()

    description = request.form.get(
        "description", ""
    ).strip()

    maximum_marks = request.form.get("maximum_marks", "")
    weightage = request.form.get("weightage", "").strip()

    try:
        maximum_marks = float(maximum_marks)

        if maximum_marks <= 0 or not criterion_name:
            raise ValueError

        if weightage:
            weightage = float(weightage)

            if weightage < 0 or weightage > 100:
                raise ValueError
        else:
            weightage = None

    except ValueError:
        flash("Please enter valid rubric details.", "danger")
        return redirect(url_for("manage_rubrics", exam_id=exam_id))

    existing_total = db.execute(
        """
        SELECT COALESCE(SUM(maximum_marks), 0) AS total
        FROM rubrics
        WHERE examination_id = ?
        """,
        (exam_id,)
    ).fetchone()["total"]

    if existing_total + maximum_marks > examination["maximum_marks"]:
        flash(
            "Total rubric marks cannot exceed the examination maximum marks.",
            "danger"
        )
        return redirect(url_for("manage_rubrics", exam_id=exam_id))

    db.execute(
        """
        INSERT INTO rubrics
        (examination_id, criterion_name, maximum_marks, weightage, description)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            exam_id,
            criterion_name,
            maximum_marks,
            weightage,
            description
        )
    )

    db.commit()

    flash("Evaluation criterion added successfully.", "success")

    return redirect(url_for("manage_rubrics", exam_id=exam_id))



@app.route("/admin/examiners")
@role_required("Admin")
def manage_examiners():
    db = get_db()

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT
            users.id,
            users.full_name,
            users.email,
            users.status,
            examiner_profiles.department,
            examiner_profiles.contact_details
        FROM users
        LEFT JOIN examiner_profiles
            ON users.id = examiner_profiles.user_id
        WHERE users.role = 'Examiner'
    """

    params = []

    if search:
        query += """
            AND (
                users.full_name LIKE ?
                OR users.email LIKE ?
                OR examiner_profiles.department LIKE ?
            )
        """
        value = f"%{search}%"
        params.extend([value, value, value])

    if status:
        query += " AND users.status = ?"
        params.append(status)

    query += " ORDER BY users.created_at DESC"

    examiners = db.execute(query, params).fetchall()

    return render_template(
        "/admin/examiners.html",
        examiners=examiners,
        search=search,
        selected_status=status
    )


@app.route("/admin/examiners/<int:examiner_id>/approve", methods=["POST"])
@role_required("Admin")
def approve_examiner(examiner_id):
    db = get_db()

    examiner = db.execute("""
        SELECT id, status
        FROM users
        WHERE id = ? AND role = 'Examiner'
    """, (examiner_id,)).fetchone()

    if examiner is None:
        abort(404)

    if examiner["status"] != "Pending":
        flash("Only pending examiners can be approved.", "warning")
        return redirect(url_for("manage_examiners"))

    db.execute("""
        UPDATE users
        SET status = 'Active'
        WHERE id = ? AND role = 'Examiner'
    """, (examiner_id,))

    db.commit()

    flash("Examiner approved successfully.", "success")
    return redirect(url_for("manage_examiners"))


@app.route("/admin/examiners/<int:examiner_id>/toggle-status", methods=["POST"])
@role_required("Admin")
def toggle_examiner_status(examiner_id):
    db = get_db()

    examiner = db.execute("""
        SELECT id, status
        FROM users
        WHERE id = ? AND role = 'Examiner'
    """, (examiner_id,)).fetchone()

    if examiner is None:
        abort(404)

    if examiner["status"] == "Pending":
        flash("Approve the examiner before changing their status.", "warning")
        return redirect(url_for("manage_examiners"))

    new_status = (
        "Inactive"
        if examiner["status"] == "Active"
        else "Active"
    )

    db.execute("""
        UPDATE users
        SET status = ?
        WHERE id = ? AND role = 'Examiner'
    """, (new_status, examiner_id))

    db.commit()

    flash(f"Examiner status changed to {new_status}.", "success")
    return redirect(url_for("manage_examiners"))


@app.route("/admin/examiner-assignments", methods=["GET", "POST"])
@role_required("Admin")
def manage_examiner_assignments():
    db = get_db()

    if request.method == "POST":
        examination_id = request.form.get("examination_id")
        examiner_id = request.form.get("examiner_id")

        examination = db.execute("""
            SELECT id
            FROM examinations
            WHERE id = ?
        """, (examination_id,)).fetchone()

        examiner = db.execute("""
            SELECT id
            FROM users
            WHERE id = ?
              AND role = 'Examiner'
              AND status = 'Active'
        """, (examiner_id,)).fetchone()

        if examination is None or examiner is None:
            flash("Invalid examination or examiner.", "danger")
            return redirect(url_for("manage_examiner_assignments"))

        existing = db.execute("""
            SELECT id
            FROM examiner_assignments
            WHERE examination_id = ?
              AND examiner_id = ?
        """, (examination_id, examiner_id)).fetchone()

        if existing:
            flash("This examiner is already assigned to this examination.", "warning")
        else:
            db.execute("""
                INSERT INTO examiner_assignments (
                    examination_id,
                    examiner_id
                )
                VALUES (?, ?)
            """, (examination_id, examiner_id))

            db.commit()
            flash("Examiner assigned successfully.", "success")

        return redirect(url_for("manage_examiner_assignments"))

    examinations = db.execute("""
        SELECT id, examination_name
        FROM examinations
        ORDER BY examination_name
    """).fetchall()

    examiners = db.execute("""
        SELECT id, full_name, email
        FROM users
        WHERE role = 'Examiner'
          AND status = 'Active'
        ORDER BY full_name
    """).fetchall()

    assignments = db.execute("""
        SELECT
            examiner_assignments.id,
            examinations.examination_name,
            users.full_name AS examiner_name,
            users.email
        FROM examiner_assignments
        JOIN examinations
            ON examiner_assignments.examination_id = examinations.id
        JOIN users
            ON examiner_assignments.examiner_id = users.id
        ORDER BY examiner_assignments.id DESC
    """).fetchall()

    return render_template(
        "admin/examiner_assignments.html",
        examinations=examinations,
        examiners=examiners,
        assignments=assignments
    )


@app.route("/admin/slots")
@role_required("Admin")
def manage_slots():
    db = get_db()

    slots = db.execute("""
        SELECT
            slots.id,
            examinations.examination_name,
            users.full_name AS examiner_name,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            slots.maximum_capacity,
            slots.available_seats,
            slots.status
        FROM slots
        JOIN examinations
            ON slots.examination_id = examinations.id
        JOIN users
            ON slots.examiner_id = users.id
        ORDER BY
            slots.examination_date DESC,
            slots.start_time ASC
    """).fetchall()

    return render_template(
        "admin/admin_slots.html",
        slots=slots
    )

@app.route("/admin/bookings")
@role_required("Admin")
def manage_bookings():
    db = get_db()

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT
            bookings.id,
            students.full_name AS student_name,
            students.email AS student_email,
            examinations.examination_name,
            examiners.full_name AS examiner_name,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            bookings.booking_date,
            bookings.status
        FROM bookings
        JOIN users AS students
            ON bookings.student_id = students.id
        JOIN slots
            ON bookings.slot_id = slots.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        JOIN users AS examiners
            ON slots.examiner_id = examiners.id
        WHERE 1 = 1
    """

    params = []

    if search:
        query += """
            AND (
                students.full_name LIKE ?
                OR students.email LIKE ?
                OR examinations.examination_name LIKE ?
            )
        """
        search_value = f"%{search}%"
        params.extend([search_value, search_value, search_value])

    if status:
        query += " AND bookings.status = ?"
        params.append(status)

    query += " ORDER BY bookings.booking_date DESC"

    bookings = db.execute(query, params).fetchall()

    return render_template(
        "/admin/admin_bookings.html",
        bookings=bookings,
        search=search,
        selected_status=status
    )

@app.route("/examiner/assigned-examinations")
@role_required("Examiner")
def examiner_assigned_examinations():
    db = get_db()

    examiner_id = session["user_id"]

    examinations = db.execute("""
        SELECT
            examinations.id,
            examinations.examination_name,
            examinations.examination_type,
            examinations.duration,
            examinations.maximum_marks,
            examinations.status,
            courses.course_code,
            courses.course_name
        FROM examiner_assignments
        JOIN examinations
            ON examiner_assignments.examination_id = examinations.id
        JOIN courses
            ON examinations.course_id = courses.id
        WHERE examiner_assignments.examiner_id = ?
        ORDER BY examinations.id DESC
    """, (examiner_id,)).fetchall()

    return render_template(
        "examiner/examiner_examinations.html",
        examinations=examinations
    )


@app.route("/examiner/slots/add", methods=["GET", "POST"])
@role_required("Examiner")
def add_examiner_slot():
    db = get_db()
    examiner_id = session["user_id"]

    examinations = db.execute("""
        SELECT
            examinations.id,
            examinations.examination_name,
            examinations.duration,
            examinations.slot_creation_start,
            examinations.slot_creation_end,
            examinations.slot_booking_start,
            examinations.slot_booking_end,
            examinations.status
        FROM examiner_assignments
        JOIN examinations
            ON examiner_assignments.examination_id = examinations.id
        WHERE examiner_assignments.examiner_id = ?
          AND examinations.status = 'Slot Creation'
    """, (examiner_id,)).fetchall()
    now = datetime.now()
    examinations = [
        examination for examination in examinations
        if _effective_examination_status(examination, now) == "Slot Creation"
    ]

    if request.method == "POST":
        examination_id = request.form.get("examination_id")
        examination_date = request.form.get("examination_date")
        start_time = request.form.get("start_time")
        end_time = request.form.get("end_time")
        capacity = request.form.get("maximum_capacity")

        exam = db.execute("""
            SELECT
                id,
                duration,
                slot_creation_start,
                slot_creation_end,
                status,
                slot_booking_start,
                slot_booking_end
            FROM examinations
            WHERE id = ?
        """, (examination_id,)).fetchone()

        assignment = db.execute("""
            SELECT id
            FROM examiner_assignments
            WHERE examination_id = ?
              AND examiner_id = ?
        """, (examination_id, examiner_id)).fetchone()

        if exam is None or assignment is None:
            flash("You are not assigned to this examination.", "danger")
            return redirect(url_for("add_examiner_slot"))

        if _effective_examination_status(exam) != "Slot Creation":
            flash("Slot creation is currently closed for this examination.", "danger")
            return redirect(url_for("add_examiner_slot"))

        try:
            start = datetime.strptime(start_time, "%H:%M")
            end = datetime.strptime(end_time, "%H:%M")
            capacity = int(capacity)

            if end <= start or capacity <= 0:
                raise ValueError

            duration_minutes = int((end - start).total_seconds() / 60)

            if duration_minutes != exam["duration"]:
                flash(
                    f"Slot duration must be exactly {exam['duration']} minutes.",
                    "danger"
                )
                return redirect(url_for("add_examiner_slot"))

            datetime.strptime(examination_date, "%Y-%m-%d")

        except (ValueError, TypeError):
            flash("Please enter valid date, time and capacity values.", "danger")
            return redirect(url_for("add_examiner_slot"))

        db.execute("BEGIN IMMEDIATE")
        current_exam = db.execute("""
            SELECT id, status, slot_creation_start, slot_creation_end,
                   slot_booking_start, slot_booking_end
            FROM examinations
            WHERE id = ?
        """, (examination_id,)).fetchone()
        current_assignment = db.execute("""
            SELECT id
            FROM examiner_assignments
            WHERE examination_id = ?
              AND examiner_id = ?
        """, (examination_id, examiner_id)).fetchone()
        if (
            current_exam is None
            or current_assignment is None
            or _effective_examination_status(current_exam) != "Slot Creation"
        ):
            db.rollback()
            flash("Slot creation is currently closed for this examination.", "danger")
            return redirect(url_for("add_examiner_slot"))

        db.execute("""
            INSERT INTO slots (
                examination_id,
                examiner_id,
                examination_date,
                start_time,
                end_time,
                maximum_capacity,
                available_seats,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Available')
        """, (
            examination_id,
            examiner_id,
            examination_date,
            start_time,
            end_time,
            capacity,
            capacity
        ))

        db.commit()

        flash("Examination slot created successfully.", "success")
        return redirect(url_for("add_examiner_slot"))

    return render_template(
        "examiner/examiner_add_slot.html",
        examinations=examinations
    )


@app.route("/examiner/my-slots")
@role_required("Examiner")
def examiner_my_slots():
    db = get_db()
    examiner_id = session["user_id"]

    slots = db.execute("""
        SELECT
            slots.id,
            examinations.examination_name,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            slots.maximum_capacity,
            slots.available_seats,
            slots.status,
            examinations.status AS examination_status,
            examinations.slot_creation_start,
            examinations.slot_creation_end,
            examinations.slot_booking_start,
            examinations.slot_booking_end
        FROM slots
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE slots.examiner_id = ?
        ORDER BY
            slots.examination_date DESC,
            slots.start_time ASC
    """, (examiner_id,)).fetchall()

    return render_template(
        "examiner/examiner_my_slots.html",
        slots=slots
    )


@app.route("/examiner/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@role_required("Examiner")
def edit_examiner_slot(slot_id):
    db = get_db()
    examiner_id = session["user_id"]

    slot = db.execute("""
        SELECT
            slots.*,
            examinations.examination_name,
            examinations.duration,
            examinations.status AS examination_status,
            examinations.slot_creation_start,
            examinations.slot_creation_end,
            examinations.slot_booking_start,
            examinations.slot_booking_end
        FROM slots
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE slots.id = ?
          AND slots.examiner_id = ?
    """, (slot_id, examiner_id)).fetchone()

    if slot is None:
        abort(404)

    if slot["status"] in ("Cancelled", "Completed"):
        flash("This slot cannot be edited.", "danger")
        return redirect(url_for("examiner_my_slots"))

    if _effective_examination_status(slot) != "Slot Creation":
        flash("Slots can only be edited during the slot creation timeline.", "danger")
        return redirect(url_for("examiner_my_slots"))

    if request.method == "POST":
        examination_date = request.form.get("examination_date")
        start_time = request.form.get("start_time")
        end_time = request.form.get("end_time")
        capacity = request.form.get("maximum_capacity")

        try:
            start = datetime.strptime(start_time, "%H:%M")
            end = datetime.strptime(end_time, "%H:%M")
            capacity = int(capacity)
            datetime.strptime(examination_date, "%Y-%m-%d")

            if end <= start or capacity <= 0:
                raise ValueError

            duration_minutes = int(
                (end - start).total_seconds() / 60
            )

            if duration_minutes != slot["duration"]:
                flash(
                    f"Slot duration must be exactly {slot['duration']} minutes.",
                    "danger"
                )
                return redirect(
                    url_for("edit_examiner_slot", slot_id=slot_id)
                )

        except (ValueError, TypeError):
            flash("Please enter valid date, time and capacity values.", "danger")
            return redirect(
                url_for("edit_examiner_slot", slot_id=slot_id)
            )

        booked_count = db.execute("""
            SELECT COUNT(*) AS total
            FROM bookings
            WHERE slot_id = ?
              AND status = 'Booked'
        """, (slot_id,)).fetchone()["total"]

        if capacity < booked_count:
            flash(
                "Capacity cannot be less than the number of existing bookings.",
                "danger"
            )
            return redirect(
                url_for("edit_examiner_slot", slot_id=slot_id)
            )

        available_seats = capacity - booked_count

        new_status = "Full" if available_seats == 0 else "Available"

        db.execute("""
            UPDATE slots
            SET examination_date = ?,
                start_time = ?,
                end_time = ?,
                maximum_capacity = ?,
                available_seats = ?,
                status = ?
            WHERE id = ?
              AND examiner_id = ?
        """, (
            examination_date,
            start_time,
            end_time,
            capacity,
            available_seats,
            new_status,
            slot_id,
            examiner_id
        ))

        db.commit()

        flash("Examination slot updated successfully.", "success")
        return redirect(url_for("examiner_my_slots"))

    return render_template("examiner/edit_examiner_slot.html", slot=slot)


@app.route("/examiner/slots/<int:slot_id>/delete", methods=["POST"])
@role_required("Examiner")
def delete_examiner_slot(slot_id):
    db = get_db()
    examiner_id = session["user_id"]

    slot = db.execute("""
        SELECT
            slots.id,
            slots.status,
            examinations.status AS examination_status,
            examinations.slot_creation_start,
            examinations.slot_creation_end,
            examinations.slot_booking_start,
            examinations.slot_booking_end
        FROM slots
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE slots.id = ?
          AND slots.examiner_id = ?
    """, (slot_id, examiner_id)).fetchone()

    if slot is None:
        abort(404)

    if slot["status"] in ("Cancelled", "Completed"):
        flash("This slot cannot be deleted.", "danger")
        return redirect(url_for("examiner_my_slots"))

    if _effective_examination_status(slot) != "Slot Creation":
        flash("Slots can only be deleted during the slot creation timeline.", "danger")
        return redirect(url_for("examiner_my_slots"))

    booking = db.execute("""
        SELECT id
        FROM bookings
        WHERE slot_id = ?
        LIMIT 1
    """, (slot_id,)).fetchone()

    if booking:
        flash(
            "This slot has booking history and cannot be deleted.",
            "danger"
        )
        return redirect(url_for("examiner_my_slots"))

    db.execute("""
        DELETE FROM slots
        WHERE id = ? AND examiner_id = ?
    """, (slot_id, examiner_id))

    db.commit()

    flash("Examination slot deleted successfully.", "success")
    return redirect(url_for("examiner_my_slots"))


@app.route("/examiner/booked-students")
@role_required("Examiner")
def examiner_booked_students():
    db = get_db()
    examiner_id = session["user_id"]

    bookings = db.execute("""
        SELECT
            bookings.id AS booking_id,
            students.full_name AS student_name,
            students.email AS student_email,
            examinations.examination_name,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            bookings.booking_date,
            bookings.status
        FROM bookings
        JOIN users AS students
            ON bookings.student_id = students.id
        JOIN slots
            ON bookings.slot_id = slots.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE slots.examiner_id = ?
        ORDER BY
            slots.examination_date DESC,
            slots.start_time ASC
    """, (examiner_id,)).fetchall()

    return render_template(
        "examiner/examiner_booked_students.html",
        bookings=bookings
    )


@app.route("/student/examinations")
@role_required("Student")
def student_examinations():
    db = get_db()

    examinations = db.execute("""
        SELECT
            examinations.id,
            examinations.examination_name,
            examinations.examination_type,
            examinations.duration,
            examinations.maximum_marks,
            examinations.status,
            courses.course_code,
            courses.course_name
        FROM examinations
        JOIN courses
            ON examinations.course_id = courses.id
        WHERE examinations.status != 'Draft'
          AND courses.status = 'Active'
        ORDER BY examinations.id DESC
    """).fetchall()

    return render_template(
        "student/student_examinations.html",
        examinations=examinations
    )


@app.route("/student/examinations/<int:exam_id>/slots")
@role_required("Student")
def student_examination_slots(exam_id):
    db = get_db()

    examination = db.execute("""
        SELECT id, examination_name, status,
               slot_creation_start, slot_creation_end,
               slot_booking_start, slot_booking_end
        FROM examinations
        WHERE id = ?
    """, (exam_id,)).fetchone()

    if examination is None:
        abort(404)

    can_book = (
        _effective_examination_status(examination) == "Booking Open"
    )

    slots = db.execute("""
        SELECT
            slots.id,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            slots.maximum_capacity,
            slots.available_seats,
            slots.status,
            users.full_name AS examiner_name
        FROM slots
        JOIN users ON slots.examiner_id = users.id
        WHERE slots.examination_id = ?
          AND slots.status IN ('Available', 'Full')
        ORDER BY slots.examination_date, slots.start_time
    """, (exam_id,)).fetchall()

    return render_template(
        "student/student_slots.html",
        examination=examination,
        slots=slots,
        can_book=can_book
    )


@app.route("/student/slots/<int:slot_id>/book", methods=["POST"])
@role_required("Student")
def book_exam_slot(slot_id):
    db = get_db()
    student_id = session["user_id"]

    try:
        # Start a transaction and prevent concurrent booking conflicts.
        db.execute("BEGIN IMMEDIATE")

        slot = db.execute("""
            SELECT
                slots.id,
                slots.examination_id,
                slots.available_seats,
                slots.status,
                examinations.status AS examination_status,
                examinations.slot_creation_start,
                examinations.slot_creation_end,
                examinations.slot_booking_start,
                examinations.slot_booking_end
            FROM slots
            JOIN examinations
                ON slots.examination_id = examinations.id
            WHERE slots.id = ?
        """, (slot_id,)).fetchone()

        if slot is None:
            db.rollback()
            flash("Slot not found.", "danger")
            return redirect(url_for("student_examinations"))

        if _effective_examination_status(slot) != "Booking Open":
            db.rollback()
            flash("Booking is not currently open.", "warning")
            return redirect(url_for(
                "student_examination_slots",
                exam_id=slot["examination_id"]
            ))

        # Check for an existing active booking for this examination.
        existing_booking = db.execute("""
            SELECT bookings.id
            FROM bookings
            JOIN slots ON bookings.slot_id = slots.id
            WHERE bookings.student_id = ?
              AND slots.examination_id = ?
              AND bookings.status = 'Booked'
        """, (student_id, slot["examination_id"])).fetchone()

        if existing_booking:
            db.rollback()
            flash(
                "You already have a booking for this examination.",
                "warning"
            )
            return redirect(url_for(
                "student_examination_slots",
                exam_id=slot["examination_id"]
            ))

        # Check slot availability.
        if slot["status"] != "Available" or slot["available_seats"] <= 0:
            db.rollback()
            flash("This slot is full or unavailable.", "danger")
            return redirect(url_for(
                "student_examination_slots",
                exam_id=slot["examination_id"]
            ))

        # Create booking and reduce available seats.
        db.execute("""
            INSERT INTO bookings (student_id, slot_id, status)
            VALUES (?, ?, 'Booked')
        """, (student_id, slot_id))

        remaining_seats = slot["available_seats"] - 1

        new_status = "Full" if remaining_seats == 0 else "Available"

        db.execute("""
            UPDATE slots
            SET available_seats = ?,
                status = ?
            WHERE id = ?
        """, (remaining_seats, new_status, slot_id))

        db.commit()

        flash("Examination slot booked successfully.", "success")

    except Exception:
        db.rollback()
        raise

    return redirect(url_for(
        "student_examination_slots",
        exam_id=slot["examination_id"]
    ))


@app.route("/student/my-bookings")
@role_required("Student")
def student_my_bookings():
    db = get_db()
    student_id = session["user_id"]

    bookings = db.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.booking_date,
            bookings.status,
            examinations.examination_name,
            examinations.examination_type,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            slots.status AS slot_status,
            examiners.full_name AS examiner_name
        FROM bookings
        JOIN slots
            ON bookings.slot_id = slots.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        JOIN users AS examiners
            ON slots.examiner_id = examiners.id
        WHERE bookings.student_id = ?
        ORDER BY bookings.booking_date DESC
    """, (student_id,)).fetchall()

    return render_template(
        "/student/student_my_bookings.html",
        bookings=bookings
    )


@app.route("/student/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("Student")
def cancel_student_booking(booking_id):
    db = get_db()
    student_id = session["user_id"]

    try:
        db.execute("BEGIN IMMEDIATE")

        booking = db.execute("""
            SELECT
                bookings.id,
                bookings.status AS booking_status,
                bookings.slot_id,
                slots.available_seats,
                slots.maximum_capacity,
                slots.status AS slot_status,
                examinations.id AS examination_id,
                examinations.status AS examination_status,
                examinations.slot_creation_start,
                examinations.slot_creation_end,
                examinations.slot_booking_start,
                examinations.slot_booking_end
            FROM bookings
            JOIN slots
                ON bookings.slot_id = slots.id
            JOIN examinations
                ON slots.examination_id = examinations.id
            WHERE bookings.id = ?
              AND bookings.student_id = ?
        """, (booking_id, student_id)).fetchone()

        if booking is None:
            db.rollback()
            flash("Booking not found.", "danger")
            return redirect(url_for("student_my_bookings"))

        if booking["booking_status"] != "Booked":
            db.rollback()
            flash("This booking cannot be cancelled.", "warning")
            return redirect(url_for("student_my_bookings"))

        if (
            _effective_examination_status(booking) != "Booking Open"
        ):
            db.rollback()
            flash(
                "Cancellation is allowed only during the booking window.",
                "warning"
            )
            return redirect(url_for("student_my_bookings"))

        if booking["slot_status"] in ("Cancelled", "Completed"):
            db.rollback()
            flash("This slot is no longer available for cancellation.", "warning")
            return redirect(url_for("student_my_bookings"))

        # Mark the booking as cancelled; preserve its history.
        db.execute("""
            UPDATE bookings
            SET status = 'Cancelled'
            WHERE id = ?
        """, (booking_id,))

        # Restore the seat without exceeding the slot capacity.
        remaining_seats = min(
            booking["available_seats"] + 1,
            booking["maximum_capacity"]
        )

        new_slot_status = (
            "Available" if remaining_seats > 0 else "Full"
        )

        db.execute("""
            UPDATE slots
            SET available_seats = ?,
                status = ?
            WHERE id = ?
        """, (
            remaining_seats,
            new_slot_status,
            booking["slot_id"]
        ))

        db.commit()
        flash("Booking cancelled successfully.", "success")

    except Exception:
        db.rollback()
        raise

    return redirect(url_for("student_my_bookings"))


@app.route("/examiner/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@role_required("Examiner")
def evaluate_booking(booking_id):
    db = get_db()
    examiner_id = session["user_id"]

    booking = db.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.status AS booking_status,
            students.full_name AS student_name,
            examinations.id AS examination_id,
            examinations.examination_name,
            examinations.maximum_marks,
            slots.examiner_id
        FROM bookings
        JOIN users AS students
            ON bookings.student_id = students.id
        JOIN slots
            ON bookings.slot_id = slots.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE bookings.id = ?
          AND slots.examiner_id = ?
    """, (booking_id, examiner_id)).fetchone()

    if booking is None:
        abort(404)

    if booking["booking_status"] not in ("Booked", "Completed"):
        flash("This booking is not eligible for evaluation.", "warning")
        return redirect(url_for("examiner_booked_students"))

    existing_evaluation = db.execute("""
        SELECT id
        FROM evaluations
        WHERE booking_id = ?
    """, (booking_id,)).fetchone()

    if existing_evaluation:
        flash("This booking has already been evaluated.", "warning")
        return redirect(url_for("examiner_booked_students"))

    rubrics = db.execute("""
        SELECT id, criterion_name, maximum_marks, description
        FROM rubrics
        WHERE examination_id = ?
        ORDER BY id
    """, (booking["examination_id"],)).fetchall()

    if not rubrics:
        flash("No evaluation rubrics have been configured for this examination.", "warning")
        return redirect(url_for("examiner_booked_students"))

    if request.method == "POST":
        scores = []
        total_marks = 0

        try:
            for rubric in rubrics:
                marks = float(request.form.get(
                    f"marks_{rubric['id']}", ""
                ))

                if marks < 0 or marks > rubric["maximum_marks"]:
                    raise ValueError(
                        f"Marks for {rubric['criterion_name']} must be between 0 and {rubric['maximum_marks']}."
                    )

                scores.append((rubric["id"], marks))
                total_marks += marks

            if total_marks > booking["maximum_marks"]:
                raise ValueError("Total marks exceed the examination maximum marks.")

            remarks = request.form.get("remarks", "").strip()

            db.execute("BEGIN IMMEDIATE")

            # Recheck to prevent duplicate evaluations.
            existing = db.execute("""
                SELECT id FROM evaluations
                WHERE booking_id = ?
            """, (booking_id,)).fetchone()

            if existing:
                raise ValueError("This booking has already been evaluated.")

            cursor = db.execute("""
                INSERT INTO evaluations
                    (booking_id, total_marks, remarks, status)
                VALUES (?, ?, ?, 'Published')
            """, (booking_id, total_marks, remarks))

            evaluation_id = cursor.lastrowid

            for rubric_id, marks in scores:
                db.execute("""
                    INSERT INTO evaluation_scores
                        (evaluation_id, rubric_id, marks_obtained)
                    VALUES (?, ?, ?)
                """, (evaluation_id, rubric_id, marks))

            db.commit()

            flash("Evaluation submitted successfully.", "success")
            return redirect(url_for("examiner_booked_students"))

        except ValueError as error:
            db.rollback()
            flash(str(error), "danger")

        except Exception:
            db.rollback()
            raise

    return render_template(
        "/examiner/examiner_evaluate.html",
        booking=booking,
        rubrics=rubrics
    )


@app.route("/student/results")
@role_required("Student")
def student_results():
    db = get_db()
    student_id = session["user_id"]

    results = db.execute("""
        SELECT
            evaluations.id AS evaluation_id,
            evaluations.total_marks,
            evaluations.remarks,
            evaluations.status AS evaluation_status,
            examinations.examination_name,
            examinations.maximum_marks,
            slots.examination_date
        FROM evaluations
        JOIN bookings
            ON evaluations.booking_id = bookings.id
        JOIN slots
            ON bookings.slot_id = slots.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE bookings.student_id = ?
          AND evaluations.status = 'Published'
        ORDER BY slots.examination_date DESC
    """, (student_id,)).fetchall()

    return render_template(
        "/student/student_results.html",
        results=results
    )


@app.route("/admin/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@role_required("Admin")
def reschedule_booking(booking_id):
    db = get_db()

    booking = db.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.student_id,
            bookings.status AS booking_status,
            slots.id AS old_slot_id,
            slots.examination_id,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            students.full_name AS student_name,
            examinations.examination_name,
            examinations.status AS examination_status,
            examinations.slot_creation_start,
            examinations.slot_creation_end,
            examinations.slot_booking_start,
            examinations.slot_booking_end
        FROM bookings
        JOIN slots ON bookings.slot_id = slots.id
        JOIN users AS students ON bookings.student_id = students.id
        JOIN examinations
            ON slots.examination_id = examinations.id
        WHERE bookings.id = ?
    """, (booking_id,)).fetchone()

    if booking is None:
        abort(404)

    if booking["booking_status"] != "Booked":
        flash("Only active bookings can be rescheduled.", "warning")
        return redirect(url_for("manage_bookings"))

    if (
        _effective_examination_status(booking) != "Booking Open"
    ):
        flash("Bookings can only be rescheduled while booking is open.", "warning")
        return redirect(url_for("manage_bookings"))

    if request.method == "POST":
        try:
            target_slot_id = int(request.form["target_slot_id"])

            db.execute("BEGIN IMMEDIATE")

            # Recheck the original booking inside the transaction.
            current_booking = db.execute("""
                SELECT student_id, slot_id, status
                FROM bookings
                WHERE id = ?
            """, (booking_id,)).fetchone()

            if (
                current_booking is None
                or current_booking["status"] != "Booked"
            ):
                raise ValueError("This booking is no longer active.")

            examination = db.execute("""
                SELECT status, slot_creation_start, slot_creation_end,
                       slot_booking_start, slot_booking_end
                FROM examinations
                WHERE id = ?
            """, (booking["examination_id"],)).fetchone()

            if (
                examination is None
                or _effective_examination_status(examination) != "Booking Open"
            ):
                raise ValueError(
                    "Bookings can only be rescheduled while booking is open."
                )

            target_slot = db.execute("""
                SELECT id, examination_id, available_seats, status
                FROM slots
                WHERE id = ?
            """, (target_slot_id,)).fetchone()

            if target_slot is None:
                raise ValueError("Selected slot does not exist.")

            if target_slot["examination_id"] != booking["examination_id"]:
                raise ValueError(
                    "You can only select a slot from the same examination."
                )

            if target_slot_id == current_booking["slot_id"]:
                raise ValueError("Please select a different slot.")

            if (
                target_slot["status"] != "Available"
                or target_slot["available_seats"] <= 0
            ):
                raise ValueError("Selected slot is full or unavailable.")

            # Prevent another active booking for the same examination.
            duplicate = db.execute("""
                SELECT bookings.id
                FROM bookings
                JOIN slots ON bookings.slot_id = slots.id
                WHERE bookings.student_id = ?
                  AND slots.examination_id = ?
                  AND bookings.status = 'Booked'
                  AND bookings.id != ?
            """, (
                current_booking["student_id"],
                booking["examination_id"],
                booking_id
            )).fetchone()

            if duplicate:
                raise ValueError(
                    "The student already has another active booking for this examination."
                )

            # Preserve the original booking as history.
            db.execute("""
                UPDATE bookings
                SET status = 'Rescheduled'
                WHERE id = ?
            """, (booking_id,))

            # Create the replacement booking linked to the original.
            db.execute("""
                INSERT INTO bookings (
                    student_id,
                    slot_id,
                    status,
                    rescheduled_from_booking_id
                )
                VALUES (?, ?, 'Booked', ?)
            """, (
                current_booking["student_id"],
                target_slot_id,
                booking_id
            ))

            # Reduce the target slot's available seats.
            target_remaining = target_slot["available_seats"] - 1

            target_status = (
                "Full" if target_remaining == 0 else "Available"
            )

            db.execute("""
                UPDATE slots
                SET available_seats = ?,
                    status = ?
                WHERE id = ?
            """, (
                target_remaining,
                target_status,
                target_slot_id
            ))

            # Restore the seat in the original slot.
            old_slot = db.execute("""
                SELECT available_seats, maximum_capacity, status
                FROM slots
                WHERE id = ?
            """, (current_booking["slot_id"],)).fetchone()

            if old_slot and old_slot["status"] not in ("Cancelled", "Completed"):
                old_remaining = min(
                    old_slot["available_seats"] + 1,
                    old_slot["maximum_capacity"]
                )

                old_status = (
                    "Available" if old_remaining > 0 else "Full"
                )

                db.execute("""
                    UPDATE slots
                    SET available_seats = ?,
                        status = ?
                    WHERE id = ?
                """, (
                    old_remaining,
                    old_status,
                    current_booking["slot_id"]
                ))

            db.commit()

            flash("Booking rescheduled successfully.", "success")
            return redirect(url_for("manage_bookings"))

        except ValueError as error:
            db.rollback()
            flash(str(error), "danger")

        except Exception:
            db.rollback()
            raise

    available_slots = db.execute("""
        SELECT
            id,
            examination_date,
            start_time,
            end_time,
            available_seats
        FROM slots
        WHERE examination_id = ?
          AND id != ?
          AND status = 'Available'
          AND available_seats > 0
        ORDER BY examination_date, start_time
    """, (
        booking["examination_id"],
        booking["old_slot_id"]
    )).fetchall()

    return render_template(
        "/admin/admin_reschedule_booking.html",
        booking=booking,
        available_slots=available_slots
    )


@app.route("/admin/slots/<int:slot_id>/reassign-examiner", methods=["GET", "POST"])
@role_required("Admin")
def reassign_slot_examiner(slot_id):
    db = get_db()

    slot = db.execute("""
        SELECT
            slots.id,
            slots.examiner_id,
            slots.examination_id,
            slots.examination_date,
            slots.start_time,
            slots.end_time,
            examinations.examination_name,
            users.full_name AS current_examiner
        FROM slots
        JOIN examinations
            ON slots.examination_id = examinations.id
        JOIN users
            ON slots.examiner_id = users.id
        WHERE slots.id = ?
    """, (slot_id,)).fetchone()

    if slot is None:
        abort(404)

    if request.method == "POST":
        try:
            new_examiner_id = int(request.form["examiner_id"])

            examiner = db.execute("""
                SELECT id
                FROM users
                WHERE id = ?
                  AND role = 'Examiner'
                  AND status = 'Active'
            """, (new_examiner_id,)).fetchone()

            if examiner is None:
                raise ValueError("Selected examiner is not active.")

            assignment = db.execute("""
                SELECT id
                FROM examiner_assignments
                WHERE examination_id = ?
                  AND examiner_id = ?
            """, (
                slot["examination_id"],
                new_examiner_id
            )).fetchone()

            if assignment is None:
                raise ValueError(
                    "This examiner is not assigned to the examination."
                )

            if new_examiner_id == slot["examiner_id"]:
                raise ValueError("This examiner is already assigned to the slot.")

            db.execute("""
                UPDATE slots
                SET examiner_id = ?
                WHERE id = ?
            """, (new_examiner_id, slot_id))

            db.commit()

            flash("Slot examiner reassigned successfully.", "success")
            return redirect(url_for("manage_slots"))

        except ValueError as error:
            db.rollback()
            flash(str(error), "danger")

    examiners = db.execute("""
        SELECT
            users.id,
            users.full_name,
            users.email
        FROM examiner_assignments
        JOIN users
            ON examiner_assignments.examiner_id = users.id
        WHERE examiner_assignments.examination_id = ?
          AND users.role = 'Examiner'
          AND users.status = 'Active'
          AND users.id != ?
        ORDER BY users.full_name
    """, (
        slot["examination_id"],
        slot["examiner_id"]
    )).fetchall()

    return render_template(
        "/admin/admin_reassign_examiner.html",
        slot=slot,
        examiners=examiners
    )


@app.route("/admin/students")
@role_required("Admin")
def manage_students():
    db = get_db()

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT
            id,
            full_name,
            email,
            status,
            created_at
        FROM users
        WHERE role = 'Student'
    """

    params = []

    if search:
        query += """
            AND (
                full_name LIKE ?
                OR email LIKE ?
            )
        """
        value = f"%{search}%"
        params.extend([value, value])

    if status:
        query += " AND status = ?"
        params.append(status)

    query += " ORDER BY created_at DESC"

    students = db.execute(query, params).fetchall()

    return render_template(
        "/admin/admin_students.html",
        students=students,
        search=search,
        selected_status=status
    )

@app.route(
    "/admin/students/<int:student_id>/status",
    methods=["POST"]
)
@role_required("Admin")
def student_status(student_id):
    db = get_db()

    student = db.execute("""
        SELECT id, status
        FROM users
        WHERE id = ? AND role = 'Student'
    """, (student_id,)).fetchone()

    if student is None:
        abort(404)

    new_status = "Inactive" if student["status"] == "Active" else "Active"

    db.execute("""
        UPDATE users
        SET status = ?
        WHERE id = ? AND role = 'Student'
    """, (new_status, student_id))
    db.commit()

    flash(f"Student status changed to {new_status}.", "success")
    return redirect(url_for("manage_students"))

# 7. Run application
if __name__ == "__main__":
    app.run(debug=True)
