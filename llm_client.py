from typing import Callable, List
import os
from giga import GigaChat
import sys
import time
from openai import OpenAI


openai_api_key = os.getenv("OPENAI_API_KEY", "")
openai_api_base = os.getenv("OPENAI_API_BASE", "http://localhost:8000/v1")

if not openai_api_key:
    print("WARNING: OPENAI_API_KEY is not set; OpenAI client will be initialized without authentication.")

client = OpenAI(
    api_key=openai_api_key,
    base_url=openai_api_base,
)

def get_response_openai(prompt, model):
    # Try original stops first (for back-compat), then fall back to shorter list, then no stops
    original_stops = ["<|eot_id|>", "\n\n---", "\n\n\n", "\n---", "---", '<|im_end|>']
    fallback_stops = ["<|eot_id|>", "<|im_end|>", "\n\n---", "\n---"]

    def _request(stop_list=None):
        kwargs = dict(
            model=model,
            messages=[
                {"role": "user", "content": prompt},
            ],
            max_tokens=4096,
            top_p=0.8,
            temperature=0.7,
            extra_body={
                'repetition_penalty': 1.1,
                'top_k': 20,
            }
        )
        if stop_list is not None:
            kwargs["stop"] = stop_list
        return client.chat.completions.create(**kwargs)

    try:
        chat_response = _request(original_stops)
    except Exception as e:
        msg = str(e).lower()
        if ("invalid 'stop'" in msg) or ("array above max length" in msg) or ("array too long" in msg) or ("param': 'stop" in msg):
            try:
                chat_response = _request(fallback_stops)
            except Exception as e2:
                msg2 = str(e2).lower()
                if ("invalid 'stop'" in msg2) or ("array above max length" in msg2) or ("array too long" in msg2) or ("param': 'stop" in msg2):
                    chat_response = _request(None)
                else:
                    raise
        else:
            raise

    response = chat_response.choices[0].message.content
    return response


# stop и top_k — в обёртке ligth-weight-gigachat не предусмотрены, поэтому я их не передавал.
# https://github.com/QwenLM/CodeElo/blob/main/llm_client.py#L12
def _extract_text_from_giga_response(res) -> str:
    # list[str]
    if isinstance(res, list) and res:
        first = res[0]
        if isinstance(first, str):
            return first
        if isinstance(first, dict):
            try:
                return first["message"]["content"]
            except Exception:
                return str(first)
    # dict with choices
    if isinstance(res, dict):
        try:
            choices = res.get("choices") or []
            if choices:
                return choices[0].get("message", {}).get("content", "")
        except Exception:
            pass
    # plain str
    if isinstance(res, str):
        return res
    return ""


def get_response_giga(prompt: str, model: str) -> str:
    giga_client = GigaChat()
    messages: List[dict] = [{"role": "user", "content": prompt}]
    results = giga_client.chat(
        messages=messages,
        model=model,
        temperature=0.7,
        top_p=0.8,
        max_tokens=4096,
        repetition_penalty=1.1,
    )
    return _extract_text_from_giga_response(results) if results else ""


def _choose_backend(model: str) -> Callable[[str, str], str]:
    name = model.lower()
    if "giga" in name:
        return get_response_giga
    return get_response_openai


def get_response(prompt, model):
    backend = _choose_backend(model)
    return backend(prompt, model)


if __name__ == '__main__':
    print(get_response('Hello, who are you?', "Qwen/Qwen2.5-Coder-7B-Instruct"))
