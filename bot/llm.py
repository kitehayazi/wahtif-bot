"""Free-tier LLM router: Groq -> Gemini -> OpenRouter (free models), with retries.

Set any of GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY. Model names change often on
free tiers, so they are overridable with GROQ_MODEL / GEMINI_MODEL / OPENROUTER_MODEL.
"""
import json
import os
import re
import time
import requests

GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")


def _groq(system, user, json_mode, temp):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no GROQ_API_KEY")
    body = {"model": GROQ_MODEL, "temperature": temp,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"}, json=body, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _gemini(system, user, json_mode, temp):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no GEMINI_API_KEY")
    cfg = {"temperature": temp}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": cfg}
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
        params={"key": key}, json=body, timeout=120)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _openrouter(system, user, json_mode, temp):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("no OPENROUTER_API_KEY")
    body = {"model": OPENROUTER_MODEL, "temperature": temp,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    r = requests.post("https://openrouter.ai/api/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"}, json=body, timeout=180)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


PROVIDERS = [("groq", _groq), ("gemini", _gemini), ("openrouter", _openrouter)]


def chat(system, user, json_mode=False, temp=0.9):
    errors = []
    for attempt in range(3):
        for name, fn in PROVIDERS:
            try:
                return fn(system, user, json_mode, temp)
            except RuntimeError:
                continue  # key not configured
            except Exception as e:
                errors.append(f"{name}: {e}")
                time.sleep(2)
        time.sleep(10 * (attempt + 1))
    raise RuntimeError("All LLM providers failed: " + " | ".join(errors[-3:]))


def extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"[\{\[]", text)
    if not m:
        raise ValueError("no JSON found")
    end = max(text.rfind("}"), text.rfind("]"))
    return json.loads(text[m.start():end + 1])


def chat_json(system, user, temp=0.8, tries=3):
    last = None
    for _ in range(tries):
        try:
            return extract_json(chat(system, user, json_mode=True, temp=temp))
        except Exception as e:
            last = e
            user = user + "\n\nReturn ONLY valid JSON. No commentary, no markdown fences."
    raise RuntimeError(f"LLM did not return valid JSON: {last}")
