import sqlite3
from pathlib import Path

# Locate the database
BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "instance" / "emp.sqlite3"

# Connect to database
connection = sqlite3.connect(DATABASE_PATH)

# Enable foreign key checking
connection.execute("PRAGMA foreign_keys = ON")

print("\n========== EMP DATABASE VERIFICATION ==========\n")

# 1. Check database integrity
integrity = connection.execute(
    "PRAGMA integrity_check"
).fetchone()[0]

print("1. Database integrity:", integrity)

# 2. Get all user-created tables
tables = connection.execute(
    """
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
    AND name NOT LIKE 'sqlite_%'
    ORDER BY name
    """
).fetchall()

print("\n2. Database tables:")

for table in tables:
    print("-", table[0])

print("Total tables:", len(tables))

# 3. Check Admin account
admin = connection.execute(
    """
    SELECT id, full_name, email, role, status
    FROM users
    WHERE role = ?
    """,
    ("Admin",)
).fetchall()

print("\n3. Pre-created Admin account:")

for user in admin:
    print(user)

# 4. Check foreign key violations
foreign_key_errors = connection.execute(
    "PRAGMA foreign_key_check"
).fetchall()

print("\n4. Foreign key violations:", foreign_key_errors)

# 5. Final verification
expected_tables = {
    "users",
    "examiner_profiles",
    "courses",
    "examinations",
    "rubrics",
    "examiner_assignments",
    "slots",
    "bookings",
    "evaluations",
    "evaluation_scores"
}

actual_tables = {table[0] for table in tables}

print("\n========== FINAL RESULT ==========")

if (
    integrity == "ok"
    and actual_tables == expected_tables
    and len(admin) == 1
    and not foreign_key_errors
):
    print("SUCCESS: Database verification passed.")
else:
    print("FAILED: Please investigate the database.")

connection.close()
