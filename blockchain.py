import hashlib
from datetime import datetime, timezone


def calculate_block_hash(previous_hash, client_id, user_name, phone, status, timestamp_str):
    """Creates a SHA-256 fingerprint from the block's data and previous hash."""
    raw_block = f"{previous_hash}|{client_id}|{user_name}|{phone}|{status}|{timestamp_str}"
    return hashlib.sha256(raw_block.encode("utf-8")).hexdigest()


def add_access_block(cursor, client_id, user_name, phone, status):
    """Links a new door access event to the latest block in Neon PostgreSQL."""
    cursor.execute("SELECT current_hash FROM access_logs ORDER BY id DESC LIMIT 1")
    last_row = cursor.fetchone()
    previous_hash = last_row["current_hash"] if last_row else "0" * 64

    timestamp_str = datetime.now(timezone.utc).isoformat()
    current_hash = calculate_block_hash(
        previous_hash, client_id, user_name, phone, status, timestamp_str
    )

    cursor.execute(
        """
        INSERT INTO access_logs (client_id, user_name, phone, status, previous_hash, current_hash)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (client_id, user_name, phone, status, previous_hash, current_hash)
    )
    return current_hash


def get_client_chain(cursor, client_id, limit=50):
    """Fetches a client's door access blocks and checks if their hash links are intact."""
    cursor.execute(
        """
        SELECT id, user_name, phone, status, previous_hash, current_hash, accessed_at
        FROM access_logs
        WHERE client_id = %s
        ORDER BY id DESC
        LIMIT %s
        """,
        (client_id, limit)
    )
    rows = [dict(row) for row in cursor.fetchall()]

    # Verify consecutive links in the returned slice
    chain_valid = True
    for i in range(len(rows) - 1):
        newer_block = rows[i]
        older_block = rows[i + 1]
        if newer_block["id"] == older_block["id"] + 1:
            if newer_block["previous_hash"] != older_block["current_hash"]:
                chain_valid = False
                break

    return rows, chain_valid
