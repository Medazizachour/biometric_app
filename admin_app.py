# admin_app.py
from flask import (
    Flask, request, jsonify, session,
    redirect, url_for, render_template, flash
)
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
from Script.db_connection import get_cursor
import base64
import os
import io
import re
import csv
from datetime import timedelta
from io import StringIO

# Load environment variables from .env file (if present)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, use system environment variables

app = Flask(__name__)

# Load secret key from environment variable (set in .env / OS env)
# Fall back to a dev-only default — NEVER use the fallback in production!
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "DEV_ONLY_CHANGE_ME_IN_PRODUCTION")

# ===== SESSION SECURITY =====
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
app.config['SESSION_COOKIE_SECURE'] = False  # HTTPS only (set False for dev/http)
app.config['SESSION_COOKIE_HTTPONLY'] = True  # Prevent JS access
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF protection
app.config['SESSION_COOKIE_DOMAIN'] = None  # Allow all domains for dev

ALLOWED_AUTHORITIES = {"Operator", "Engineer", "Service"}  # Service = Admin


# =========================================
# Input Validation Helpers
# =========================================

def validate_code(value, name="Code", max_len=50):
    """
    Validate alphanumeric codes (UID, LineCode, MachineCode).
    Pattern: A-Z, 0-9, underscore, hyphen only.
    """
    if not value:
        return None, f"{name} cannot be empty"
    value = value.strip().upper()
    if len(value) > max_len:
        return None, f"{name} cannot exceed {max_len} characters"
    if not re.match(r'^[A-Z0-9_-]+$', value):
        return None, f"{name} can only contain letters, numbers, underscore, and hyphen"
    return value, None

def validate_password(password, min_length=8):
    """
    Validate password meets minimum security requirements.
    """
    if not password:
        return None, "Password cannot be empty"
    if len(password) < min_length:
        return None, f"Password must be at least {min_length} characters"
    # Could add complexity checks (uppercase, symbols, etc.)
    return password, None

def validate_base64_size(b64_string, max_size=4096):
    """
    Validate Base64 string decodes to acceptable size.
    """
    try:
        decoded = base64.b64decode(b64_string, validate=True)
        if len(decoded) > max_size:
            return None, f"Fingerprint template too large (max {max_size} bytes)"
        return decoded, None
    except Exception as e:
        return None, f"Invalid Base64 format: {str(e)}"


# =========================================
# CSRF Protection Helper
# =========================================

def generate_csrf_token():
    """Generate a CSRF token for the session."""
    if '_csrf_token' not in session:
        import secrets
        session['_csrf_token'] = secrets.token_hex(32)
    return session['_csrf_token']

def validate_csrf_token(token):
    """Validate CSRF token from request."""
    if '_csrf_token' not in session:
        return False
    return session['_csrf_token'] == token

app.jinja_env.globals['csrf_token'] = generate_csrf_token


# =========================================
# Helpers & decorators
# =========================================

def row_to_dict(cursor, row):
    return {desc[0]: value for desc, value in zip(cursor.description, row)}


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped_view


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        if session.get("authority") != "Service":
            return "Forbidden (Admin only)", 403
        return view(*args, **kwargs)
    return wrapped_view

def csrf_protect(view):
    """
    CSRF protection decorator for POST requests.
    Extract token from form data and validate.
    """
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if request.method == "POST":
            token = request.form.get('_csrf_token')
            if not token or not validate_csrf_token(token):
                flash("Security validation failed. Please try again.", "error")
                return redirect(request.referrer or url_for("admin_home"))
        return view(*args, **kwargs)
    return wrapped_view


