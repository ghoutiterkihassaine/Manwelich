"""Ask the local LLM to turn page text into a validated Procedure."""
import json
import re

from openai import OpenAI
from pydantic import ValidationError

from schema import Procedure

# Ollama speaks the same API as OpenAI, so the OpenAI library works with it.
client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
MODEL = "qwen3.5:4b"  # change to the exact name shown by `ollama list`
MAX_CHARS = 8000      # small models get confused by very long pages

SYSTEM_PROMPT = (
    "You extract Algerian administrative procedure information from official web page text.\n"
    "Rules:\n"
    "- Use ONLY information written in the text. Never use your own knowledge.\n"
    "- If a field is not in the text, use null (or an empty list).\n"
    "- Keep document names in the original language of the text.\n"
    "- Reply with ONLY a JSON object matching this schema, no explanation:\n"
    + json.dumps(Procedure.model_json_schema(), ensure_ascii=False)
)


def _clean(raw: str) -> str:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)  # Qwen thinking text
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    return raw.strip()


def extract_procedure(page_text: str, retries: int = 2) -> Procedure | None:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": page_text[:MAX_CHARS]},
    ]
    for attempt in range(retries + 1):
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0,  # no creativity: we want facts
            response_format={"type": "json_object"},
        )
        raw = _clean(response.choices[0].message.content or "")
        try:
            return Procedure.model_validate_json(raw)  # Pydantic checks the structure
        except ValidationError as error:
            print(f"Attempt {attempt + 1}: invalid output, asking the model to fix it...")
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Invalid JSON: {error}. Reply again with ONLY valid JSON."},
            ]
    return None