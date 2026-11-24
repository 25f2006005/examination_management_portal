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


# 4. Close database connection
@app.teardown_appcontext
def close_db(error=None):

    db = g.pop("db", None)

    if db is not None:
        db.close()


# 5. Home page
@app.route("/")
def home():

    return render_template("home.html")


# 6. Student and Examiner Registration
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
            flash("Please fill in all required fields.", "danger")

        elif password != confirm_password:
            flash("Passwords do not match.", "danger")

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

    return render_template("admin_dashboard.html")


# Examiner dashboard
@app.route("/examiner/dashboard")
@role_required("Examiner")
def examiner_dashboard():

    return render_template("examiner_dashboard.html")


# Student dashboard
@app.route("/student/dashboard")
@role_required("Student")
def student_dashboard():

    return render_template("student_dashboard.html")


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

    return render_template("courses.html", courses=courses)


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

    return render_template("edit_course.html", course=course)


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

    courses = db.execute(
        "SELECT * FROM courses ORDER BY course_code"
    ).fetchall()

    examinations = db.execute(
        """
        SELECT examinations.*, courses.course_code, courses.course_name
        FROM examinations
        JOIN courses ON examinations.course_id = courses.id
        ORDER BY examinations.id DESC
        """
    ).fetchall()

    return render_template(
        "examinations.html",
        courses=courses,
        examinations=examinations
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

        try:
            db.execute(
                """
                UPDATE examinations
                SET course_id = ?, examination_name = ?, examination_type = ?,
                    duration = ?, maximum_marks = ?
                WHERE id = ?
                """,
                (
                    course_id,
                    examination_name,
                    examination_type,
                    duration,
                    maximum_marks,
                    exam_id
                )
            )

            db.commit()
            flash("Examination updated successfully.", "success")
            return redirect(url_for("manage_examinations"))

        except sqlite3.IntegrityError:
            db.rollback()
            flash("Could not update the examination.", "danger")

    return render_template(
        "edit_examinations.html",
        examination=examination,
        courses=courses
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

            if not (
                creation_start <= creation_end
                <= booking_start <= booking_end
            ):
                flash(
                    "Invalid timeline. Slot creation must finish "
                    "before student booking begins.",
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
        "examination_timeline.html",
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
        "rubrics.html",
        examination=examination,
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

    examiners = db.execute("""
        SELECT
            users.id,
            users.full_name,
            users.email,
            users.status,
            examiner_profiles.contact_details,
            examiner_profiles.department
        FROM users
        LEFT JOIN examiner_profiles
            ON users.id = examiner_profiles.user_id
        WHERE users.role = 'Examiner'
        ORDER BY users.id DESC
    """).fetchall()

    return render_template(
        "examiners.html",
        examiners=examiners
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
        "admin_slots.html",
        slots=slots
    )


@app.route("/admin/bookings")
@role_required("Admin")
def manage_bookings():
    db = get_db()

    bookings = db.execute("""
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
        ORDER BY bookings.id DESC
    """).fetchall()

    return render_template(
        "admin_bookings.html",
        bookings=bookings
    )


# 7. Run application
if __name__ == "__main__":
    app.run(debug=True)
