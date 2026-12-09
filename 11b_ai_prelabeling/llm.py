"""Structured sentiment requests for Gemini and OpenAI using their REST APIs."""

from decimal import Decimal, InvalidOperation
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OUTCOMES = ("Positive", "Neutral", "Negative", "Uncertain", "Exclude")
CONFIDENCE = ("high", "medium", "low")
PROPERTIES = {
    "predicted_sentiment": {"type": "string", "enum": list(OUTCOMES)},
    "confidence": {"type": "string", "enum": list(CONFIDENCE)},
    "mixed_sentiment": {"type": "boolean"},
    "reason": {"type": "string"},
    "needs_human_review": {"type": "boolean"},
}
SCHEMA = {"type": "object", "properties": PROPERTIES, "required": list(PROPERTIES),
          "additionalProperties": False}


def strict_json(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("JSON có khóa lặp.")
        return result
    return json.loads(text, object_pairs_hook=unique)


def validate(value):
    if (not isinstance(value, dict) or value.keys() != PROPERTIES.keys()
            or value["predicted_sentiment"] not in OUTCOMES or value["confidence"] not in CONFIDENCE
            or type(value["mixed_sentiment"]) is not bool or type(value["needs_human_review"]) is not bool
            or not isinstance(value["reason"], str) or not value["reason"].strip() or len(value["reason"]) > 1500):
        raise ValueError("Nhãn gợi ý sai schema hoặc lý do thiếu/ quá dài.")
    return value


def config(env_file, provider):
    values = {}
    if env_file.is_file():
        for number, line in enumerate(env_file.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key.strip()):
                raise ValueError(f"Cấu hình .env sai cú pháp tại dòng {number}.")
            value = value.strip()
            if value.startswith(('"', "'")) and value.endswith(value[0]) and len(value) >= 2:
                value = value[1:-1]
            values[key.strip()] = value
    prefix = provider.upper()

    def setting(key):
        return os.environ.get(f"{prefix}_{key}", values.get(f"{prefix}_{key}", ""))

    key, model = setting("API_KEY"), setting("MODEL")
    if not key or not model:
        raise ValueError(f"Cần {prefix}_API_KEY và {prefix}_MODEL trước khi gọi API.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", model):
        raise ValueError("MODEL phải là ID model API hợp lệ.")
    prices = {}
    for name in ("INPUT", "CACHED_INPUT", "OUTPUT"):
        value = setting(f"{name}_USD_PER_MTOK")
        try:
            price = Decimal(value) if value else None
            if price is not None and (not price.is_finite() or price < 0):
                raise InvalidOperation
        except InvalidOperation as error:
            raise ValueError("Đơn giá phải là số thập phân không âm.") from error
        prices[name] = str(price) if price is not None else None
    return key, model, prices


def request(provider, key, model, instructions, user_input):
    headers = {"Content-Type": "application/json"}
    if provider == "gemini":
        headers["x-goog-api-key"] = key
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"role": "user", "parts": [{"text": user_input}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": SCHEMA,
                                     "maxOutputTokens": 2048}}
    else:
        headers["Authorization"] = f"Bearer {key}"
        url = "https://api.openai.com/v1/responses"
        body = {"model": model, "store": False, "instructions": instructions, "input": user_input,
                "max_output_tokens": 2048, "text": {"format": {"type": "json_schema", "strict": True,
                                                               "name": "sentiment_suggestion", "schema": SCHEMA}}}
    return Request(url, json.dumps(body, ensure_ascii=False).encode("utf-8"), headers, method="POST")


def call(provider, key, model, instructions, user_input):
    req = request(provider, key, model, instructions, user_input)
    try:
        with urlopen(req, timeout=90) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except HTTPError as error:
        with error:
            return error.code, error.read().decode("utf-8", errors="replace")
    except (URLError, TimeoutError, OSError):
        return 0, ""


def usage(provider, body):
    if provider == "gemini":
        value = body.get("usageMetadata") or {}
        input_count, cached = value.get("promptTokenCount"), value.get("cachedContentTokenCount", 0)
        visible, reasoning = value.get("candidatesTokenCount", 0), value.get("thoughtsTokenCount", 0)
        output = visible + reasoning
    else:
        value = body.get("usage") or {}
        input_count, output = value.get("input_tokens"), value.get("output_tokens")
        cached = (value.get("input_tokens_details") or {}).get("cached_tokens", 0)
    return (dict(input_tokens=input_count, cached_input_tokens=cached, output_tokens=output)
            if all(type(n) is int and n >= 0 for n in (input_count, cached, output)) and cached <= input_count else None)


def prediction(provider, body):
    if provider == "codex_direct":
        if not isinstance(body, dict) or body.get("response_origin") != "native_codex":
            raise ValueError("Phản hồi Codex phải được nhận diện riêng, không giả lập phản hồi API.")
        return validate(strict_json(body["raw_response"]))
    if provider == "gemini":
        candidates = body.get("candidates") or []
        if len(candidates) != 1 or candidates[0].get("finishReason") != "STOP":
            raise ValueError("Gemini không trả đúng một kết quả hoàn chỉnh.")
        parts = candidates[0]["content"]["parts"]
        texts = [part["text"] for part in parts if not part.get("thought") and "text" in part]
    else:
        if body.get("status") != "completed":
            raise ValueError("OpenAI không trả kết quả hoàn chỉnh.")
        parts = [part for item in body["output"] if item["type"] == "message" for part in item["content"]]
        if any(part["type"] == "refusal" for part in parts):
            raise ValueError("API từ chối yêu cầu.")
        texts = [part["text"] for part in parts if part["type"] == "output_text"]
    return validate(strict_json("".join(texts)))


def cost(tokens, prices):
    if tokens is None:
        return None
    counts = (tokens["input_tokens"] - tokens["cached_input_tokens"], tokens["cached_input_tokens"],
              tokens["output_tokens"])
    rates = tuple(prices[key] for key in ("INPUT", "CACHED_INPUT", "OUTPUT"))
    if any(count and rate is None for count, rate in zip(counts, rates)):
        return None
    return sum((count * Decimal(rate) for count, rate in zip(counts, rates) if count), Decimal(0)) / 1_000_000
