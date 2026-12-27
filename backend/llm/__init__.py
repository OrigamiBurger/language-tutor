"""The llm app (0c decision 12): the async OpenAI-compatible client.

No models, no tables, no migrations — the app holds the client, SSE
parser, error taxonomy, settings resolution, and health probe.
"""