# =========================================
# Task 2.1 – Admin Login & Role Validation
# =========================================

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    print(f"[LOGIN] Attempt with username: {username}")

    if not username or not password:
        flash("Username and password are required", "error")
        return redirect(url_for("login"))

    try:
        with get_cursor(commit=False) as cursor:
            cursor.execute("""
                SELECT UserId, Username, PasswordHash, Authority
                FROM dbo.Users
                WHERE Username = ? AND IsActive = 1
            """, (username,))
            row = cursor.fetchone()

        if not row:
            print(f"[LOGIN] User '{username}' not found in database")
            flash("Invalid username or password", "error")
            return redirect(url_for("login"))

        user_id, db_username, password_hash, authority = row
        print(f"[LOGIN] User found: {db_username} (Authority: {authority}), Hash present: {password_hash is not None}")

        if password_hash is None or not check_password_hash(password_hash, password):
            print(f"[LOGIN] Password check failed for user: {db_username}")
            flash("Invalid username or password", "error")
            return redirect(url_for("login"))

        print(f"[LOGIN] Authentication successful for user: {db_username}")
        
        # Make session permanent so it persists across requests
        session.permanent = True
    except Exception as e:
        print(f"[LOGIN ERROR] Database error: {str(e)}")
        flash("An error occurred during login. Please try again.", "error")
        return redirect(url_for("login"))

    # For admin features we also check authority
    session["user_id"] = int(user_id)
    session["username"] = db_username
    session["authority"] = authority

    return redirect(url_for("admin_home"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def admin_home():
    return render_template("admin_home.html")


@app.route("/biometric-database")
@admin_required
def biometric_database():
    """Display biometric database dashboard with user records and system metrics."""
    with get_cursor(commit=False) as cursor:
        # Get all users
        cursor.execute("""
            SELECT UserId, UID, [Name], Authority,
                   Username, IsActive, CreatedAt, UpdatedAt
            FROM dbo.Users
            ORDER BY UserId DESC
        """)
        users = cursor.fetchall()
        total_users = len(users) if users else 0
        
        # Count users pending fingerprint capture (those without fingerprint template)
        cursor.execute("""
            SELECT COUNT(*) FROM dbo.Users 
            WHERE FingerprintTemplate IS NULL
        """)
        result = cursor.fetchone()
        pending_scans = result[0] if result else 0
    
    return render_template(
        "biometric_dashboard.html",
        users=users,
        total_users=total_users,
        pending_scans=pending_scans
    )


# =========================================
# Task 2.2 – Admin UI: User Management
# =========================================

@app.route("/admin/users", methods=["GET"])
@admin_required
def admin_users_list():
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT UserId, UID, [Name], Authority,
                   Username, IsActive, CreatedAt, UpdatedAt
            FROM dbo.Users
            ORDER BY UserId
        """)
        rows = cursor.fetchall()
        users = [row_to_dict(cursor, r) for r in rows]

    return render_template("users.html", users=users, allowed_authorities=ALLOWED_AUTHORITIES)


@app.route("/admin/users/new", methods=["GET", "POST"])
@admin_required
def admin_users_new():
    if request.method == "GET":
        session['_csrf_token'] = generate_csrf_token()
        return render_template("user_form.html", allowed_authorities=ALLOWED_AUTHORITIES)

    # POST: create user
    print("[DEBUG] User creation form submitted")
    uid = request.form.get("uid", "").strip()
    name = request.form.get("name", "").strip()
    authority = request.form.get("authority", "").strip()
    username = request.form.get("username", "").strip() or None
    password_raw = request.form.get("password", "").strip() or None
    fingerprint_b64 = request.form.get("fingerprintTemplateBase64", "").strip() or None
    
    print(f"[DEBUG] Form data: UID={uid}, Name={name}, Authority={authority}, Username={username}")
    
    # CSRF protection
    token = request.form.get('_csrf_token')
    if not token or not validate_csrf_token(token):
        print("[DEBUG] CSRF validation failed")
        flash("Security validation failed. Please try again.", "error")
        return redirect(url_for("admin_users_new"))

    # Validate UID
    uid, error = validate_code(uid, "UID", max_len=50)
    if error:
        print(f"[DEBUG] UID validation error: {error}")
        flash(f"UID validation failed: {error}", "error")
        return redirect(url_for("admin_users_new"))

    # Validate name
    if not name:
        print("[DEBUG] Name is empty")
        flash("Name is required", "error")
        return redirect(url_for("admin_users_new"))
    if len(name) > 100:
        flash("Name cannot exceed 100 characters", "error")
        return redirect(url_for("admin_users_new"))

    # Validate authority
    if authority not in ALLOWED_AUTHORITIES:
        print(f"[DEBUG] Invalid authority: {authority}, allowed: {ALLOWED_AUTHORITIES}")
        flash("Invalid authority value", "error")
        return redirect(url_for("admin_users_new"))

    # Validate password (optional but if provided, must meet requirements)
    if password_raw:
        password_raw, error = validate_password(password_raw)
        if error:
            print(f"[DEBUG] Password validation error: {error}")
            flash(f"Password validation failed: {error}", "error")
            return redirect(url_for("admin_users_new"))

    # Validate fingerprint template
    fingerprint_bytes = None
    if fingerprint_b64:
        fingerprint_bytes, error = validate_base64_size(fingerprint_b64, max_size=4096)
        if error:
            print(f"[DEBUG] Fingerprint validation error: {error}")
            flash(f"Fingerprint validation failed: {error}", "error")
            return redirect(url_for("admin_users_new"))

    # Hash password if provided
    hashed_password = generate_password_hash(password_raw) if password_raw else None

    try:
        print("[DEBUG] Starting database insert...")
        with get_cursor() as cursor:
            # Check UID uniqueness
            cursor.execute("SELECT COUNT(*) FROM dbo.Users WHERE UID = ?", (uid,))
            count = cursor.fetchone()[0]
            if count > 0:
                print(f"[DEBUG] UID {uid} already exists")
                flash("UID already exists", "error")
                return redirect(url_for("admin_users_new"))

            # Check username uniqueness if provided
            if username:
                cursor.execute("SELECT COUNT(*) FROM dbo.Users WHERE Username = ?", (username,))
                if cursor.fetchone()[0] > 0:
                    print(f"[DEBUG] Username {username} already exists")
                    flash("Username already exists", "error")
                    return redirect(url_for("admin_users_new"))

            # Insert new user
            print(f"[DEBUG] Inserting user: {uid}, {name}, {authority}")
            cursor.execute("""
                INSERT INTO dbo.Users (UID, [Name], Authority, Username, PasswordHash, FingerprintTemplate)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (uid, name, authority, username, hashed_password, fingerprint_bytes))
            print(f"[DEBUG] User inserted successfully")

        flash("User created successfully", "success")
        print("[DEBUG] Redirecting to user list")
        return redirect(url_for("admin_users_list"))
    
    except Exception as e:
        print(f"[ERROR] Database error during user creation: {str(e)}")
        import traceback
        print(traceback.format_exc())
        flash(f"Database error: {str(e)}", "error")
        return redirect(url_for("admin_users_new"))



@app.route('/admin/users/new/capture', methods=['POST'])
@admin_required
def admin_users_new_capture():
    """Create a user and capture fingerprint immediately from scanner.

    This endpoint accepts the same form fields as `admin_users_new` and will
    block while waiting for the scanner to capture a fingerprint. The
    resulting template is stored in `dbo.Users.FingerprintTemplate`.
    """
    uid = request.form.get("uid", "").strip()
    name = request.form.get("name", "").strip()
    authority = request.form.get("authority", "").strip()
    username = request.form.get("username", "").strip() or None
    password_raw = request.form.get("password", "").strip() or None

    if not uid or not name or not authority:
        flash("UID, Name and Authority are required", "error")
        return redirect(url_for('admin_users_new'))

    if authority not in ALLOWED_AUTHORITIES:
        flash("Invalid authority value", "error")
        return redirect(url_for('admin_users_new'))

    # Capture fingerprint via scanner helper
    try:
        from Script import Verification as verifier
        import ctypes

        # Capture image (blocks until placed)
        img_buf, w, h = verifier.capture_image()

        # Generate template using the public API
        fingerprint_bytes = verifier.enroll_template(img_buf, w, h)

    except Exception as e:
        flash(f'Fingerprint capture failed: {e}', 'error')
        return redirect(url_for('admin_users_new'))

    # Create user and insert template
    try:
        from werkzeug.security import generate_password_hash
        hashed_password = generate_password_hash(password_raw) if password_raw else None

        with get_cursor() as cursor:
            # check UID uniqueness
            cursor.execute("SELECT COUNT(*) FROM dbo.Users WHERE UID = ?", (uid,))
            if cursor.fetchone()[0] > 0:
                flash("UID already exists", "error")
                return redirect(url_for('admin_users_new'))

            if username:
                cursor.execute("SELECT COUNT(*) FROM dbo.Users WHERE Username = ?", (username,))
                if cursor.fetchone()[0] > 0:
                    flash("Username already exists", "error")
                    return redirect(url_for('admin_users_new'))

            cursor.execute("""
                INSERT INTO dbo.Users (UID, [Name], Authority, Username, PasswordHash, FingerprintTemplate)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (uid, name, authority, username, hashed_password, fingerprint_bytes))

        flash('User created and fingerprint captured', 'success')
        return redirect(url_for('admin_users_list'))

    except Exception as e:
        flash(f'Failed to create user: {e}', 'error')
        return redirect(url_for('admin_users_new'))



@app.route('/admin/scanner/capture_preview', methods=['POST'])
@admin_required
def scanner_capture_preview():
    """Capture a single grayscale image from the scanner and return PNG base64.

    This endpoint is intended for AJAX preview in the UI. It will block while
    waiting for the user to place the finger on the scanner.
    """
    try:
        # Import at runtime to avoid failing when scanner DLLs are absent
        from Script import Verification as verifier
        import ctypes
        from PIL import Image

        # Capture raw image (blocks until finger placed)
        img_buf, w, h = verifier.capture_image()

        # Convert ctypes buffer to bytes and create PIL Image (grayscale)
        size = int(w) * int(h)
        raw_bytes = bytes((img_buf[i] for i in range(size)))

        image = Image.frombytes('L', (int(w), int(h)), raw_bytes)

        # Optional resize for faster preview (scale down to max width 400)
        max_width = 400
        if image.width > max_width:
            ratio = max_width / image.width
            new_size = (max_width, int(image.height * ratio))
            image = image.resize(new_size)

        buf = io.BytesIO()
        image.save(buf, format='PNG')
        png_data = buf.getvalue()

        return jsonify({'image': base64.b64encode(png_data).decode('ascii')})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/fingerprint/capture', methods=['POST'])
@admin_required
def api_fingerprint_capture():
    """AJAX endpoint to capture a fingerprint template (Enroll) and return Base64.

    Used by the web UI overlay to implement the interactive capture flow.
    """
    try:
        from Script import Verification as verifier
        import ctypes

        # Capture raw image from device (blocks until finger placed)
        img_buf, w, h = verifier.capture_image()

        # Generate template using the public API
        tpl_bytes = verifier.enroll_template(img_buf, w, h)
        tpl_b64 = base64.b64encode(tpl_bytes).decode('ascii')

        return jsonify({'template_b64': tpl_b64})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route("/admin/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def admin_users_delete(user_id: int):
    with get_cursor() as cursor:
        cursor.execute("""
            UPDATE dbo.Users
            SET IsActive = 0, UpdatedAt = SYSDATETIME()
            WHERE UserId = ?
        """, (user_id,))
        if cursor.rowcount == 0:
            flash("User not found", "error")
        else:
            flash("User deactivated", "success")

    return redirect(url_for("admin_users_list"))


# Capture fingerprint (stub: expects Base64 text from some capture tool)
@app.route("/admin/users/<int:user_id>/fingerprint", methods=["POST"])
@admin_required
def admin_users_update_fingerprint(user_id: int):
    fingerprint_b64 = request.form.get("fingerprintTemplateBase64", "").strip()
    if not fingerprint_b64:
        flash("No fingerprint data provided", "error")
        return redirect(url_for("admin_users_list"))

    try:
        fingerprint_bytes = base64.b64decode(fingerprint_b64)
    except Exception:
        flash("Invalid Base64 fingerprint data", "error")
        return redirect(url_for("admin_users_list"))

    with get_cursor() as cursor:
        cursor.execute("""
            UPDATE dbo.Users
            SET FingerprintTemplate = ?, UpdatedAt = SYSDATETIME()
            WHERE UserId = ?
        """, (fingerprint_bytes, user_id))
        if cursor.rowcount == 0:
            flash("User not found", "error")
        else:
            flash("Fingerprint updated", "success")

    return redirect(url_for("admin_users_list"))


@app.route("/admin/users/<int:user_id>/capture", methods=["POST"])
@admin_required
def admin_users_capture_fingerprint(user_id: int):
    """Capture a fingerprint template from the connected scanner and save it.

    This uses the helper in `Script.Verification`. The function will block
    while waiting for the user to place their finger on the device.
    """
    try:
        # Import here so the admin panel can run even if the scanner DLLs are missing
        from Script import Verification as verifier
        import ctypes
        import base64

        # Capture raw image from device (blocks until finger placed)
        img_buf, w, h = verifier.capture_image()

        # Generate template using the public API
        template_bytes = verifier.enroll_template(img_buf, w, h)

        # Update DB
        with get_cursor() as cursor:
            cursor.execute(
                """
                UPDATE dbo.Users
                SET FingerprintTemplate = ?, UpdatedAt = SYSDATETIME()
                WHERE UserId = ?
                """,
                (template_bytes, user_id),
            )
            if cursor.rowcount == 0:
                flash("User not found", "error")
            else:
                flash("Fingerprint captured and saved.", "success")

    except Exception as e:
        flash(f"Fingerprint capture failed: {e}", "error")

    return redirect(url_for("admin_users_list"))


# =========================================
# Task 2.3 – Lines & Machines Management
# =========================================

@app.route("/admin/lines", methods=["GET", "POST"])
@admin_required
def admin_lines():
    if request.method == "POST":
        line_code = request.form.get("lineCode", "").strip()
        line_name = request.form.get("lineName", "").strip()
        
        # CSRF validation
        token = request.form.get('_csrf_token')
        if not token or not validate_csrf_token(token):
            flash("Security validation failed. Please try again.", "error")
            return redirect(url_for("admin_lines"))

        # Validate LineCode
        line_code, error = validate_code(line_code, "LineCode", max_len=50)
        if error:
            flash(f"LineCode validation failed: {error}", "error")
            return redirect(url_for("admin_lines"))

        # Validate LineName
        if not line_name:
            flash("Line name is required", "error")
            return redirect(url_for("admin_lines"))
        if len(line_name) > 100:
            flash("Line name cannot exceed 100 characters", "error")
            return redirect(url_for("admin_lines"))

        try:
            with get_cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM dbo.Lines WHERE LineCode = ?", (line_code,))
                if cursor.fetchone()[0] > 0:
                    flash("LineCode already exists", "error")
                else:
                    cursor.execute("""
                        INSERT INTO dbo.Lines (LineCode, LineName)
                        VALUES (?, ?)
                    """, (line_code, line_name))
                    flash("Line added successfully", "success")
        except Exception as e:
            flash(f"Database error: {str(e)}", "error")

        return redirect(url_for("admin_lines"))

    # GET – list lines
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT LineId, LineCode, LineName, IsActive, CreatedAt, UpdatedAt
            FROM dbo.Lines
            WHERE IsActive = 1
            ORDER BY LineId
        """)
        rows = cursor.fetchall()
        lines = [row_to_dict(cursor, r) for r in rows]
        
        # Fetch all machines for all lines
        cursor.execute("""
            SELECT MachineId, MachineCode, MachineName, LineId, IsActive, CreatedAt, UpdatedAt
            FROM dbo.Machines
            WHERE IsActive = 1
            ORDER BY LineId, MachineId
        """)
        machine_rows = cursor.fetchall()
        
        # Group machines by LineId for easy template access
        machines_by_line = {}
        for machine_row in machine_rows:
            machine_dict = row_to_dict(cursor, machine_row)
            line_id = machine_dict['LineId']
            if line_id not in machines_by_line:
                machines_by_line[line_id] = []
            machines_by_line[line_id].append(machine_dict)
        
        # Attach machines to each line for template
        for line in lines:
            line['machines'] = machines_by_line.get(line['LineId'], [])
    
    session['_csrf_token'] = generate_csrf_token()
    return render_template("lines.html", lines=lines)


@app.route("/admin/lines/<int:line_id>/delete", methods=["POST"])
@admin_required
def admin_lines_delete(line_id: int):
    with get_cursor() as cursor:
        cursor.execute("""
            UPDATE dbo.Lines
            SET IsActive = 0, UpdatedAt = SYSDATETIME()
            WHERE LineId = ?
        """, (line_id,))
        if cursor.rowcount == 0:
            flash("Line not found", "error")
        else:
            flash("Line deactivated", "success")
    return redirect(url_for("admin_lines"))








# =========================================
# Task 2.4 – Application Configuration UI
# =========================================

@app.route("/admin/config", methods=["GET", "POST"])
@admin_required
def admin_config():
    if request.method == "POST":
        key = request.form.get("key", "").strip()
        value = request.form.get("value", "").strip()
        category = request.form.get("category", "").strip() or None
        is_sensitive = 1 if request.form.get("isSensitive") == "on" else 0

        if not key:
            flash("Key is required", "error")
            return redirect(url_for("admin_config"))

        with get_cursor() as cursor:
            # insert or update
            cursor.execute("SELECT ConfigId FROM dbo.ApplicationConfig WHERE [Key] = ?", (key,))
            row = cursor.fetchone()
            if row:
                cursor.execute("""
                    UPDATE dbo.ApplicationConfig
                    SET [Value] = ?, Category = ?, IsSensitive = ?, UpdatedAt = SYSDATETIME()
                    WHERE [Key] = ?
                """, (value, category, is_sensitive, key))
                flash("Configuration updated", "success")
            else:
                cursor.execute("""
                    INSERT INTO dbo.ApplicationConfig ([Key], [Value], Category, IsSensitive, UpdatedAt)
                    VALUES (?, ?, ?, ?, SYSDATETIME())
                """, (key, value, category, is_sensitive))
                flash("Configuration added", "success")

        return redirect(url_for("admin_config"))

    # GET – list all config
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT ConfigId, [Key], [Value], Category, IsSensitive, UpdatedAt
            FROM dbo.ApplicationConfig
            ORDER BY [Key]
        """)
        configs = [row_to_dict(cursor, r) for r in cursor.fetchall()]

    return render_template("config.html", configs=configs)


# =========================================
# Task 2.4 – Biometric Database Management
# =========================================

@app.route("/admin/biometric-database", methods=["GET"])
@admin_required
def admin_biometric_database():
    """Biometric database dashboard with personnel records and verification metrics"""
    return render_template("biometric_database.html")





# =========================================
# Task 2.5 – System Logs & Audit Trail
# =========================================

@app.route("/admin/system_logs", methods=["GET"])
@admin_required
def admin_system_logs():
    """System audit logs page for monitoring and diagnostics"""
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT TOP 1000 
                s.SessionId, u.UID, u.[Name], 
                s.Action, s.Details,
                ISNULL(l.LineName, '-') AS LineName,
                ISNULL(m.MachineName, '-') AS MachineName,
                s.StartTime, s.EndTime
            FROM dbo.UserSessions s
            LEFT JOIN dbo.Users u ON s.UserId = u.UserId
            LEFT JOIN dbo.Lines l ON s.LineId = l.LineId
            LEFT JOIN dbo.Machines m ON s.MachineId = m.MachineId
            ORDER BY s.StartTime DESC
        """)
        logs = [row_to_dict(cursor, r) for r in cursor.fetchall()]
    
    return render_template("system_logs.html", logs=logs)


