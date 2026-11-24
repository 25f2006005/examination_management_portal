
PRAGMA foreign_keys = ON;

-- 1. Users: Admin, Examiner and Student
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (
        role IN ('Admin', 'Examiner', 'Student')
    ),
    status TEXT NOT NULL DEFAULT 'Active',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Examiner Profile
CREATE TABLE IF NOT EXISTS examiner_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    contact_details TEXT,
    department TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- 3. Courses
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT NOT NULL UNIQUE,
    course_name TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'Active'
);

-- 4. Examinations
CREATE TABLE IF NOT EXISTS examinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id INTEGER NOT NULL,
    examination_name TEXT NOT NULL,
    examination_type TEXT NOT NULL CHECK (
        examination_type IN (
            'Viva', 'Practical', 'Project Demo', 'Assessment'
        )
    ),
    duration INTEGER NOT NULL,
    maximum_marks REAL NOT NULL,
    slot_creation_start TEXT,
    slot_creation_end TEXT,
    slot_booking_start TEXT,
    slot_booking_end TEXT,
    status TEXT NOT NULL DEFAULT 'Draft' CHECK (
        status IN (
            'Draft', 'Slot Creation', 'Booking Open',
            'Closed', 'Completed'
        )
    ),
    FOREIGN KEY (course_id) REFERENCES courses(id)
);

-- 5. Examination Rubrics
CREATE TABLE IF NOT EXISTS rubrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    criterion_name TEXT NOT NULL,
    maximum_marks REAL NOT NULL,
    weightage REAL,
    description TEXT,
    FOREIGN KEY (examination_id) REFERENCES examinations(id)
);

-- 6. Examiner Assignments
CREATE TABLE IF NOT EXISTS examiner_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    examiner_id INTEGER NOT NULL,
    UNIQUE (examination_id, examiner_id),
    FOREIGN KEY (examination_id) REFERENCES examinations(id),
    FOREIGN KEY (examiner_id) REFERENCES users(id)
);

-- 7. Examination Slots
CREATE TABLE IF NOT EXISTS slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    examination_id INTEGER NOT NULL,
    examiner_id INTEGER NOT NULL,
    examination_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    maximum_capacity INTEGER NOT NULL,
    available_seats INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Available' CHECK (
        status IN ('Available', 'Full', 'Cancelled', 'Completed')
    ),
    FOREIGN KEY (examination_id) REFERENCES examinations(id),
    FOREIGN KEY (examiner_id) REFERENCES users(id),
    CHECK (maximum_capacity > 0),
    CHECK (available_seats >= 0),
    CHECK (available_seats <= maximum_capacity)
);


-- 8. Bookings
CREATE TABLE IF NOT EXISTS bookings (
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
    FOREIGN KEY (rescheduled_from_booking_id) REFERENCES bookings(id)
);


-- 9. Evaluations
CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL UNIQUE,
    total_marks REAL,
    remarks TEXT,
    status TEXT NOT NULL DEFAULT 'Draft' CHECK (
        status IN ('Draft', 'Published')
    ),
    FOREIGN KEY (booking_id) REFERENCES bookings(id)
);

-- 10. Individual Rubric Evaluation Scores
CREATE TABLE IF NOT EXISTS evaluation_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evaluation_id INTEGER NOT NULL,
    rubric_id INTEGER NOT NULL,
    marks_obtained REAL NOT NULL,
    UNIQUE (evaluation_id, rubric_id),
    FOREIGN KEY (evaluation_id) REFERENCES evaluations(id),
    FOREIGN KEY (rubric_id) REFERENCES rubrics(id)
);
