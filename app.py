import sqlite3
from flask import Flask, jsonify, request
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
CORS(app)  # Allows your GitHub Pages frontend to connect

DB_NAME = "users.db"


def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Table for Admins and Clients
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

    # ---> [ADDED PART 1] Table for each client's registered door users <---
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

    # Pre-load initial accounts (set smutethia910 as admin)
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


@app.route("/", methods=["GET"])
def home():
    return jsonify({"status": "Backend is running!"})


# 1. Login Route: Verifies credentials and tells the frontend which dashboard to load
@app.route("/login", methods=["POST"])
def login():
    data = request.get_json() or {}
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
        # Decide redirect page based on role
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


# 2. Add Client Route: Called from your admin.html form
@app.route("/add-client", methods=["POST"])
def add_client():
    data = request.get_json() or {}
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


# 3. Get Clients Route: Loads registered clients into your admin.html table
@app.route("/clients", methods=["GET"])
def get_clients():
    conn = get_db_connection()
    clients = conn.execute(
        "SELECT id, name, phone, email FROM users WHERE role = 'client'"
    ).fetchall()
    conn.close()

    client_list = [dict(row) for row in clients]
    return jsonify({"clients": client_list}), 200


# ---> [ADDED PART 2] Routes to save and load a client's door users <---
@app.route("/add-door-user", methods=["POST"])
def add_door_user():
    data = request.get_json() or {}
    client_id = data.get("client_id")
    name = data.get("name", "").strip()
    phone = data.get("phone", "").strip()
    id_number = data.get("id_number", "").strip()

    if not client_id or not name or not phone or not id_number:
        return jsonify({"error": "All fields are required."}), 400

    conn = get_db_connection()
    conn.execute(
        "INSERT INTO door_users (client_id, name, phone, id_number) VALUES (?, ?, ?, ?)",
        (client_id, name, phone, id_number),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": f"{name} registered successfully!"}), 201


@app.route("/door-users/<int:client_id>", methods=["GET"])
def get_door_users(client_id):
    conn = get_db_connection()
    members = conn.execute(
        "SELECT name, phone, id_number, registered_at FROM door_users WHERE client_id = ? ORDER BY id DESC",
        (client_id,),
    ).fetchall()
    conn.close()
    return jsonify({"members": [dict(row) for row in members]}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