@app.route("/admin/system_logs/export", methods=["GET"])
@admin_required
def admin_system_logs_export():
    """Export system logs as CSV"""
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT 
                s.SessionId, u.UID, u.[Name], 
                s.Action, s.Details,
                l.LineName, m.MachineName,
                s.StartTime, s.EndTime
            FROM dbo.UserSessions s
            LEFT JOIN dbo.Users u ON s.UserId = u.UserId
            LEFT JOIN dbo.Lines l ON s.LineId = l.LineId
            LEFT JOIN dbo.Machines m ON s.MachineId = m.MachineId
            ORDER BY s.StartTime DESC
        """)
        logs = cursor.fetchall()
    
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['SessionId', 'UID', 'Name', 'Action', 'Details', 'Line', 'Machine', 'StartTime', 'EndTime'])
    
    for row in logs:
        writer.writerow(row)
    
    output.seek(0)
    return output.getvalue(), 200, {
        'Content-Disposition': 'attachment; filename=system_logs.csv',
        'Content-Type': 'text/csv'
    }


# =========================================
# Task 2.6 – AJAX / API Endpoints
# =========================================

@app.route("/api/users/list", methods=["GET"])
@admin_required
def api_users_list():
    """Return all active users as JSON (for AJAX/autocomplete)"""
    search_term = request.args.get("q", "").strip()
    
    with get_cursor(commit=False) as cursor:
        if search_term:
            cursor.execute("""
                SELECT UserId, UID, [Name], Authority
                FROM dbo.Users
                WHERE IsActive = 1 
                  AND (UID LIKE ? OR [Name] LIKE ? OR Username LIKE ?)
                ORDER BY [Name]
            """, (f'%{search_term}%', f'%{search_term}%', f'%{search_term}%'))
        else:
            cursor.execute("""
                SELECT UserId, UID, [Name], Authority
                FROM dbo.Users
                WHERE IsActive = 1
                ORDER BY [Name]
            """)
        
        users = [row_to_dict(cursor, r) for r in cursor.fetchall()]
    
    return jsonify(users)


@app.route("/api/lines/list", methods=["GET"])
@admin_required
def api_lines_list():
    """Return all active lines as JSON"""
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT LineId, LineCode, LineName
            FROM dbo.Lines
            WHERE IsActive = 1
            ORDER BY LineName
        """)
        lines = [row_to_dict(cursor, r) for r in cursor.fetchall()]
    
    return jsonify(lines)





