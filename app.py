import os
import base64
import sqlite3
import tempfile
import cv2
import numpy as np
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, allow_headers=["Content-Type"], methods=["GET", "POST", "OPTIONS"])

DB_NAME = "users.db"
KNOWN_USERS_DIR = "known_users"
os.makedirs(KNOWN_USERS_DIR, exist_ok=True)

face_cascade = None
if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def get_db_connection():
    conn = sqlite3.connect(DB_NAME, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'client'
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS door_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            id_number TEXT NOT NULL,
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (client_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            filename TEXT NOT NULL UNIQUE,
            FOREIGN KEY (client_id) REFERENCES users(id)
        )
    """)

    initial_users = [
        ("Admin", "0700000000", "smutethia910@gmail.com", generate_password_hash("mutesh40"), "admin"),
        ("Joshyll Kim", "0711111111", "joshyllkim@gmail.com", generate_password_hash("kimathi30"), "client"),
    ]

    for name, phone, email, pw_hash, role in initial_users:
        cursor.execute(
            "INSERT OR IGNORE INTO users (name, phone, email, password_hash, role) VALUES (?, ?, ?, ?, ?)",
            (name, phone, email.lower(), pw_hash, role),
        )

    conn.commit()
    conn.close()

init_db()

def get_first_part(text, sep="."):
    return next(iter(text.rsplit(sep, 1)), "")

def extract_face_hist(image_path):
    img = cv2.imread(image_path)
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    if face_cascade is not None:
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(50, 50))
        if len(faces) > 0:
            x, y, w, h = max(faces, key=lambda f: f.item(2) * f.item(3))
            roi = gray[y:y+h, x:x+w]
        else:
            roi = gray
    else:
        h, w = gray.shape
        roi = gray[int(h*0.15):int(h*0.85), int(w*0.2):int(w*0.8)]

    roi = cv2.resize(roi, (128, 128))
    roi = cv2.equalizeHist(roi)
    hist = cv2.calcHist([roi], [0], None, [64], [0, 256])
    cv2.normalize(hist, hist)
    return hist


@app.route("/", methods=["GET"])
def home():
    return jsonify({"status": "Backend is running!"})

@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_db_connection()
    user = conn.execute(
        "SELECT id, name, phone, email, password_hash, role FROM users WHERE email = ?",
        (email,),
    ).fetchone()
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
        conn.execute(
            "INSERT INTO users (name, phone, email, password_hash, role) VALUES (?, ?, ?, ?, 'client')",
            (name, phone, email, hashed_pw),
        )
        conn.commit()
        conn.close()
        return jsonify({"message": f"Client {name} added successfully!"}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Email is already registered."}), 409
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/clients", methods=["GET"])
def get_clients():
    conn = get_db_connection()
    clients = conn.execute("""
        SELECT u.id, u.name, u.phone, u.email, COUNT(d.id) AS user_count
        FROM users u
        LEFT JOIN door_users d ON u.id = d.client_id
        WHERE u.role = 'client'
        GROUP BY u.id, u.name, u.phone, u.email
    """).fetchall()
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
        conn.execute(
            "INSERT INTO door_users (client_id, name, phone, id_number) VALUES (?, ?, ?, ?)",
            (client_id, name, phone, id_number),
        )
        conn.commit()
        conn.close()
        return jsonify({"message": f"{name} registered successfully!"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/door-users/<int:client_id>", methods=["GET"])
def get_door_users(client_id):
    conn = get_db_connection()
    members = conn.execute(
        "SELECT name, phone, id_number, registered_at FROM door_users WHERE client_id = ? ORDER BY id DESC",
        (client_id,),
    ).fetchall()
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
    final_filename = f"{clean_base}.jpg"
    save_path = os.path.join(KNOWN_USERS_DIR, final_filename)

    try:
        file.save(save_path)
        if client_id:
            conn = get_db_connection()
            conn.execute(
                "INSERT OR REPLACE INTO user_photos (client_id, filename) VALUES (?, ?)",
                (client_id, final_filename)
            )
            conn.commit()
            conn.close()

        return jsonify({
            "message": f"Photo saved as {final_filename}!",
            "filename": final_filename
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/client-photos/<int:client_id>", methods=["GET"])
def get_client_photos(client_id):
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT filename FROM user_photos WHERE client_id = ?",
        (client_id,)
    ).fetchall()
    conn.close()

    existing = [
        r["filename"] for r in rows
        if os.path.exists(os.path.join(KNOWN_USERS_DIR, r["filename"]))
    ]
    return jsonify({"photos": existing}), 200

@app.route("/known-photos/<filename>", methods=["GET"])
def serve_known_photo(filename):
    safe_name = secure_filename(filename)
    return send_from_directory(KNOWN_USERS_DIR, safe_name)

def find_best_face_match(live_hist):
    best_score = 0.0
    matched_name = None

    for filename in os.listdir(KNOWN_USERS_DIR):
        if filename.lower().endswith((".jpg", ".jpeg", ".png")):
            known_path = os.path.join(KNOWN_USERS_DIR, filename)
            known_hist = extract_face_hist(known_path)
            if known_hist is not None:
                score = cv2.compareHist(live_hist, known_hist, cv2.HISTCMP_CORREL)
                if score > best_score:
                    best_score = score
                    matched_name = get_first_part(filename, ".").capitalize()

    return matched_name, best_score

@app.route("/verify-face", methods=["POST"])
def verify_face():
    data = request.get_json(silent=True) or {}
    image_data = data.get("image", "")

    if not image_data or "," not in image_data:
        return jsonify({"match": False, "message": "No valid image received."}), 400

    try:
        header, encoded = image_data.split(",", 1)
        image_bytes = base64.b64decode(encoded)

        with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as temp_file:
            temp_file.write(image_bytes)
            temp_image_path = temp_file.name

        live_hist = extract_face_hist(temp_image_path)
        os.remove(temp_image_path)

        if live_hist is None:
            return jsonify({"match": False, "message": "Could not read camera frame."}), 400

        matched_first_name, best_score = find_best_face_match(live_hist)

        if matched_first_name and best_score >= 0.45:
            conn = get_db_connection()
            user_row = conn.execute(
                "SELECT name, phone FROM door_users WHERE LOWER(name) LIKE ? LIMIT 1",
                (f"{matched_first_name.lower()}%",)
            ).fetchone()
            conn.close()


            display_name = user_row["name"] if user_row else matched_first_name
            phone = user_row["phone"] if user_row else None

            return jsonify({
                "match": True,
                "user": display_name,
                "phone": phone,
                "message": f"Face Verified: Welcome, {display_name}!"
            }), 200

        return jsonify({
            "match": False,
            "message": "Face not recognized. Please try again."
        }), 200

    except Exception as e:
        return jsonify({"match": False, "message": f"Server error: {str(e)}"}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
