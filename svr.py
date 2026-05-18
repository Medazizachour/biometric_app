import socket
import re
from datetime import datetime
from typing import Optional

HOST = "192.168.1.25"
PORT = 62200
TIMEOUT = 3 


def format_message(xml_data: str) -> bytes:
    """Frame XML message with MES protocol header."""
    SOH, STX, ETX = b'\x01', b'\x02', b'\x03'
    length_str = f"{len(xml_data):08d}".encode("ascii")
    return SOH + length_str + STX + xml_data.encode('utf-8') + ETX


def parse_message(data: bytes) -> Optional[str]:
    """Extract valid XML message from MES framed message."""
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
        print(f"Error parsing message: {e}")
        return None


def ask_input(label: str) -> Optional[str]:
    """Ask user input, return None if user quits."""
    value = input(f"{label}: ").strip()
    if value.lower() == "q":
        return None
    return value


while True:
    print("\n--- Message information ---")

    device_no = ask_input("DeviceNo")
    if device_no is None:
        break
        
    result = ask_input("Result")
    if result is None:
        break

    operation_mode = ask_input("OperationMode")
    if operation_mode is None:
        break

    auth_type = ask_input("AuthenticationType")
    if auth_type is None:
        break

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<iMES_UIF>
  <NotifyAU clock="{datetime.now().strftime("%Y%m%d%H%M%S%f")[:-3]}" SessionID="177122">
    <DeviceNo>{device_no}</DeviceNo>
    <Result>{result}</Result>
    <OperationMode>{operation_mode}</OperationMode>
    <AuthenticationType>{auth_type}</AuthenticationType>
    <Date>{datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]}</Date>
  </NotifyAU>
</iMES_UIF>"""

    packet = format_message(xml)

    print("\nSending message...")
    print(parse_message(packet))

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(TIMEOUT)
            s.connect((HOST, PORT))
            s.sendall(packet)

            try:
                data = s.recv(4096)
                response = parse_message(data)
                print("\nReceived response:")
                print(response if response else "Invalid or empty response")

            except socket.timeout:
                print("\nServer not responding (timeout)")

    except Exception as e:
        print(f"\nConnection error: {e}")

print("\nBiometric client closed.")
