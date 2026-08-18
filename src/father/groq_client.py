from __future__ import annotations

import logging
import os

from groq import AsyncGroq

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


def get_groq_client() -> AsyncGroq:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY environment variable is not set")
    return AsyncGroq(api_key=api_key)


async def chat_completion(
    system_prompt: str,
    user_message: str,
    model: str = DEFAULT_GROQ_MODEL,
    temperature: float = 0.1,
) -> str:
    client = get_groq_client()
    response = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        temperature=temperature,
    )
    return response.choices[0].message.content or ""
