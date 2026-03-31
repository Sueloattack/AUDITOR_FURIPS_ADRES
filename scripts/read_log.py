import os

def read_utf16(filepath):
    if not os.path.exists(filepath):
        return f"File {filepath} not found"
    try:
        with open(filepath, "r", encoding="utf-16-le", errors="replace") as f:
            return f.read(2000) # Read first 2000 chars
    except Exception as e:
        return f"Error: {e}"

log_path = r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\test_full_v3.log"
print(f"--- Content of {os.path.basename(log_path)} ---")
print(read_utf16(log_path))
