
# Examination Management Portal (EMP)

## Project Information
- Course: Modern Application Development I (MAD-I)
- Project: Examination Management Portal

## Project Description
The Examination Management Portal is a web application designed to manage examination activities involving three roles: Admin, Examiners, and Students.

The application will support examination management, examiner slot creation, student slot booking, examination evaluation, and result management.

## Technology Stack
- Backend: Python and Flask
- Frontend: HTML, CSS, Jinja2, and a small amount of Bootstrap 5 (loaded from jsDelivr)
- Database: SQLite

## User Roles
1. Admin
2. Examiner
3. Student

## Examination Timelines and Status
Admins configure a slot-creation period followed by a student-booking period.
Once the slot-creation start time is reached, the examination status is
controlled by the timeline: `Slot Creation` during examiner slot creation,
`Closed` between periods, `Booking Open` during student booking, and `Closed`
after booking ends. Before the timeline starts, admins can set the status
manually; after it starts, status changes are disabled and the status is
synchronized with the current time on application requests.

Examiner slot management is available only when the examination status is
`Slot Creation`. Student bookings and booking reschedules are available only
when it is `Booking Open`.

## Project Status
Development in progress.
