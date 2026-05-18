"""
biometric_service.py  –  Bio automatic identification service
==================================================================
Uses Verification.py for fingerprint capture and comparison
Uses db_connection.py to load templates from dbo.Users
Implements iMES protocol for device communication

Run in parallel with admin_app.py:
    python biometric_service.py
"""

# Load environment variables from .env file (if present)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, use system environment variables

import time
import socket
import re
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional

import pyodbc

from Script import Verification as verifier
from Script.db_connection import get_cursor

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    handlers=[
        logging.FileHandler('biometric_service.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ============================================================================
# Configuration (from environment or hardcoded defaults)
# ============================================================================
import os

HOST    = os.getenv("IMES_HOST", "192.168.1.25")
PORT    = int(os.getenv("IMES_PORT", 62200))
TIMEOUT = int(os.getenv("IMES_TIMEOUT", 3))

SESSION_ID = int(os.getenv("IMES_SESSION_ID", 177122))
DEVICE_NO  = int(os.getenv("IMES_DEVICE_NO", 3))

AUTH_TYPE_FINGERPRINT = 1

# Authority → OperationMode (per iMES protocol)
AUTHORITY_MODE = {
    "Operator": 1,
    "Engineer": 2,
    "Service":  3,
    "Admin":    3,
}

# Template caching (avoid reloading on every identification)
_TEMPLATE_CACHE = None
_CACHE_TIMESTAMP = None
CACHE_TTL_SECONDS = 300  # Refresh cache every 5 minutes


# ============================================================================
# iMES PROTOCOL IMPLEMENTATION
# ============================================================================

def format_message(xml_data: str) -> bytes:
    """Format XML data with iMES protocol framing."""
    SOH, STX, ETX = b'\x01', b'\x02', b'\x03'
    length_str = f"{len(xml_data):08d}".encode("ascii")
    return SOH + length_str + STX + xml_data.encode('utf-8') + ETX


def parse_message(data: bytes) -> str | None:
    """Parse iMES protocol message from received bytes."""
    try:
        if not data.startswith(b"\x01") or not data.endswith(b"\x03"):
            return None
        xml_bytes = data[10:-1]
        message_string = xml_bytes.decode("utf-8", errors="ignore").strip()
        if message_string == "PING_REQ":
            return "PING_REQ"
        match = re.search(r"<\?xml.*?</iMES_UIF>", message_string, re.DOTALL)
        return match.group(0) if match else None
    except Exception as e:
        logger.error(f"iMES parse error: {e}")
        return None


def build_notify_xml(result: int, uid: str, op_mode: int) -> str:
    """Build iMES NotifyAU XML response."""
    now      = datetime.now()
    clock    = now.strftime("%Y%m%d%H%M%S") + f"{now.microsecond // 1000:03d}"
    date_str = now.strftime("%Y-%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<iMES_UIF>\n'
        f'  <NotifyAU clock="{clock}" SessionID="{SESSION_ID}">\n'
        f'    <DeviceNo>{DEVICE_NO}</DeviceNo>\n'
        f'    <Result>{result}</Result>\n'
        f'    <OperationMode>{op_mode}</OperationMode>\n'
        f'    <AuthenticationType>{AUTH_TYPE_FINGERPRINT}</AuthenticationType>\n'
        f'    <Date>{date_str}</Date>\n'
        f'  </NotifyAU>\n'
        f'</iMES_UIF>'
    )


def send_notify(result: int, uid: str = "", authority: str = "Operator") -> bool:
    """Send iMES NotifyAU message to device."""
    op_mode = AUTHORITY_MODE.get(authority, 1)
    xml     = build_notify_xml(result, uid, op_mode)
    packet  = format_message(xml)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(TIMEOUT)
            s.connect((HOST, PORT))
            s.sendall(packet)
            try:
                data     = s.recv(4096)
                response = parse_message(data)
                logger.info(f"iMES response: {response}")
                return True
            except socket.timeout:
                logger.warning("iMES timeout — no response")
                return False
    except Exception as e:
        logger.error(f"iMES connection error: {e}")
        return False


# ============================================================================
# DATABASE OPERATIONS
# ============================================================================

def load_all_templates() -> List[Dict]:
    """
    Load all active users with fingerprint templates from database.
    Uses caching to avoid constant database queries.
    """
    global _TEMPLATE_CACHE, _CACHE_TIMESTAMP
    
    # Check if cache is still valid
    if _TEMPLATE_CACHE is not None and _CACHE_TIMESTAMP is not None:
        if time.time() - _CACHE_TIMESTAMP < CACHE_TTL_SECONDS:
            return _TEMPLATE_CACHE
    
    users = []
    try:
        with get_cursor(commit=False) as cursor:
            cursor.execute("""
                SELECT UID, [Name], Authority, FingerprintTemplate
                FROM dbo.Users
                WHERE IsActive = 1
                  AND FingerprintTemplate IS NOT NULL
            """)
            for uid, name, authority, tpl in cursor.fetchall():
                if tpl:
                    users.append({
                        "uid":       uid,
                        "name":      name,
                        "authority": authority,
                        "template":  bytes(tpl),
                    })
        
        logger.info(f"Loaded {len(users)} templates from database")
        _TEMPLATE_CACHE = users
        _CACHE_TIMESTAMP = time.time()
    except Exception as e:
        logger.error(f"Database error loading templates: {e}")
    
    return users


def clear_template_cache():
    """Force cache refresh on next load."""
    global _TEMPLATE_CACHE, _CACHE_TIMESTAMP
    _TEMPLATE_CACHE = None
    _CACHE_TIMESTAMP = None


# ============================================================================
# IDENTIFICATION
# ============================================================================

def identify_once(users: List[Dict]) -> Optional[Dict]:
    """
    Capture one fingerprint scan and compare against all templates.
    Returns matching user dict or None.
    """
    logger.info("Waiting for fingerprint on scanner...")
    try:
        buf, w, h = verifier.capture_image()
        logger.info(f"Captured image: {w}x{h}")
    except Exception as e:
        logger.error(f"Capture failed: {e}")
        return None

    for user in users:
        try:
            if verifier.verify_template(buf, w, h, user["template"]):
                logger.info(f"Match found: UID={user['uid']}, Name={user['name']}")
                return user
        except Exception as e:
            logger.error(f"Verification error for {user['uid']}: {e}")
    
    logger.info("No match found")
    return None


# ============================================================================
# MAIN SERVICE LOOP
# ============================================================================

def run():
    """Main biometric service loop."""
    logger.info("Bio biometric identification service started")
    logger.info(f"iMES target: {HOST}:{PORT}, Session={SESSION_ID}, Device={DEVICE_NO}")

    try:
        while True:
            users = load_all_templates()

            if not users:
                logger.warning("No enrolled users found. Retrying in 5s...")
                time.sleep(5)
                continue

            logger.info(f"{len(users)} user(s) ready for identification")

            match = identify_once(users)

            if match:
                logger.info(
                    f"MATCH: UID={match['uid']}, "
                    f"Name={match['name']}, Authority={match['authority']}"
                )
                send_notify(result=1, uid=match["uid"], authority=match["authority"])
                logger.info("Access GRANTED")
            else:
                send_notify(result=0)
                logger.info("Access DENIED")

            time.sleep(1)

    except KeyboardInterrupt:
        logger.info("Service interrupted by user")
    except Exception as e:
        logger.critical(f"Unexpected error in main loop: {e}", exc_info=True)
    finally:
        logger.info("Shutting down biometric service")
        try:
            verifier.close()
            logger.info("Scanner closed successfully")
        except Exception as e:
            logger.error(f"Error closing scanner: {e}")


if __name__ == "__main__":
    run()