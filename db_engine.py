import sqlite3
from datetime import datetime

DB_PATH = "railguard.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS issued_tickets (
            ticket_id TEXT PRIMARY KEY,
            pnr TEXT,
            train_no TEXT,
            origin TEXT,
            destination TEXT,
            travel_class TEXT,
            fare INTEGER,
            passengers INTEGER,
            issued_at TEXT,
            status TEXT DEFAULT 'ACTIVE',
            first_scanned_at TEXT,
            scanned_station TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id TEXT,
            station TEXT,
            result TEXT,
            cdp_score REAL,
            details TEXT,
            timestamp TEXT
        )
    """)
    conn.commit()
    conn.close()

def record_issued_ticket(payload: dict):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO issued_tickets
        (ticket_id, pnr, train_no, origin, destination, travel_class, fare, passengers, issued_at, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
    """, (
        payload["tid"],
        payload["pnr"],
        payload["trn"],
        payload["src"],
        payload["dst"],
        payload["cls"],
        payload["fare"],
        payload["pax"],
        payload["ts"],
    ))
    conn.commit()
    conn.close()

def check_and_lock_ticket(ticket_id: str, station: str):
    """
    Offline anti-replay lock.
    Returns (is_first_use: bool, status_msg: str)
    """
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT status, first_scanned_at, scanned_station FROM issued_tickets WHERE ticket_id = ?", (ticket_id,))
    row = c.fetchone()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if row is None:
        conn.close()
        return True, "NOT_IN_LOCAL_DB_BUT_SIGNATURE_VALID"

    status, first_scanned, prev_station = row
    if status == "USED":
        conn.close()
        return False, f"REPLAY_BLOCKED: Already scanned at {prev_station} on {first_scanned}"

    c.execute("""
        UPDATE issued_tickets
        SET status = 'USED', first_scanned_at = ?, scanned_station = ?
        WHERE ticket_id = ?
    """, (now, station, ticket_id))
    conn.commit()
    conn.close()
    return True, "LOCKED_AS_USED"

def log_audit(ticket_id: str, station: str, result: str, cdp_score: float, details: str):
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("""
        INSERT INTO audit_logs (ticket_id, station, result, cdp_score, details, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (ticket_id, station, result, cdp_score, details, now))
    conn.commit()
    conn.close()

def get_audit_logs():
    init_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, ticket_id, station, result, cdp_score, details, timestamp FROM audit_logs ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()
    return rows
