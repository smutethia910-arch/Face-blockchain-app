import os
import secrets
from datetime import datetime, timedelta, timezone
import africastalking

OTP_EXPIRY_SECONDS = 120

AT_USERNAME = os.environ.get("AT_USERNAME", "sandbox")
AT_API_KEY = os.environ.get("AT_API_KEY")

sms_client = None
if AT_API_KEY:
    africastalking.initialize(AT_USERNAME, AT_API_KEY)
    sms_client = africastalking.SMS

def format_kenyan_phone(phone):
    if not phone:
        return None
    cleaned = str(phone).strip().replace(" ", "").replace("-", "")
    if cleaned.startswith("+254"):
        return cleaned
    if cleaned.startswith("254"):
        return f"+{cleaned}"
    if cleaned.startswith("0") and len(cleaned) == 10:
        return f"+254{cleaned[1:]}"
    return cleaned

def send_otp_sms(phone, user_name, otp_code):
    formatted_phone = format_kenyan_phone(phone)
    if not formatted_phone or not sms_client:
        return False, "SMS not configured or user has no phone number."

    message = f"Hello {user_name}, your Smart Door OTP is {otp_code}. Valid for 2 minutes."
    try:
        response = sms_client.send(message, [formatted_phone])
        return True, response
    except Exception as e:
        return False, str(e)

def init_otp_table(cursor):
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
    otp_code = f"{secrets.randbelow(1000000):06d}"
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=OTP_EXPIRY_SECONDS)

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

    sms_sent, sms_info = send_otp_sms(phone, user_name, otp_code)
    return otp_code, OTP_EXPIRY_SECONDS, sms_sent

def verify_keypad_otp(cursor, otp_code):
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

    cursor.execute("UPDATE active_otps SET is_used = TRUE WHERE id = %s", (row["id"],))
    return True, row, "OTP verified! Door unlocked."
