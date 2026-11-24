
import sqlite3
from config import Config

db = sqlite3.connect(Config.DATABASE)
db.execute("PRAGMA foreign_keys = ON")

try:
    columns = db.execute(
        "PRAGMA table_info(bookings)"
    ).fetchall()

    column_names = [column[1] for column in columns]

    # Add the rescheduling reference if it does not exist
    if "rescheduled_from_booking_id" not in column_names:
        db.execute("""
            ALTER TABLE bookings
            ADD COLUMN rescheduled_from_booking_id INTEGER
            REFERENCES bookings(id)
        """)

    # SQLite cannot directly modify an existing CHECK constraint.
    # Rebuild the table to allow the Rescheduled status.
    db.execute("BEGIN")

    db.execute("""
        CREATE TABLE bookings_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            slot_id INTEGER NOT NULL,
            booking_date TEXT DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL DEFAULT 'Booked' CHECK (
                status IN (
                    'Booked', 'Cancelled', 'Completed', 'Rescheduled'
                )
            ),
            rescheduled_from_booking_id INTEGER,
            FOREIGN KEY (student_id) REFERENCES users(id),
            FOREIGN KEY (slot_id) REFERENCES slots(id),
            FOREIGN KEY (rescheduled_from_booking_id)
                REFERENCES bookings_new(id)
        )
    """)

    db.execute("""
        INSERT INTO bookings_new (
            id, student_id, slot_id, booking_date,
            status, rescheduled_from_booking_id
        )
        SELECT
            id, student_id, slot_id, booking_date,
            status, rescheduled_from_booking_id
        FROM bookings
    """)

    db.execute("DROP TABLE bookings")
    db.execute("ALTER TABLE bookings_new RENAME TO bookings")

    db.commit()
    print("Booking table migration completed successfully.")

except Exception:
    db.rollback()
    raise

finally:
    db.close()
