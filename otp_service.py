import secrets
from datetime import datetime, timedelta, timezone

OTP_EXPIRY_SECONDS = 120  # Code stays valid for 2 minutes

def init_otp_table(cursor):
    """Creates the active_otps table in Neon PostgreSQL if it does not exist."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS active_otps (
            id SERIAL PRIMARY KEY,
            client_id INTEGER,
            user_name TEXT NOT NULL,
            phone TEXT,
            otp_code TEXT NOT NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            is_used BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
        )
    """)

def generate_and_store_otp(cursor, client_id, user_name, phone):
    """Generates a secure 6-digit OTP and saves it to Neon PostgreSQL."""
    # Generate a 6-digit numeric code (e.g., "482910")
    otp_code = f"{secrets.randbelow(1000000):06d}"
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=OTP_EXPIRY_SECONDS)

    # Invalidate any older unused OTPs for this user so only the newest code works
    cursor.execute(
        "UPDATE active_otps SET is_used = TRUE WHERE user_name = %s AND is_used = FALSE",
        (user_name,)
    )

    cursor.execute(
        """
        INSERT INTO active_otps (client_id, user_name, phone, otp_code, expires_at)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (client_id, user_name, phone, otp_code, expires_at)
    )

    return otp_code, OTP_EXPIRY_SECONDS

def verify_keypad_otp(cursor, otp_code):
    """Checks if a submitted 6-digit OTP is valid, unused, and not expired."""
    clean_code = str(otp_code).strip()
    now_utc = datetime.now(timezone.utc)

    cursor.execute(
        """
        SELECT id, client_id, user_name, phone, expires_at
        FROM active_otps
        WHERE otp_code = %s AND is_used = FALSE
        ORDER BY id DESC
        LIMIT 1
        """,
        (clean_code,)
    )
    row = cursor.fetchone()

    if not row:
        return False, None, "Invalid or already used OTP code."

    if now_utc > row["expires_at"]:
        cursor.execute("UPDATE active_otps SET is_used = TRUE WHERE id = %s", (row["id"],))
        return False, None, "OTP code has expired. Please scan your face again."

    # Mark as used immediately so it cannot be replayed
    cursor.execute("UPDATE active_otps SET is_used = TRUE WHERE id = %s", (row["id"],))
    return True, row, "OTP verified! Door unlocked."
