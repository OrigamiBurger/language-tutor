"""Root URLconf (decision 3): every backend route lives under /api/.

6a additions (decisions 2/3/4): the prod-only static/media serving patterns
(composed from prod.py behind SERVE_STATIC_MEDIA — dev/test never import the
prod settings module, whose enforcement would raise) and the SPA catch-all
mounted last. /api/ keeps precedence (0b): only non-/api/, non-/static/,
non-/media/ paths reach spa_index.
"""

from django.conf import settings
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView

from core.views import spa_index

urlpatterns = [
    # OpenAPI stub (decision 9) — must precede the core include so the
    # catch-all 404 inside it does not swallow it.
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    # Slice 1b: the session/message API — must precede the core include so
    # its routes win over the catch-all.
    path("api/", include("sessions.urls")),
    # Slice 0e: the settings `model` group + model-connection endpoints —
    # same precedence rule as 1b.
    path("api/", include("settings.urls")),
    # Slice 2b: the book library API — same precedence rule as 1b/0e.
    path("api/", include("books.urls")),
    # Slice 0f's demo endpoint (POST /api/llm/stream) is retired by 1c —
    # the chat UI consumes 1b's session endpoints instead.
    # App routes + the enveloped catch-all 404.
    path("api/", include("core.urls")),
]

if getattr(settings, "SERVE_STATIC_MEDIA", False):
    from config.settings.prod import SERVING_URLPATTERNS

    urlpatterns += SERVING_URLPATTERNS

# SPA catch-all last (6a decision 2): index.html for every remaining path.
urlpatterns += [re_path(r"^(?!api/|static/|media/).*$", spa_index, name="spa-index")]
