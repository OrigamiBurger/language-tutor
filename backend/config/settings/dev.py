"""Dev settings (decision 4, thin): load the repo-root `.env` (0a §5.3
reserved names) before inheriting base's dev-safe defaults. python-dotenv
does no shell expansion — `.env` values stay simple KEY=value (Risks table).
"""

from dotenv import load_dotenv

load_dotenv()  # finds .env walking up from backend/config/settings/

from .base import *  # noqa: E402, F403
