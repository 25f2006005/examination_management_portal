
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


# 7. Run application
if __name__ == "__main__":
    app.run(debug=True)
