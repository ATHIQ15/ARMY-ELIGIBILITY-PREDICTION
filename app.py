import os
import math
import time
import uuid

from flask import (
    Flask, request, jsonify, session, redirect, send_from_directory
)
import bcrypt

import database as db

# ---------------------------------------------------------------------------
# App Setup
# ---------------------------------------------------------------------------
app = Flask(__name__, static_folder=None)   # we serve files manually
app.secret_key = os.environ.get("SESSION_SECRET", "change_this_secret")
app.config["PERMANENT_SESSION_LIFETIME"] = 86400  # 1 day in seconds

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VIEWS_DIR = os.path.join(BASE_DIR, "views")
UPLOADS_DIR = os.path.join(BASE_DIR, "data", "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".doc", ".docx"}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------
def require_auth(f):
    """Decorator that redirects to / if not logged in."""
    from functools import wraps

    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            return redirect("/")
        return f(*args, **kwargs)

    return decorated


# ---------------------------------------------------------------------------
# Routes — Pages
# ---------------------------------------------------------------------------
@app.route("/")
def index_page():
    return send_from_directory(VIEWS_DIR, "index.html")


@app.route("/register", methods=["GET"])
def register_page():
    return send_from_directory(VIEWS_DIR, "index.html")


@app.route("/predict")
@require_auth
def predict_page():
    return send_from_directory(VIEWS_DIR, "predict.html")


@app.route("/dashboard")
@require_auth
def dashboard_page():
    return send_from_directory(VIEWS_DIR, "dashboard.html")


# ---------------------------------------------------------------------------
# Routes — Auth API
# ---------------------------------------------------------------------------
@app.route("/register", methods=["POST"])
def register_api():
    data = request.get_json(silent=True) or request.form
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify(success=False, message="Username and password are required."), 400

    if db.get_user(username):
        return jsonify(success=False, message="Username already exists."), 409

    try:
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        db.create_user(username, hashed)
        session.permanent = True
        session["user"] = username
        return jsonify(success=True)
    except Exception as e:
        print(f"Registration error: {e}")
        return jsonify(success=False, message="Internal server error."), 500


@app.route("/login", methods=["POST"])
def login_api():
    data = request.get_json(silent=True) or request.form
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify(success=False, message="Username and password are required."), 400

    user = db.get_user(username)
    if not user:
        return jsonify(success=False, message="Invalid credentials."), 401

    try:
        if not bcrypt.checkpw(password.encode("utf-8"), user["password"].encode("utf-8")):
            return jsonify(success=False, message="Invalid credentials."), 401
        session.permanent = True
        session["user"] = username
        return jsonify(success=True)
    except Exception as e:
        print(f"Login error: {e}")
        return jsonify(success=False, message="Internal server error."), 500


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/api/session")
def session_info():
    if "user" in session:
        return jsonify(loggedIn=True, username=session["user"])
    return jsonify(loggedIn=False)


# ---------------------------------------------------------------------------
# Routes — Document Upload & Verification
# ---------------------------------------------------------------------------
@app.route("/api/upload-document", methods=["POST"])
def upload_document():
    if "document" not in request.files:
        return jsonify(success=False, message="No file uploaded."), 400

    file = request.files["document"]
    if file.filename == "":
        return jsonify(success=False, message="No file uploaded."), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify(success=False, message="Unsupported file type. Upload PDF, DOCX, JPG, PNG, or WEBP."), 400

    # Read file data to check size
    file_data = file.read()
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify(success=False, message=f"Upload error: File too large (max 10 MB)."), 400

    # Generate unique filename
    unique = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
    stored_name = unique + ext
    file_path = os.path.join(UPLOADS_DIR, stored_name)

    with open(file_path, "wb") as f:
        f.write(file_data)

    db.insert_document({
        "username": session.get("user", "anonymous"),
        "original_name": file.filename,
        "stored_name": stored_name,
        "mimetype": file.content_type,
        "size_bytes": len(file_data),
    })

    return jsonify(success=True, file={
        "originalName": file.filename,
        "storedName": stored_name,
        "size": len(file_data),
        "mimetype": file.content_type,
    })


@app.route("/api/verify-document", methods=["POST"])
def verify_document():
    data = request.get_json(silent=True) or {}
    stored_name = data.get("storedName", "")

    if not stored_name:
        return jsonify(success=False, message="No file reference provided."), 400

    file_path = os.path.join(UPLOADS_DIR, stored_name)
    if not os.path.exists(file_path):
        return jsonify(success=False, message="File not found on server."), 404

    # Simulate verification delay
    time.sleep(1.5)

    ext = os.path.splitext(stored_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify(success=False, verified=False, message="Unrecognised document format.")

    db.mark_doc_verified(stored_name)

    size_kb = round(os.path.getsize(file_path) / 1024)
    return jsonify(
        success=True,
        verified=True,
        message="Document verified successfully.",
        details={"format": ext.replace(".", "").upper(), "sizeKB": size_kb},
    )


# ---------------------------------------------------------------------------
# Routes — Prediction API  (KNN)
# ---------------------------------------------------------------------------
def normalised_distance(candidate, record):
    ranges = {
        "age": 18,
        "height": 40,
        "weight": 50,
        "runTime": 600,
        "fitnessLevel": 2, # Beginner: 0, Intermediate: 1, Fit: 2
    }

    cand_run_sec = (candidate.get("runMin", 0) or 0) * 60 + (candidate.get("runSec", 0) or 0)
    rec_run_sec = (record.get("running", 0) or 0) * 60

    fitness_levels = {"beginner": 0, "intermediate": 1, "fit": 2}
    cand_fitness_score = fitness_levels.get(candidate.get("fitnessLevel", "beginner").lower(), 0)
    
    # Estimate record's fitness level based on pushups/situps
    rec_pushups = record.get("pushups", 0)
    rec_situps = record.get("situps", 0)
    if rec_pushups >= 40 and rec_situps >= 40:
        rec_fitness_score = 2 # Fit
    elif rec_pushups >= 20 and rec_situps >= 20:
        rec_fitness_score = 1 # Intermediate
    else:
        rec_fitness_score = 0 # Beginner
        

    diffs = {
        "age": (candidate.get("age", 0) - record.get("age", 0)) / ranges["age"],
        "height": (candidate.get("height", 0) - record.get("height", 0)) / ranges["height"],
        "weight": (candidate.get("weight", 0) - record.get("weight", 0)) / ranges["weight"],
        "runTime": (cand_run_sec - rec_run_sec) / ranges["runTime"],
        "fitnessLevel": (cand_fitness_score - rec_fitness_score) / ranges["fitnessLevel"],
    }

    return math.sqrt(sum(d * d for d in diffs.values()))


@app.route("/evaluate", methods=["POST"])
def evaluate():
    candidate = request.get_json(silent=True) or {}
    army_data = db.get_all_army_data()

    if not army_data:
        return jsonify(result="No data available", score=0)

    k = min(3, len(army_data))
    neighbours = sorted(
       [{"record": rec, "dist": normalised_distance(candidate, rec)} for rec in army_data],
        key=lambda n: n["dist"],
    )[:k]

    eligible_count = sum(1 for n in neighbours if n["record"]["eligible"])
    result = "Eligible" if eligible_count >= math.ceil(k / 2) else "Not Eligible"

    avg_dist = sum(n["dist"] for n in neighbours) / len(neighbours)
    score = max(0, min(100, round((1 - avg_dist / 2) * 100)))

    return jsonify(result=result, score=score, k=k, eligibleCount=eligible_count)


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
@app.route("/api/army-data", methods=["GET"])
def get_army_data():
    try:
        data = db.get_all_army_data()
        return jsonify(success=True, data=data)
    except Exception as e:
        print(f"Error fetching army data: {e}")
        return jsonify(success=False, message="Internal server error"), 500


@app.route("/api/save-candidate", methods=["POST"])
def save_candidate():
    candidate = request.get_json(silent=True) or {}
    
    # Calculate running time in minutes to match the database format
    run_min = float(candidate.get("runMin") or 0)
    run_sec = float(candidate.get("runSec") or 0)
    running_fractional = run_min + (run_sec / 60.0)
    
    db_candidate = {
        "age": candidate.get("age", 0),
        "height": candidate.get("height", 0.0),
        "weight": candidate.get("weight", 0.0),
        "education": candidate.get("education", ""),
        "running": round(running_fractional, 2),
        "pushups": candidate.get("pushups", 0),
        "situps": candidate.get("situps", 0),
        "eligible": candidate.get("isEligible", False)
    }
    
    try:
        db.insert_army_data(db_candidate)
        return jsonify(success=True, message="Candidate saved successfully.")
    except Exception as e:
        print(f"Error saving candidate: {e}")
        return jsonify(success=False, message="Internal server error"), 500


if __name__ == "__main__":
    db.init()
    port = int(os.environ.get("PORT", 5000))
    print(f"Server running at http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=True)
