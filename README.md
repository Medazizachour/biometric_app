# 🧬 Bio Authentication

**Bio Authentication** is a web-based biometric authentication system designed for industrial production environments. It provides secure, role-based access control using fingerprint identification and communicates user authority to external systems (MES) via TCP socket messages.

---

## 🚀 Features

| Feature | Description |
|---|---|
| **Role-based login** | Operator / Engineer / Service (Admin) |
| **Fingerprint enrolment** | Base64 fingerprint templates stored in SQL Server |
| **User management** | Add, deactivate, update fingerprint via web UI |
| **Production lines** | Create and manage production lines |
| **Machines** | Add machines and assign them to lines |
| **App configuration** | Key-value config store with sensitive-value masking |
| **MES messaging** | Sends XML authority messages over TCP socket |
| **Modern admin UI** | Dark-mode, glassmorphism, live search, responsive |

---

## 🧱 Architecture

```
[ Browser ]
    │
    ▼
[ Flask Admin App (admin_app.py) ]  ──►  [ SQL Server ]
    │
    ▼
[ svr.py — TCP Socket Client ]  ──►  [ MES device on port 62200 ]
```

### Key components

| File | Purpose |
|---|---|
| `admin_app.py` | Flask app — all admin routes & business logic |
| `svr.py` | Interactive CLI TCP client to send auth messages to LNB |
| `Script/db_connection.py` | `get_cursor()` context manager for SQL Server via pyodbc |
| `Script/CreateDatabase.py` | One-time DB + table + index setup script |
| `Script/biometric_auth_svr.py` | Biometric authentication server helper |
| `ScannerHF.py` | Fingerprint scanner interface |
| `templates/` | Jinja2 HTML templates |
| `static/css/` | Per-page CSS (style.css + page-specific files) |
| `static/js/` | Per-page JS (main.js + page-specific files) |

---

## 🛠 Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+ / Flask |
| Database | Microsoft SQL Server 2019+ (via pyodbc) |
| Frontend | Vanilla HTML5 / CSS3 / JavaScript (ES2020) |
| Fonts | Inter (Google Fonts) |
| Auth | Werkzeug `generate_password_hash` / `check_password_hash` |
| Biometrics | Fingerprint SDK / DLL (stored as VARBINARY in SQL Server) |
| Messaging | TCP Socket (LNB XML protocol) |

---

## 📂 Project Structure

```
bioauthentification/
│
├── admin_app.py              ← Flask admin application
├── svr.py                    ← LNB socket client CLI
├── ScannerHF.py              ← Fingerprint scanner interface
├── .env.example              ← Environment variable template
│
├── Script/
│   ├── CreateDatabase.py     ← DB + tables + indexes setup
│   ├── db_connection.py      ← SQL Server connection helper
│   ├── biometric_auth_svr.py ← Biometric auth server
│   ├── Verification.py       ← Fingerprint verification
│   ├── Diagnostic.py         ← Connection diagnostics
│   └── ...
│
├── templates/
│   ├── base.html             ← Base layout (nav, flash, blocks)
│   ├── login.html            ← Login page
│   ├── admin_home.html       ← Dashboard
│   ├── users.html            ← User list
│   ├── user_form.html        ← Create user form
│   ├── lines.html            ← Production lines
│   ├── machines.html         ← Machines management
│   └── config.html           ← System configuration
│
└── static/
    ├── css/
    │   ├── style.css         ← Global design system
    │   ├── login.css
    │   ├── home.css
    │   ├── users.css
    │   ├── lines.css
    │   ├── machines.css
    │   └── config.css
    └── js/
        ├── main.js           ← Global JS (flash, confirm, nav)
        ├── login.js          ← Password toggle, caps-lock, shake
        ├── home.js           ← Staggered card animation, greeting
        ├── users.js          ← Live search, Base64 FP validation
        ├── lines.js          ← Live search, auto-uppercase
        ├── machines.js       ← Live search, assign confirmation
        └── config.js         ← Reveal sensitive values, char count
```

---

## ⚙️ Prerequisites

- **Python 3.10+**
- **Microsoft ODBC Driver 17 for SQL Server**  
  Download: https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server
- **SQL Server 2019+** (Express edition is fine for development)

---

## ▶️ Setup & Run

### 1 — Clone

```bash
git clone https://github.com/Medazizachour/biometric_app.git
cd bio_authentification
```

### 2 — Install dependencies

```bash
pip install flask werkzeug pyodbc
```

### 3 — Configure environment

```bash
copy .env.example .env      # Windows
# edit .env with your SQL Server credentials and Flask secret key
```

Update `Script/db_connection.py` values or set environment variables:

| Variable | Default | Description |
|---|---|---|
| `DB_SERVER` | `192.168.1.25` | SQL Server IP / hostname |
  | `DB_NAME` | `Database` | Target database name |
| `DB_USER` | `sa` | SQL login |
| `DB_PASSWORD` | *(set in .env)* | SQL password |

### 4 — Create the database

```bash
python Script/CreateDatabase.py
```

This will interactively ask for your SQL Server credentials and create:
- Database `PanaBioDB` (or your chosen name)
- Tables: `dbo.Users`, `dbo.Lines`, `dbo.Machines`, `dbo.UserSessions`, `dbo.ApplicationConfig`
- Indexes on foreign keys and frequently queried columns
- Default `ApplicationConfig` seed rows

### 5 — Create the first admin user

Connect to SQL Server and run:

```sql
-- Werkzeug password hash for "admin123" (change the password!)
-- Generate your own with: python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('your_password'))"
INSERT INTO dbo.Users (UID, [Name], Authority, Username, PasswordHash)
VALUES ('0001', 'System Administrator', 'Service', 'admin',
        'pbkdf2:sha256:...<paste hash here>...');
```

> ⚠️ Only users with `Authority = 'Service'` can access the admin panel.

### 6 — Run the admin panel

```bash
python admin_app.py
```

Open **http://localhost:5000** in your browser.

---

## 🔐 User Roles

| Role | Description | Admin Panel |
|---|---|---|
| `Operator` | Can authenticate at machines | ❌ No |
| `Engineer` | Can authenticate at machines | ❌ No |
| `Service` | Full admin access | ✅ Yes |

---


Messages are framed with `SOH + 8-digit-length + STX + XML + ETX`.

---

## 🧪 Quick diagnostics

```bash
# Test DB connection
python Script/Diagnostic.py

# List available functions / DB objects
python Script/ListFunctions.py
```

---

## 📜 License

This project is proprietary and for internal use only.  
© Manufacturing — Industrial IT / Automation Team.

