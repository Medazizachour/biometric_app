import ctypes
import time
import os
from PIL import Image
import numpy as np
import cv2

# ─── DLL paths ────────────────────────────────────────────────────────────────
_BASE = os.path.dirname(os.path.abspath(__file__))
SCAN_DLL = os.getenv('FTR_SCAN_DLL', os.path.join(_BASE, 'dll', 'ftrScanAPI.dll'))
ANSI_DLL = os.getenv('FTR_ANSI_DLL', os.path.join(_BASE, 'dll', 'ftrAnsiSdk.dll'))
SAVE_FOLDER = os.getenv('FTR_SAVE_FOLDER', os.path.join(_BASE, 'DataBase'))
os.makedirs(SAVE_FOLDER, exist_ok=True)

# ─── Constants ────────────────────────────────────────────────────────────────
IMG_WIDTH        = 320
IMG_HEIGHT       = 480
NUM_SCANS_ENROLL = 10
NUM_SCANS_VERIFY = 1
MATCH_THRESHOLD  = 15

# ─── Load DLLs (once, at module level) ───────────────────────────────────────
try:
    scan = ctypes.windll.LoadLibrary(SCAN_DLL)
    ansi = ctypes.windll.LoadLibrary(ANSI_DLL)
except OSError as e:
    raise SystemExit(f"[ScannerHF] Failed to load DLLs: {e}")

# ─── Function prototypes ──────────────────────────────────────────────────────
OpenDevice           = scan.ftrScanOpenDevice
OpenDevice.restype   = ctypes.c_int

CloseDevice          = scan.ftrScanCloseDevice
CloseDevice.restype  = None
CloseDevice.argtypes = [ctypes.c_int]

CaptureImage          = ansi.ftrAnsiSdkCaptureImage
CaptureImage.restype  = ctypes.c_int
CaptureImage.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]

# ─── Open device ─────────────────────────────────────────────────────────────
device = OpenDevice()
if device == 0:
    raise SystemExit("[ScannerHF] Scanner not found — check USB connection.")
print("[ScannerHF] Scanner ready.")


# ─────────────────────────────────────────────────────────────────────────────
# capture_finger()  →  raw ctypes buffer  (IMG_WIDTH × IMG_HEIGHT bytes)
# ─────────────────────────────────────────────────────────────────────────────
def capture_finger() -> ctypes.Array:
    """Block until a finger is placed and return the raw grayscale buffer."""
    buf = (ctypes.c_ubyte * (IMG_WIDTH * IMG_HEIGHT))()
    print("Place finger on scanner…", end=' ', flush=True)
    while True:
        ret = CaptureImage(device, buf)
        if ret != 0:
            print("captured.")
            return buf
        time.sleep(0.1)


# ─────────────────────────────────────────────────────────────────────────────
# enroll_user()  →  saves NUM_SCANS_ENROLL images to DataBase/<username>/
# ─────────────────────────────────────────────────────────────────────────────
def enroll_user(username: str, duration: int = 20, min_diff: int = 1500):
    """Capture multiple scans and save them as JPEG files for later matching."""
    user_folder = os.path.join(SAVE_FOLDER, username)
    os.makedirs(user_folder, exist_ok=True)

    scan_count = 0
    last_img   = None
    deadline   = time.time() + duration

    print(f"Enrolling '{username}' — need {NUM_SCANS_ENROLL} scans within {duration}s.")

    while scan_count < NUM_SCANS_ENROLL and time.time() < deadline:
        img_buf   = capture_finger()
        img_array = np.ctypeslib.as_array(img_buf).reshape((IMG_HEIGHT, IMG_WIDTH))

        # Skip if too similar to previous scan
        if last_img is not None:
            diff = np.sum(np.abs(img_array.astype(int) - last_img.astype(int)))
            if diff < min_diff:
                print("Too similar to previous scan — lift and replace finger.")
                time.sleep(0.3)
                continue

        scan_count += 1
        img      = Image.fromarray(img_array.astype('uint8'), 'L')
        img_path = os.path.join(user_folder, f"{username}_{scan_count}.jpg")
        img.save(img_path)
        last_img = img_array
        print(f"  Scan {scan_count}/{NUM_SCANS_ENROLL} saved → {img_path}")
        time.sleep(0.1)

    print(f"\nEnrollment done — {scan_count} scans saved for '{username}'.\n")


# ─────────────────────────────────────────────────────────────────────────────
# load_image()  →  numpy array from file path
# ─────────────────────────────────────────────────────────────────────────────
def load_image(path: str) -> np.ndarray:
    return np.array(
        Image.open(path).convert("L").resize((IMG_WIDTH, IMG_HEIGHT)),
        dtype=np.uint8,
    )


# ─────────────────────────────────────────────────────────────────────────────
# match_fingerprints()  →  bool
# ─────────────────────────────────────────────────────────────────────────────
def match_fingerprints(img1: np.ndarray, img2: np.ndarray) -> bool:
    orb = cv2.ORB_create(500)
    kp1, des1 = orb.detectAndCompute(img1, None)
    kp2, des2 = orb.detectAndCompute(img2, None)

    if des1 is None or des2 is None:
        return False

    bf      = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = bf.match(des1, des2)
    good    = [m for m in matches if m.distance < 50]
    print(f"  Matches: {len(good)}")
    return len(good) >= MATCH_THRESHOLD


# ─────────────────────────────────────────────────────────────────────────────
# verify_user()  →  username str  or  None
# ─────────────────────────────────────────────────────────────────────────────
def verify_user() -> str | None:
    """Capture one scan and compare against all enrolled users."""
    print(f"Verification: capturing {NUM_SCANS_VERIFY} scan(s).")
    scans = []
    for i in range(NUM_SCANS_VERIFY):
        print(f"  Scan {i+1}/{NUM_SCANS_VERIFY}")
        img_buf   = capture_finger()
        img_array = np.ctypeslib.as_array(img_buf).reshape((IMG_HEIGHT, IMG_WIDTH)).astype(np.uint8)
        scans.append(img_array)
        time.sleep(0.3)

    for username in os.listdir(SAVE_FOLDER):
        user_folder = os.path.join(SAVE_FOLDER, username)
        if not os.path.isdir(user_folder):
            continue

        user_images = [
            load_image(os.path.join(user_folder, f))
            for f in os.listdir(user_folder)
            if f.endswith(".jpg")
        ]

        for scan_img in scans:
            if any(match_fingerprints(scan_img, saved) for saved in user_images):
                print(f"[MATCH] User identified: {username}\n")
                return username

    print("[NO MATCH] Fingerprint not recognised.\n")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# capture_image()  →  (buf, width, height)   ← used by admin_app.py
# ─────────────────────────────────────────────────────────────────────────────
def capture_image():
    """Thin wrapper used by admin_app.py routes."""
    buf = capture_finger()
    return buf, IMG_WIDTH, IMG_HEIGHT


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry-point
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    DURATION = 20
    try:
        while True:
            action = input("Enter  E=Enroll  V=Verify  Q=Quit : ").strip().upper()
            if action == 'Q':
                break
            elif action == 'E':
                username = input("Username to enroll: ").strip()
                if username:
                    enroll_user(username, duration=DURATION, min_diff=1500)
                else:
                    print("Username cannot be empty!\n")
            elif action == 'V':
                verify_user()
            else:
                print("Invalid choice.\n")
    finally:
        CloseDevice(device)
        print("Scanner closed.")