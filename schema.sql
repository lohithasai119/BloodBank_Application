PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('donor', 'requester', 'admin')),
    phone         TEXT,
    city          TEXT,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donors (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    blood_group        TEXT NOT NULL CHECK (blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
    age                INTEGER NOT NULL,
    weight             REAL NOT NULL,
    gender             TEXT,
    last_donation_date TEXT,
    available          INTEGER NOT NULL DEFAULT 1,
    health_notes       TEXT
);

CREATE TABLE IF NOT EXISTS blood_stock (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    blood_group   TEXT NOT NULL UNIQUE,
    units         INTEGER NOT NULL DEFAULT 0 CHECK (units >= 0),
    low_threshold INTEGER NOT NULL DEFAULT 10,
    updated_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id   INTEGER NOT NULL REFERENCES donors(id) ON DELETE CASCADE,
    center     TEXT NOT NULL,
    appt_date  TEXT NOT NULL,
    appt_time  TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'scheduled'
               CHECK (status IN ('scheduled', 'completed', 'cancelled', 'missed')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS donations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id       INTEGER NOT NULL REFERENCES donors(id) ON DELETE CASCADE,
    appointment_id INTEGER UNIQUE REFERENCES appointments(id) ON DELETE SET NULL,  -- one donation per appointment
    blood_group    TEXT NOT NULL,
    units          INTEGER NOT NULL DEFAULT 1,
    donated_on     TEXT NOT NULL,
    created_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS requests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    requester_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    patient_name TEXT NOT NULL,
    blood_group  TEXT NOT NULL,
    units        INTEGER NOT NULL CHECK (units > 0),
    hospital     TEXT NOT NULL,
    city         TEXT,
    urgency      TEXT NOT NULL DEFAULT 'normal' CHECK (urgency IN ('normal', 'urgent', 'critical')),
    needed_by    TEXT,
    reason       TEXT,
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'approved', 'rejected', 'fulfilled', 'cancelled')),
    admin_note   TEXT,
    issued_group TEXT,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_appt_date ON appointments(appt_date, status);
-- a donor can hold only one scheduled appointment at a time (second safeguard for the booking route)
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_scheduled_per_donor ON appointments(donor_id) WHERE status = 'scheduled';
