from typing import Callable, List
import os
import sys
from pathlib import Path

# Best-effort import of GigaChat: prefer installed package, fallback to local vendored copy
try:
    from giga import GigaChat  # type: ignore
except Exception:
    repo_root = Path(__file__).parent
    local_giga_dir = repo_root / "new" / "lightweight-gigachat"
    if local_giga_dir.exists():
        sys.path.insert(0, str(local_giga_dir))
    from giga import GigaChat  # type: ignore
try:
    from openai import OpenAI  # type: ignore
except Exception:
    OpenAI = None  # type: ignore


openai_api_key = os.getenv("OPENAI_API_KEY", "")
openai_api_base = os.getenv("OPENAI_API_BASE", "http://localhost:8000/v1")

client = None
if OpenAI is not None:
    if not openai_api_key:
        print("WARNING: OPENAI_API_KEY is not set; OpenAI client will be initialized without authentication.")
    try:
        client = OpenAI(
            api_key=openai_api_key,
            base_url=openai_api_base,
        )
    except Exception:
        client = None

def get_response_openai(prompt, model):
    if client is None:
        return ""
    chat_response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt},
        ],
        stop=["<|eot_id|>", "\n\n---", "\n\n\n", "\n---", "---", '<|im_end|>'],
        max_tokens=4096,
        top_p=0.8,
        temperature=0.7,
        extra_body={
            'repetition_penalty': 1.1,
            'top_k': 20,
        }
    )
    response = chat_response.choices[0].message.content
    return response


# stop и top_k — в обёртке ligth-weight-gigachat не предусмотрены, поэтому я их не передавал.
# https://github.com/QwenLM/CodeElo/blob/main/llm_client.py#L12
def get_response_giga(prompt: str, model: str) -> str:
    giga_client = GigaChat()
    messages: List[dict] = [{"role": "user", "content": prompt}]

    # Some GigaChat wrappers expose `create_chat_completion`, others expose `chat`.
    # Call what exists, then normalize the result to a single string.
    raw = None
    try:
        if hasattr(giga_client, "create_chat_completion"):
            raw = giga_client.create_chat_completion(
                prompt=messages,
                model=model,
                temperature=0.7,
                top_p=0.8,
                max_tokens=4096,
                repetition_penalty=1.1,
            )
        elif hasattr(giga_client, "chat"):
            raw = giga_client.chat(
                messages=messages,
                model=model,
                temperature=0.7,
                top_p=0.8,
                max_tokens=4096,
                repetition_penalty=1.1,
            )
        else:
            return ""
    except Exception:
        return ""

    # Normalize different possible shapes
    # 1) list[str] -> take first
    if isinstance(raw, list):
        if not raw:
            return ""
        first = raw[0]
        if isinstance(first, str):
            return first
        # list of dicts with OpenAI-like choices
        if isinstance(first, dict):
            try:
                return first["message"]["content"]
            except Exception:
                pass
        return ""

    # 2) dict with OpenAI-like shape
    if isinstance(raw, dict):
        try:
            choices = raw.get("choices")
            if isinstance(choices, list) and choices:
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str):
                    return content
        except Exception:
            pass
        return ""

    # 3) plain string
    if isinstance(raw, str):
        return raw

    return ""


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
