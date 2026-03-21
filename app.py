from flask import Flask, request, jsonify, render_template
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from datetime import datetime

app = Flask(__name__)

# ── Google Sheets Auth ──────────────────────────────────────────────────────
scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]
import os
import json
from oauth2client.service_account import ServiceAccountCredentials

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]

# 🔐 Load from Render environment
creds_json = os.environ.get("GOOGLE_CREDENTIALS")

if not creds_json:
    raise Exception("GOOGLE_CREDENTIALS not found")

creds_dict = json.loads(creds_json)
creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
client = gspread.authorize(creds)

SHEET_ID = "1qqnpIQPccfFX8BaC-yaaTaUfSpoLdOMh6gS748WsYts"
sheet    = client.open_by_key(SHEET_ID).sheet1

# ── Column order (A → I) ────────────────────────────────────────────────────
#   Name | Submitted | Email | Phone | Path | For Me | For Child | Vision | Blocker
HEADERS = ["Name", "Submitted", "Email", "Phone", "Path", "For Me", "For Child", "Vision", "Blocker"]

# ── Human-readable mappings ─────────────────────────────────────────────────
PATH_MAP = {
    "me":    "For Me",
    "child": "For My Child",
    "both":  "For Both of Us",
}
ME_MAP = {
    "working_for_others": "Working for others",
    "procrastinating":    "Procrastinating",
    "voice_silent":       "Voice is silent",
    "firefighting":       "Always firefighting",
}
CHILD_MAP = {
    "speak_confidently": "Speak confidently",
    "fear_of_mistakes":  "Fear of mistakes",
    "social_confidence": "Social confidence",
    "express_emotions":  "Express emotions",
}
BLOCK_MAP = {
    "no_plan":  "No Plan",
    "fear":     "Fear of the unknown",
    "no_tools": "No tools or guidance",
}

# ── Sheet helpers ───────────────────────────────────────────────────────────

def ensure_header_row():
    """
    Write the header row exactly once into row 1.
    Safe to call on every request — skips if already present.
    """
    first_cell = sheet.cell(1, 1).value
    if first_cell == HEADERS[0]:
        return  # already has header, nothing to do

    if first_cell:
        # Sheet has data but no header row — prepend one
        sheet.insert_row(HEADERS, index=1)
    else:
        # Completely blank sheet — just write row 1
        sheet.append_row(HEADERS, value_input_option="USER_ENTERED")


def is_duplicate(email: str, within_seconds: int = 30) -> bool:
    """
    Scan the Email column (col 3) bottom-up for the same address
    submitted within `within_seconds`. Guards against double-submits
    that slip past the frontend lock (network retries, back-button, etc.).
    """
    try:
        email_col     = sheet.col_values(3)   # col C — Email
        submitted_col = sheet.col_values(2)   # col B — Submitted

        for i in range(len(email_col) - 1, 0, -1):   # bottom-up, skip row 1 header
            if email_col[i] == email:
                try:
                    ts  = datetime.strptime(submitted_col[i].strip(), "%Y-%m-%d %H:%M")
                    age = (datetime.now() - ts).total_seconds()
                    if 0 <= age <= within_seconds:
                        return True
                except (ValueError, IndexError):
                    continue
    except Exception:
        pass   # never block a real submission due to a dedup-check error
    return False


def build_row(data: dict) -> list:
    """
    Map the JSON payload to a flat list aligned with HEADERS:
    [Name, Submitted, Email, Phone, Path, For Me, For Child, Vision, Blocker]
    """
    me_raw    = data.get("me", [])
    child_raw = data.get("child", [])

    return [
        data.get("name",  "").strip(),
        datetime.now().strftime("%Y-%m-%d %H:%M"),
        data.get("email", "").strip(),
        data.get("phone", "").strip(),
        PATH_MAP.get(data.get("path", ""), data.get("path", "").title()),
        ", ".join(ME_MAP.get(v, v) for v in me_raw)       if me_raw    else "—",
        ", ".join(CHILD_MAP.get(v, v) for v in child_raw) if child_raw else "—",
        data.get("vision", "").strip() or "—",
        BLOCK_MAP.get(data.get("block", ""), data.get("block", "")) or "—",
    ]


# ── Routes ──────────────────────────────────────────────────────────────────

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/submit", methods=["POST"])
def submit():
    try:
        data = request.get_json(force=True)

        if not data:
            return jsonify({"status": "error", "message": "No JSON body received."}), 400

        # Server-side validation
        required = ["name", "email", "phone", "path", "vision", "block"]
        missing  = [f for f in required if not str(data.get(f, "")).strip()]
        if missing:
            return jsonify({
                "status":  "error",
                "message": f"Missing required fields: {', '.join(missing)}"
            }), 422

        # Deduplication guard
        email = str(data.get("email", "")).strip()
        if is_duplicate(email, within_seconds=30):
            return jsonify({"status": "success"})   # first write already landed

        # Write to sheet
        ensure_header_row()
        sheet.append_row(build_row(data), value_input_option="USER_ENTERED")

        return jsonify({"status": "success"})

    except Exception as e:
        print(f"ERROR in /submit: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


# ── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True)