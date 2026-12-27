"""T-0c-7: SSE framing tolerance (parser contract + phase risk).

The fake server emits: no space after `data:`, comment/keep-alive lines,
CRLF line endings, an event split across byte-chunk boundaries, and
`[DONE]` without a trailing newline. The client yields the exact text.
"""

from llm.client import LLMClient
from llm.settings import ModelSettings, normalize_base_url

MESSAGES = [{"role": "user", "content": "hi"}]


async def test_parser_tolerates_framing_variants(fake_llm):
    fake_llm.raw_lines = [
        'data:{"choices":[{"delta":{"content":"A"}}]}\n\n',  # no space after colon
        ": keep-alive\n\n",  # comment line
        'data: {"choices":[{"delta":{"content":"B"}}]}\r\n\r\n',  # CRLF
        'data: {"choices":[{"delta":{"content":"C',  # split across chunks…
        '"}}]}\n\n',  # …continued (mid-string boundary)
        "data: [DONE]",  # no trailing newline
    ]
    settings = ModelSettings(
        base_url=normalize_base_url(fake_llm.url), api_key=None, model="fake-model", temperature=0.7
    )
    client = LLMClient(settings)

    deltas = [d async for d in client.stream_chat(MESSAGES)]

    assert deltas == ["A", "B", "C"]
    assert fake_llm.chat_attempts == 1
