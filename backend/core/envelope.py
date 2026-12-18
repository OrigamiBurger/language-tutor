"""The shared JSON error envelope (0b contract, registry 2026-12-13).

Every /api/ response that is not a success carries:

    { "error": { "code": "<code>", "message": "<human-readable>", "details": {} } }

Closed code set — extend only via a design doc + registry entry:
validation, not_found, method_not_allowed, conflict, db_unavailable,
storage_full, internal. The model_* namespace (model_unreachable,
model_timeout, model_error; + model_not_configured per 0c) is reserved for
the LLM client — 0b never emits it.
"""

from django.http import JsonResponse

CLOSED_CODES = frozenset(
    {
        "validation",
        "not_found",
        "method_not_allowed",
        "conflict",
        "db_unavailable",
        "storage_full",
        "internal",
    }
)

MESSAGES = {
    "validation": "The request failed validation.",
    "not_found": "Not found.",
    "method_not_allowed": "Method not allowed.",
    "conflict": "State conflict.",
    "db_unavailable": (
        "Database is not reachable. Your data may be intact — see recovery guidance."
    ),
    "storage_full": "Storage is full or the media directory is unwritable.",
    "internal": "Internal server error.",
}


def error_payload(code, message=None, details=None):
    return {
        "error": {
            "code": code,
            "message": (message if message is not None else MESSAGES.get(code, "Request failed.")),
            "details": details if details is not None else {},
        }
    }


def error_response(code, status_code, message=None, details=None):
    return JsonResponse(error_payload(code, message, details), status=status_code)
