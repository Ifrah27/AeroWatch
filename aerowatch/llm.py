"""Thin client over Groq and Gemini with fallback and a disk cache."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import time

from aerowatch import config


def providers() -> list[str]:
    have = [p for p, k in (("groq", config.GROQ_API_KEY), ("gemini", config.GEMINI_API_KEY)) if k]
    return sorted(have, key=lambda p: p != config.LLM_PROVIDER)


def provider_name() -> str:
    return (providers() or ["local"])[0]


def _groq(prompt: str, image: bytes | None, max_tokens: int, as_json: bool) -> str:
    from groq import Groq

    content: str | list = prompt
    if image:
        url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}]
    kwargs = {"response_format": {"type": "json_object"}} if as_json else {}
    client = Groq(api_key=config.GROQ_API_KEY, timeout=60, max_retries=2)
    r = client.chat.completions.create(
        model=config.GROQ_VISION_MODEL if image else config.GROQ_TEXT_MODEL,
        messages=[{"role": "user", "content": content}],
        temperature=0.1, max_completion_tokens=max_tokens, **kwargs)
    return (r.choices[0].message.content or "").strip()


def _gemini(prompt: str, image: bytes | None, max_tokens: int, as_json: bool) -> str:
    from google import genai
    from google.genai import types

    images = image if isinstance(image, list) else [image] if image else []
    contents: list = [types.Part.from_bytes(data=i, mime_type="image/jpeg") for i in images] + [prompt]
    cfg = types.GenerateContentConfig(temperature=0.1, response_mime_type="application/json" if as_json else None)
    client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(timeout=60000))
    r = client.models.generate_content(model=config.GEMINI_MODEL, contents=contents, config=cfg)
    return (r.text or "").strip()


def ask(prompt: str, image: bytes | list[bytes] | None = None, max_tokens: int = 1200, as_json: bool = False,
        cache: bool = False, prefer: str | None = None) -> str | None:
    """Return the model's reply, or None when no provider answers. Only Gemini takes several images."""
    blob = b"".join(image) if isinstance(image, list) else image or b""
    key = hashlib.sha1(prompt.encode() + blob).hexdigest()[:20]
    path = config.CACHE / f"{key}.json"
    if cache and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["reply"]
    order = providers()
    if isinstance(image, list):
        order = [p for p in order if p == "gemini"]
    if prefer in order:
        order = sorted(order, key=lambda p: p != prefer)
    for p in order:
        tries = (5 if isinstance(image, list) else 2) if cache else 1
        for attempt in range(tries):
            try:
                reply = (_groq if p == "groq" else _gemini)(prompt, image, max_tokens, as_json)
                reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip()
                if reply:
                    if cache:
                        config.CACHE.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps({"provider": p, "reply": reply}), encoding="utf-8")
                    return reply
            except Exception as exc:  # free-tier limits should degrade, not crash
                print(f"[llm] {p} failed: {str(exc)[:160]}")
                if attempt < tries - 1:
                    time.sleep(8 + 12 * attempt)
    return None


def parse_json(text: str | None):
    if not text:
        return None
    text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            return None


def ask_json(prompt: str, **kwargs):
    return parse_json(ask(prompt, as_json=True, **kwargs))
