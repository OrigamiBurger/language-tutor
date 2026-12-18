"""Envelope 500 for unhandled exceptions (decision 15; T-0b-4).

DRF's EXCEPTION_HANDLER covers APIExceptions inside DRF views; anything else
(a bug in a view, a DB error outside the handler) must still leave /api/ with
the envelope — never a traceback, path, or secret, even with DEBUG=True (the
envelope wins over Django's technical 500). Detail goes to the server log
only; request bodies, header values, and settings content are never logged.
"""

import logging

from django.http import JsonResponse

from .envelope import error_payload

logger = logging.getLogger(__name__)


class EnvelopeErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        logger.exception("Unhandled exception on %s %s", request.method, request.path)
        return JsonResponse(error_payload("internal"), status=500)
