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

  # Create users table with a fast UNIQUE index on email
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )
    """)

  # Pre-load the two initial users (hashed for security)
  initial_users = [
      ("joshyllkim@gmail.com", generate_password_hash("kimathi30")),
      ("smutethia910@gmail.com", generate_password_hash("mutesh40")),
  ]

  for email, pw_hash in initial_users:
    cursor.execute(
        "INSERT OR IGNORE INTO users (email, password_hash) VALUES (?, ?)",
        (email.lower(), pw_hash),
    )

  conn.commit()
  conn.close()


# Run database setup immediately when the server starts
init_db()


@app.route("/", methods=["GET"])
def home():
  return jsonify({"status": "Backend is running!"})


@app.route("/login", methods=["POST"])
def login():
  data = request.get_json() or {}
  email = data.get("email", "").strip().lower()
  password = data.get("password", "")

  if not email or not password:
    return jsonify({"error": "Email and password are required."}), 400

  conn = get_db_connection()
  user = conn.execute(
      "SELECT id, email, password_hash FROM users WHERE email = ?", (email,)
  ).fetchone()
  conn.close()

  # Verify user exists and password matches the stored hash
  if user and check_password_hash(user["password_hash"], password):
    return (
        jsonify({
            "message": "Login successful!",
            "user": {"id": user["id"], "email": user["email"]},
        }),
        200,
    )

  return jsonify({"error": "Invalid email or password."}), 401


@app.route("/register", methods=["POST"])
def register():
  data = request.get_json() or {}
  email = data.get("email", "").strip().lower()
  password = data.get("password", "")

  if not email or not password:
    return jsonify({"error": "Email and password are required."}), 400

  hashed_pw = generate_password_hash(password)

  try:
    conn = get_db_connection()
    conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (?, ?)",
        (email, hashed_pw),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "User registered successfully!"}), 201
  except sqlite3.IntegrityError:
    return jsonify({"error": "Email is already registered."}), 409


if __name__ == "__main__":
  app.run(host="0.0.0.0", port=5000, debug=True)
