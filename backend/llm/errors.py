"""The typed model-error taxonomy (0c): decides 0b's reserved `model_*` codes.

DRF APIException subclasses — 0b's handler (core/exceptions.py) renders
APIExceptions as the shared envelope and passes a custom `default_code`
verbatim (0c amendment, registry 2026-12-13), so each subclass emits its
`model_*` code with the HTTP status below:

    ModelNotConfigured  model_not_configured  409  (the one new code)
    ModelUnreachable    model_unreachable     503
    ModelTimeout        model_timeout         504
    ModelError          model_error           502

`details` carries safe specifics only — never keys, bodies, or traces
(0b decision 15).
"""

from rest_framework.exceptions import APIException


class LLMError(APIException):
    """Base for every model error; subclasses override code + status."""

    status_code = 502
    default_code = "model_error"

    def __init__(self, detail=None, *, details=None):
        super().__init__(detail)
        self.details = details if details is not None else {}


class ModelNotConfigured(LLMError):
    """The settings `model` group is missing/incomplete; `details.field` names it."""

    status_code = 409
    default_code = "model_not_configured"


class ModelUnreachable(LLMError):
    """Connect refused / DNS / connect-timeout (after retries are exhausted)."""

    status_code = 503
    default_code = "model_unreachable"


class ModelTimeout(LLMError):
    """Idle/read timeout or total deadline — never auto-retried (decision 5)."""

    status_code = 504
    default_code = "model_timeout"


class ModelError(LLMError):
    """Upstream HTTP failure or a corrupt/failed stream."""

    status_code = 502
    default_code = "model_error"
