"""Settings resolution (0c decisions 10/11/17): the read contract for 0b's
AppSettings `model` group — 0e owns persistence/UI; this owns what the
client needs.

Stays synchronous (it reads the ORM via AppSettings.load()); async callers
offload with sync_to_async(..., thread_sensitive=True) (decision 17). The
async client itself never touches the ORM.
"""

from dataclasses import dataclass
from urllib.parse import urlparse

from core.models import AppSettings

from .errors import ModelNotConfigured

# Temperature presets (decision 11): the requirements define the names
# (SET-1), not the numbers; tuned against the target model in 7a if needed.
PRESETS = {"precise": 0.2, "balanced": 0.7, "creative": 1.0}


@dataclass(frozen=True)
class ModelSettings:
    base_url: str  # normalized per decision 9
    api_key: str | None
    model: str
    temperature: float  # mapped from the preset


def _not_configured(field: str) -> ModelNotConfigured:
    return ModelNotConfigured("Model settings are incomplete.", details={"field": field})


def normalize_base_url(raw) -> str:
    """Decision 9: trim trailing slashes; append `/v1` when the path is empty.

    Accepted input forms are the base URL without a path and the base URL
    ending in `/v1`. Anything else — notably a full `/v1/chat/completions`
    URL — is rejected with ModelNotConfigured naming `base_url` rather
    than silently rewritten.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise _not_configured("base_url")
    url = raw.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise _not_configured("base_url")
    path = parsed.path.rstrip("/")
    if path not in ("", "/v1"):
        raise _not_configured("base_url")
    if path != "/v1":
        url = f"{url}/v1"
    return url


def resolve_model_settings() -> ModelSettings:
    """Read the `model` group; anything missing/invalid → ModelNotConfigured."""
    group = AppSettings.load().model
    if not isinstance(group, dict):
        group = {}

    base_url = normalize_base_url(group.get("base_url"))

    if "api_key" not in group:
        raise _not_configured("api_key")
    api_key = group["api_key"]
    if api_key is not None and not isinstance(api_key, str):
        raise _not_configured("api_key")

    model = group.get("model")
    if not isinstance(model, str) or not model:
        raise _not_configured("model")

    temperature = group.get("temperature")
    if not isinstance(temperature, str) or temperature not in PRESETS:
        raise _not_configured("temperature")

    return ModelSettings(
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=PRESETS[temperature],
    )
