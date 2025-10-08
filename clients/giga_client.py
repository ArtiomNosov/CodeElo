from typing import List
from giga import GigaChat

# stop и top_k — в обёртке ligth-weight-gigachat не предусмотрены, поэтому я их не передавал.
# https://github.com/ArtiomNosov/CodeElo/blob/main/llm_client.py#L12
def get_response_giga(prompt: str, model: str) -> str:
    giga_client = GigaChat()
    messages: List[dict] = [{"role": "user", "content": prompt}]
    results = giga_client.create_chat_completion(
        prompt=messages,
        model=model,
        temperature=0.7,
        top_p=0.8,
        max_tokens=4096,
        repetition_penalty=1.1,
    )
    return results[0] if results else ""
