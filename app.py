import os
import psycopg2
from psycopg2.extras import RealDictCursor
import cloudinary.uploader
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from face_verification import CLOUDINARY_FOLDER, get_first_part, verify_base64_face
from blockchain import add_access_block, get_client_chain
from otp_service import init_otp_table, generate_and_store_otp, verify_keypad_otp

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, allow_headers=["Content-Type"], methods=["GET", "POST", "OPTIONS"])

DATABASE_URL = os.environ.get("DATABASE_URL")

def get_db_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def init_db():
    if not DATABASE_URL:
        print("WARNING: DATABASE_URL is not set.")
        return

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'client'
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS door_users (
            id SERIAL PRIMARY KEY,
            client_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            id_number TEXT NOT NULL,
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_photos (
            id SERIAL PRIMARY KEY,
            client_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            filename TEXT NOT NULL UNIQUE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS access_logs (
            id SERIAL PRIMARY KEY,
            client_id INTEGER,
            user_name TEXT NOT NULL,
            phone TEXT,
            status TEXT NOT NULL,
            previous_hash TEXT NOT NULL,
            current_hash TEXT NOT NULL,
            accessed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    init_otp_table(cursor)

    initial_users = [
        ("Admin", "0700000000", "smutethia910@gmail.com", generate_password_hash("mutesh40"), "admin"),
        ("Joshyll Kim", "0711111111", "joshyllkim@gmail.com", generate_password_hash("kimathi30"), "client"),
    ]

    for name, phone, email, pw_hash, role in initial_users:
        cursor.execute(
            """
            INSERT INTO users (name, phone, email, password_hash, role)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            """,
            (name, phone, email.lower(), pw_hash, role),
        )

    conn.commit()
    cursor.close()
    conn.close()

init_db()

@app.route("/", methods=["GET"])
def home():
    return jsonify({"status": "Backend is running with Neon, Cloudinary, Blockchain & Africa's Talking OTP!"})

@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, name, phone, email, password_hash, role FROM users WHERE email = %s",
        (email,),
    )
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if user and check_password_hash(user["password_hash"], password):
        redirect_page = "admin.html" if user["role"] == "admin" else "dashboard.html"
        return jsonify({
            "message": "Login successful!",
            "redirect": redirect_page,
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"]
            }
        }), 200

    return jsonify({"error": "Invalid email or password."}), 401

@app.route("/add-client", methods=["POST"])
def add_client():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    phone = data.get("phone", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not name or not email or not password:
        return jsonify({"error": "Name, email, and password are required."}), 400

    hashed_pw = generate_password_hash(password)

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (name, phone, email, password_hash, role) VALUES (%s, %s, %s, %s, 'client')",
            (name, phone, email, hashed_pw),
        )
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"message": f"Client {name} added successfully!"}), 201
    except psycopg2.IntegrityError:
        return jsonify({"error": "Email is already registered."}), 409
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/clients", methods=["GET"])
def get_clients():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT u.id, u.name, u.phone, u.email, COUNT(d.id) AS user_count
        FROM users u
        LEFT JOIN door_users d ON u.id = d.client_id
        WHERE u.role = 'client'
        GROUP BY u.id, u.name, u.phone, u.email
    """)
    clients = cursor.fetchall()
    cursor.close()
    conn.close()

    return jsonify({"clients": [dict(row) for row in clients]}), 200

@app.route("/add-door-user", methods=["POST"])
def add_door_user():
    data = request.get_json(silent=True) or {}
    client_id = data.get("client_id")
    name = data.get("name", "").strip()
    phone = data.get("phone", "").strip()
    id_number = data.get("id_number", "").strip()

    if not client_id or not name or not phone or not id_number:
        return jsonify({"error": "All fields are required."}), 400

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO door_users (client_id, name, phone, id_number) VALUES (%s, %s, %s, %s)",
            (client_id, name, phone, id_number),
        )
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"message": f"{name} registered successfully!"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/door-users/<int:client_id>", methods=["GET"])
def get_door_users(client_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT name, phone, id_number, registered_at FROM door_users WHERE client_id = %s ORDER BY id DESC",
        (client_id,),
    )
    members = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify({"members": [dict(row) for row in members]}), 200

@app.route("/upload-user-photo", methods=["POST"])
def upload_user_photo():
    if "photo" not in request.files:
        return jsonify({"error": "No photo file provided."}), 400

    file = request.files["photo"]
    requested_name = request.form.get("filename", file.filename or "")
    client_id = str(request.form.get("client_id", "")).strip()

    if not requested_name:
        return jsonify({"error": "Invalid filename."}), 400

    base_name = get_first_part(requested_name, ".")
    clean_base = secure_filename(base_name).lower()

    try:
        upload_result = cloudinary.uploader.upload(
            file,
            folder=CLOUDINARY_FOLDER,
            public_id=clean_base,
            overwrite=True,
            resource_type="image"
        )
        photo_url = upload_result["secure_url"]

        if client_id:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO user_photos (client_id, filename)
                VALUES (%s, %s)
                ON CONFLICT (filename) DO UPDATE SET client_id = EXCLUDED.client_id
                """,
                (client_id, photo_url)
            )
            conn.commit()
            cursor.close()
            conn.close()

        return jsonify({
            "message": f"Photo saved permanently for {clean_base}!",
            "url": photo_url
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/client-photos/<int:client_id>", methods=["GET"])
def get_client_photos(client_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT filename FROM user_photos WHERE client_id = %s",
        (client_id,)
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    return jsonify({"photos": [r["filename"] for r in rows]}), 200

@app.route("/verify-face", methods=["POST"])
def verify_face():
    data = request.get_json(silent=True) or {}
    image_data = data.get("image", "")

    if not image_data or "," not in image_data:
        return jsonify({"match": False, "message": "No valid image received."}), 400

    try:
        is_match, matched_first_name, best_score, error_msg = verify_base64_face(image_data)

        if error_msg:
            return jsonify({"match": False, "message": error_msg}), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        if is_match:
            cursor.execute(
                "SELECT client_id, name, phone FROM door_users WHERE LOWER(name) LIKE %s LIMIT 1",
                (f"{matched_first_name.lower()}%",)
            )
            user_row = cursor.fetchone()

            display_name = user_row["name"] if user_row else matched_first_name
                        client_id = user_row["client_id"] if user_row else None

            otp_code, expires_in, sms_sent = generate_and_store_otp(cursor, client_id, display_name, phone)
            block_hash = add_access_block(cursor, client_id, display_name, phone, "Face Verified - OTP Sent")
            conn.commit()
            cursor.close()
            conn.close()

            status_msg = (
                f"Face Verified: Welcome, {display_name}! OTP sent to {phone}."
                if sms_sent
                else f"Face Verified: Welcome, {display_name}! Enter your OTP."
            )

            return jsonify({
                "match": True,
                "user": display_name,
                "phone": phone,
                "sms_sent": sms_sent,
                "otp": otp_code,
                "expires_in": expires_in,
                "block_hash": block_hash,
                "message": status_msg
            }), 200

        add_access_block(cursor, None, "Unknown", None, "Denied")
        conn.commit()
        cursor.close()
        conn.close()

        return jsonify({
            "match": False,
            "message": "Face not recognized. Please try again."
        }), 200

    except Exception as e:
        return jsonify({"match": False, "message": f"Server error: {str(e)}"}), 500

@app.route("/verify-otp", methods=["POST"])
def verify_otp():
    data = request.get_json(silent=True) or {}
    otp_code = data.get("otp", "")

    if not otp_code:
        return jsonify({"unlock": False, "message": "OTP code is required."}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    is_valid, user_row, message = verify_keypad_otp(cursor, otp_code)

    if is_valid:
        add_access_block(
            cursor,
            user_row["client_id"],
            user_row["user_name"],
            user_row["phone"],
            "Unlocked (Face + OTP)"
        )
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({
            "unlock": True,
            "user": user_row["user_name"],
            "message": message
        }), 200

    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({"unlock": False, "message": message}), 401

@app.route("/access-logs/<int:client_id>", methods=["GET"])
def get_access_logs(client_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    logs, chain_valid = get_client_chain(cursor, client_id)
    cursor.close()
    conn.close()
    return jsonify({"logs": logs, "chain_valid": chain_valid}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