@app.route("/api/config/get/<key>", methods=["GET"])
@admin_required
def api_config_get(key):
    """Fetch a single config value"""
    with get_cursor(commit=False) as cursor:
        cursor.execute("""
            SELECT ConfigId, [Key], [Value], IsSensitive
            FROM dbo.ApplicationConfig
            WHERE [Key] = ?
        """, (key,))
        row = cursor.fetchone()
        
        if not row:
            return jsonify({"error": "Config key not found"}), 404
        
        config = row_to_dict(cursor, row)
        
        # Hide sensitive values in response
        if config.get('IsSensitive'):
            config['Value'] = '***SENSITIVE***'
        
        return jsonify(config)


@app.route("/api/database/status", methods=["GET"])
@admin_required
def api_database_status():
    """Health check endpoint – returns database connection status"""
    try:
        with get_cursor(commit=False) as cursor:
            cursor.execute("SELECT COUNT(*) FROM dbo.Users")
            user_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM dbo.Lines")
            line_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM dbo.Machines")
            machine_count = cursor.fetchone()[0]
    
        return jsonify({
            "status": "connected",
            "users": user_count,
            "lines": line_count,
            "machines": machine_count,
            "timestamp": __import__('datetime').datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({
            "status": "error",
            "error": str(e),
            "timestamp": __import__('datetime').datetime.now().isoformat()
        }), 500


@app.route("/api/session/log", methods=["POST"])
@admin_required
def api_session_log():
    """Log a user session/action to the audit trail"""
    data = request.get_json() or {}
    action = data.get('action', '').strip()
    details = data.get('details', '').strip() or None
    line_id = data.get('lineId') or None
    machine_id = data.get('machineId') or None
    
    if not action:
        return jsonify({"error": "Action is required"}), 400
    
    try:
        with get_cursor() as cursor:
            cursor.execute("""
                INSERT INTO dbo.UserSessions 
                (UserId, Action, Details, LineId, MachineId, StartTime)
                VALUES (?, ?, ?, ?, ?, SYSDATETIME())
            """, (session.get('user_id'), action, details, line_id, machine_id))
        
        return jsonify({"success": True, "message": "Session logged"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/user/current", methods=["GET"])
@login_required
def api_user_current():
    """Return current logged-in user info"""
    return jsonify({
        "user_id": session.get("user_id"),
        "username": session.get("username"),
        "authority": session.get("authority")
    })


# =========================================
# Error Handlers
# =========================================

@app.errorhandler(404)
def not_found_error(error):
    return render_template("404.html"), 404


@app.errorhandler(500)
def internal_error(error):
    return render_template("500.html"), 500


@app.errorhandler(403)
def forbidden_error(error):
    return render_template("403.html"), 403


# =========================================
# Main
# =========================================

if __name__ == "__main__":
    # Run admin UI on port 5000 (change as needed)
    app.run(host="0.0.0.0", port=5000, debug=True)