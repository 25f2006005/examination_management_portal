
import sqlite3
from pathlib import Path
from getpass import getpass
from werkzeug.security import generate_password_hash


# Get the project directory
BASE_DIR = Path(__file__).resolve().parent

# Define database and schema locations
INSTANCE_DIR = BASE_DIR / "instance"
DATABASE_PATH = INSTANCE_DIR / "emp.sqlite3"
SCHEMA_PATH = BASE_DIR / "schema.sql"


def create_database():
    # Create instance folder if it does not exist
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    # Connect to SQLite database
    connection = sqlite3.connect(DATABASE_PATH)

    try:
        # Enable foreign key enforcement
        connection.execute("PRAGMA foreign_keys = ON")

        # Read SQL commands from schema.sql
        with open(SCHEMA_PATH, "r", encoding="utf-8") as schema_file:
            schema = schema_file.read()

        # Execute SQL commands to create tables
        connection.executescript(schema)

        # Save database changes
        connection.commit()

        print("Database tables created successfully.")

        # Check whether an Admin account already exists
        admin = connection.execute(
            "SELECT id FROM users WHERE role = ? LIMIT 1",
            ("Admin",)
        ).fetchone()

        if admin:
            print("Admin account already exists. Skipping creation.")

        else:
            print("\nCreate the pre-existing Admin account.")

            name = input("Admin name: ").strip()
            email = input("Admin email: ").strip().lower()
            password = getpass("Admin password: ")
            confirm_password = getpass("Confirm password: ")

            if not name or not email or not password:
                raise ValueError("All Admin details are required.")

            if password != confirm_password:
                raise ValueError("Passwords do not match.")

            # Hash the password before storing it
            password_hash = generate_password_hash(password)

            # Insert Admin account into users table
            connection.execute(
                """
                INSERT INTO users
                (full_name, email, password_hash, role, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, email, password_hash, "Admin", "Active")
            )

            connection.commit()

            print("Admin account created successfully.")

        print(f"\nDatabase location: {DATABASE_PATH}")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    create_database()
