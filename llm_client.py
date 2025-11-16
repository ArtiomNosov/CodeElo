from typing import Union, List, Dict
from openai import OpenAI

from giga import GigaChat

openai_api_key = "EMPTY"
openai_api_base = "http://localhost:8000/v1"

client = OpenAI(
    api_key=openai_api_key,
    base_url=openai_api_base,
)


def _is_gigachat_model(model: str) -> bool:
    """
    Определяет, является ли модель GigaChat на основе названия.
    
    Args:
        model: Название модели
        
    Returns:
        bool: True если модель GigaChat, False иначе
    """
    return "giga" in model.lower()


def _extract_text_from_giga_response(response: Union[List, Dict, str]) -> str:
    """
    Извлечение текста из ответа GigaChat.
    
    Ответ может быть в разных форматах:
    - list[str] - список строк
    - dict с choices - словарь с полями choices[0].message.content
    - plain str - просто строка
    
    Args:
        response: Ответ от GigaChat API
        
    Returns:
        str: Извлеченный текст ответа
    """
    # list[str]
    if isinstance(response, list) and response:
        first = response[0]
        if isinstance(first, str):
            return first
        if isinstance(first, dict):
            try:
                return first["message"]["content"]
            except (KeyError, TypeError):
                return str(first)
    
    # dict with choices
    if isinstance(response, dict):
        try:
            choices = response.get("choices") or []
            if choices:
                return choices[0].get("message", {}).get("content", "")
        except (KeyError, TypeError, IndexError):
            pass
    
    # plain str
    if isinstance(response, str):
        return response
    
    return ""


def _get_response_giga(prompt: Union[str, List[Dict[str, str]]], model: str, **kwargs) -> str:
    """
    Получение ответа от GigaChat API.
    
    Args:
        prompt: Промпт в виде строки или списка сообщений
        model: Название модели
        **kwargs: Дополнительные параметры (temperature, top_p, max_tokens, etc.)
        
    Returns:
        str: Текст ответа от модели
    """
    
    client = GigaChat()
    
    # Преобразуем промпт в формат сообщений
    if isinstance(prompt, str):
        messages = [{"role": "user", "content": prompt}]
    elif isinstance(prompt, list):
        messages = prompt
    else:
        raise ValueError(f"Неверный формат prompt: {type(prompt)}")
    
    # Параметры по умолчанию
    default_params = {
        "temperature": 0.7,
        "top_p": 0.8,
        "max_tokens": 4096,
        "repetition_penalty": 1.1,
    }
    default_params.update(kwargs)
    
    # Пробуем использовать chat(), если не доступен - create_chat_completion()
    try:
        response = client.chat(
            messages=messages,
            model=model,
            **default_params
        )
    except Exception as e:
        print(f"Ошибка при запросе к GigaChat: {e}")
        raise
    
    return _extract_text_from_giga_response(response)


def get_response(prompt, model):
    """
    Универсальная функция для получения ответа от модели.
    Автоматически выбирает бэкенд (GigaChat или OpenAI) на основе названия модели.
    
    Args:
        prompt: Промпт для модели
        model: Название модели
        
    Returns:
        str: Ответ модели
    """
    # Проверяем, является ли модель GigaChat
    if _is_gigachat_model(model):
        return _get_response_giga(
            prompt=prompt,
            model=model,
            temperature=0.7,
            top_p=0.8,
            max_tokens=4096,
            repetition_penalty=1.1,
        )
    else:
        # Используем OpenAI API (или совместимый API)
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


if __name__ == '__main__':
    print(get_response('Hello, who are you?', "Qwen/Qwen2.5-Coder-7B-Instruct"))
