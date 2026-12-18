"""DRF exception handler → the shared envelope (0b contract).

Covers every APIException DRF raises (400 validation, 404 not_found,
405 method_not_allowed, ...). Non-DRF exceptions never reach here —
core.middleware.EnvelopeErrorMiddleware envelopes them as 500 internal
(decision 15: no traces/paths/secrets in any response, even DEBUG=True).

default_code pass-through (0c amendment, registry 2026-12-13): an
APIException carrying a code outside the 0b built-ins renders its own code
verbatim — that is how LLMError subclasses will emit their model_* codes.
"""

from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler

from .envelope import CLOSED_CODES, error_payload

# DRF built-in default_codes that must be remapped into the closed set.
_REMAP_BUILTIN = {
    "invalid": "validation",  # ValidationError
    "parse_error": "validation",  # ParseError (400)
    "error": "internal",  # bare APIException (500)
}

# Last-resort status → code map (only reached when default_code is unset).
_CODE_BY_STATUS = {
    400: "validation",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    500: "internal",
}


def _code_for(exc):
    default_code = getattr(exc, "default_code", None)
    if default_code in CLOSED_CODES:
        return default_code
    if default_code in _REMAP_BUILTIN:
        return _REMAP_BUILTIN[default_code]
    if default_code:
        return default_code  # custom code — pass through (0c amendment)
    return _CODE_BY_STATUS.get(exc.status_code, "internal")


def envelope_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None  # not an APIException — the envelope middleware handles it
    code = _code_for(exc)
    details = (
        exc.detail if isinstance(exc, ValidationError) and isinstance(exc.detail, dict) else {}
    )
    response.data = error_payload(code, details=details)
    return response
