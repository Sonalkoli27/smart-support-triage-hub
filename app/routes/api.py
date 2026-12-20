import logging
import re
from uuid import UUID

from flask import Blueprint, current_app, jsonify, request

from app.services.ai_service import DEFAULT_GEMINI_MODEL, triage_inquiry
from app.services.database import (
    DatabaseError,
    create_inquiry,
    get_inquiry,
    get_inquiries,
    ping_database,
    update_inquiry_status,
)

api = Blueprint("api", __name__, url_prefix="/api")
logger = logging.getLogger(__name__)

STATUSES = {"New", "Reviewed", "Resolved"}


def error_response(message, status):
    return jsonify({"success": False, "error": message}), status


def _validated_inquiry(payload):
    if not isinstance(payload, dict):
        return None, "A JSON object is required."

    name = payload.get("name")
    email = payload.get("email", "") or ""
    phone = payload.get("phone", "") or ""
    message = payload.get("message")
    if not all(isinstance(value, str) for value in (name, email, phone, message)):
        return None, "Name, email, phone, and message must be text."

    name, email, phone, message = (
        name.strip(),
        email.strip(),
        phone.strip(),
        message.strip(),
    )
    if len(name) < 2 or len(name) > 120 or not re.fullmatch(
        r"[^\W\d_]+(?:[ '\-.][^\W\d_]+)*\.?", name, flags=re.UNICODE
    ):
        return None, "Enter a name using letters, spaces, apostrophes, or hyphens (2–120 characters)."
    if not email and not phone:
        return None, "Provide at least an email address or phone number."
    if len(email) > 254 or (
        email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    ):
        return None, "Enter a valid email address."
    if phone:
        digit_count = sum(character in "0123456789" for character in phone)
        valid_phone_chars = all(character in "0123456789 +().-" for character in phone)
        if (
            len(phone) > 40
            or not valid_phone_chars
            or not 7 <= digit_count <= 15
            or phone.count("+") > 1
            or ("+" in phone and not phone.startswith("+"))
        ):
            return None, "Enter a valid phone number with 7–15 digits."
    if len(message) < 5 or len(message) > 5000:
        return None, "Message must be between 5 and 5,000 characters."
    return {"name": name, "email": email or None, "phone": phone or None, "message": message}, None


@api.get("/health")
def health():
    try:
        ping_database(current_app.config.get("DATABASE_URL"))
    except DatabaseError:
        logger.error("Database health check failed")
        return jsonify({"success": False, "status": "unavailable"}), 503
    return jsonify({"success": True, "status": "ok"})


@api.post("/inquiries")
def submit_inquiry():
    inquiry, validation_error = _validated_inquiry(request.get_json(silent=True))
    if validation_error:
        return error_response(validation_error, 400)

    triage = triage_inquiry(
        inquiry["message"],
        current_app.config.get("GEMINI_API_KEY"),
        current_app.config.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
        groq_api_key=current_app.config.get("GROQ_API_KEY"),
        groq_model=current_app.config.get("GROQ_MODEL"),
    )
    try:
        saved = create_inquiry(current_app.config.get("DATABASE_URL"), inquiry, triage)
    except DatabaseError:
        logger.error("Unable to save submitted inquiry")
        return error_response(
            "The database is unavailable. Check DATABASE_URL and confirm schema.sql was applied.",
            503,
        )

    logger.info(
        "Inquiry saved (id=%s, category=%s, urgency=%s)",
        saved["id"],
        saved["category"],
        saved["urgency"],
    )
    return jsonify({"success": True, "data": saved}), 201


@api.get("/inquiries")
def list_inquiries():
    filters = {
        key: request.args.get(key, "").strip()
        for key in ("status", "category", "urgency", "search")
    }
    if filters["status"] and filters["status"] not in STATUSES:
        return error_response("Invalid status filter.", 400)
    try:
        inquiries = get_inquiries(current_app.config.get("DATABASE_URL"), filters)
    except DatabaseError:
        logger.error("Unable to fetch inquiries")
        return error_response("Inquiries are temporarily unavailable.", 503)
    return jsonify({"success": True, "data": inquiries})


@api.get("/inquiries/<inquiry_id>")
def inquiry_details(inquiry_id):
    try:
        parsed_id = str(UUID(inquiry_id))
    except (ValueError, AttributeError):
        return error_response("Invalid inquiry ID.", 400)
    try:
        inquiry = get_inquiry(current_app.config.get("DATABASE_URL"), parsed_id)
    except DatabaseError:
        logger.error("Unable to fetch inquiry")
        return error_response("Inquiry is temporarily unavailable.", 503)
    if inquiry is None:
        return error_response("Inquiry not found.", 404)
    return jsonify({"success": True, "data": inquiry})


@api.patch("/inquiries/<inquiry_id>")
def change_inquiry_status(inquiry_id):
    try:
        parsed_id = str(UUID(inquiry_id))
    except (ValueError, AttributeError):
        return error_response("Invalid inquiry ID.", 400)

    payload = request.get_json(silent=True)
    status = payload.get("status") if isinstance(payload, dict) else None
    if not isinstance(status, str) or status not in STATUSES:
        return error_response("Status must be New, Reviewed, or Resolved.", 400)

    try:
        inquiry = update_inquiry_status(
            current_app.config.get("DATABASE_URL"), parsed_id, status
        )
    except DatabaseError:
        logger.error("Unable to update inquiry status")
        return error_response("Inquiry status could not be updated.", 503)
    if inquiry is None:
        return error_response("Inquiry not found.", 404)
    return jsonify({"success": True, "data": inquiry})
