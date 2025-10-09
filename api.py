import os
import json
import requests
import time
from typing import Any, Dict, List, Optional

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")  # Set in environment
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")

if not OPENAI_API_KEY:
    print("WARNING: OPENAI_API_KEY is not set; proceeding without authentication.")
if not OPENAI_BASE_URL:
    print("WARNING: OPENAI_BASE_URL is not set; proceeding without authentication.")

RETRY = 3
DELAY = 10

def hello(retry=RETRY):
    try:
        url = f"{OPENAI_BASE_URL}/"
        response = requests.get(url)
        return response.text
    except Exception as e:
        if retry > 0:
            print(f"Failed to connect to server, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return hello(retry - 1)
        else:
            return f"Failed to connect to server: {str(e)}"

def check_auth(retry=RETRY):
    try:
        url = f"{OPENAI_BASE_URL}/check_auth"
        headers = {'Content-Type': 'application/json'}
        if OPENAI_API_KEY:
            headers['Authorization'] = OPENAI_API_KEY
        else:
            print("WARNING: No OPENAI_API_KEY; calling /check_auth without Authorization header.")
        response = requests.get(url, headers=headers)
        return response
    except Exception as e:
        if retry > 0:
            print(f"Failed to authenticate, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return check_auth(retry - 1)
        else:
            return f"Failed to authenticate: {str(e)}"


def get_all_problems(cid, update=False, retry=RETRY):
    """
    Retrieves all problems associated with a given contest ID from an API endpoint.

    Args:
        cid (int): The contest ID for which to retrieve problems.
        update (bool, optional): Flag to indicate whether to update the problems. 
            Defaults to False.
        retry (int, optional): Number of retry attempts if the request fails. 
            Defaults to RETRY constant.

    Returns:
        dict/str: If successful, returns a JSON response containing problem data.
                 If all retries fail, returns an error message string.

    Example:
        >>> problems = get_all_problems(2000)
        >>> problems = get_all_problems(2001, update=True, retry=3)
    """
    try:
        url = f"{OPENAI_BASE_URL}/get_all_problems"
        headers = {'Content-Type': 'application/json'}
        if OPENAI_API_KEY:
            headers['Authorization'] = OPENAI_API_KEY
        params = {'cid': cid, 'update': update}
        response = requests.get(url, headers=headers, params=params, timeout=180)
        assert response.status_code == 200
        return response.json()
    except Exception as e:
        if retry > 0:
            print(f"[API] Failed to get problems, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return get_all_problems(cid, update, retry - 1)
        else:
            return f"[API] Failed to get problems: {str(e)}"


def get_problem(prob, retry=RETRY):
    """
    Retrieves details of a specific problem from the API endpoint.

    Args:
        prob (str): The problem identifier to retrieve.
        retry (int, optional): Number of retry attempts if the request fails. 
            Defaults to RETRY constant.

    Returns:
        dict/str: If successful, returns a JSON response containing problem details.
                 If all retries fail, returns an error message string.

    Example:
        >>> problem = get_problem("2000")
        >>> problem = get_problem("2001", retry=3)
    """
    try:
        url = f"{OPENAI_BASE_URL}/get_problem"
        headers = {'Content-Type': 'application/json'}
        if OPENAI_API_KEY:
            headers['Authorization'] = OPENAI_API_KEY
        params = {'prob': prob}
        response = requests.get(url, headers=headers, params=params, timeout=20)
        assert response.status_code == 200
        return response.json()
    except Exception as e:
        if retry > 0:
            print(f"[API] Failed to get problem, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return get_problem(prob, retry - 1)
        else:
            return f"[API] Failed to get problem: {str(e)}"


def submit_code(prob, lang, code, tag="", retry=RETRY):
    """
    Submits code for a specific problem to the API endpoint.

    Args:
        prob (str): The problem identifier to submit code for.
        lang (str): The programming language id of the submitted code.
            Lang id mapping shown in main.py.
        code (str): The actual code to be submitted.
        tag (str, optional): Additional tag for the submission. Defaults to empty string.
        retry (int, optional): Number of retry attempts if the request fails. 
            Defaults to RETRY constant.

    Returns:
        dict/str: If successful, returns a JSON response containing submission details.
                 If all retries fail, returns an error message string.

    Example:
        >>> result = submit_code("2000A", 70, "print('Hello')")
        >>> result = submit_code("2000A", 91, "int main() {}", "test", retry=3)
    """
    try:
        url = f"{OPENAI_BASE_URL}/submit_code"
        headers = {'Content-Type': 'application/json'}
        if OPENAI_API_KEY:
            headers['Authorization'] = OPENAI_API_KEY
        payload = {
            'prob': prob,
            'lang': lang,
            'code': code,
            'tag': tag
        }
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        assert response.status_code == 200
        return response.json()
    except Exception as e:
        if retry > 0:
            print(f"[API] Failed to submit code, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return submit_code(prob, lang, code, tag, retry - 1)
        else:
            return f"[API] Failed to submit code: {str(e)}"


def check_status(submission_id, retry=RETRY):
    """
    Checks the status of a specific submission using the API endpoint.

    Args:
        submission_id (str): The ID of the submission to check.
        retry (int, optional): Number of retry attempts if the request fails. 
            Defaults to RETRY constant.

    Returns:
        dict/str: If successful, returns a JSON response containing submission status.
                 If all retries fail, returns an error message string.

    Example:
        >>> status = check_status("12345")
        >>> status = check_status("67890", retry=3)
    """
    try:
        url = f"{OPENAI_BASE_URL}/check_status"
        headers = {'Content-Type': 'application/json'}
        if OPENAI_API_KEY:
            headers['Authorization'] = OPENAI_API_KEY
        params = {'submission_id': submission_id}
        response = requests.get(url, headers=headers, params=params, timeout=20)
        assert response.status_code == 200
        return response.json()
    except Exception as e:
        if retry > 0:
            print(f"[API] Failed to check status, retrying in {DELAY} seconds")
            time.sleep(DELAY)
            return check_status(submission_id, retry - 1)
        else:
            return f"[API] Failed to check status: {str(e)}"


def _extract_contest_id(candidate: Dict[str, Any]) -> Optional[int]:
    """Best-effort extraction of contest id from various possible fields."""
    for key in ("contest_id", "contestId", "cid", "contest"):
        if key in candidate and isinstance(candidate[key], int):
            return candidate[key]
    # Try to parse from problem_id-like fields
    for key in ("problem_id", "prob", "id"):
        value = candidate.get(key)
        if isinstance(value, str):
            # Leading digits before the first non-digit are contest id
            digits = ""
            for ch in value:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            if digits:
                try:
                    return int(digits)
                except ValueError:
                    pass
    return None


def _extract_index(candidate: Dict[str, Any]) -> Optional[str]:
    """Best-effort extraction of problem index (e.g., 'A', 'B1')."""
    for key in ("index", "letter", "idx"):
        value = candidate.get(key)
        if isinstance(value, str) and value:
            return value
    # Try to parse from problem_id-like fields
    for key in ("problem_id", "prob", "id"):
        value = candidate.get(key)
        if isinstance(value, str) and value:
            # Strip leading digits; remaining prefix up to first non-alnum is index
            i = 0
            while i < len(value) and value[i].isdigit():
                i += 1
            tail = value[i:]
            # Keep alnum chunk as index
            j = 0
            while j < len(tail) and tail[j].isalnum():
                j += 1
            idx = tail[:j]
            if idx:
                return idx
    return None


def _build_prob(candidate: Dict[str, Any]) -> Optional[str]:
    """Build a problem identifier from various possible fields."""
    contest_id = _extract_contest_id(candidate)
    index = _extract_index(candidate)
    if contest_id is not None and index:
        return f"{contest_id}{index}"
    # Fallbacks
    for key in ("problem_id", "prob", "id", "uid"):
        value = candidate.get(key)
        if isinstance(value, str) and value:
            return value
    if contest_id is not None:
        return str(contest_id)
    return None


def _to_api_problem(candidate: Dict[str, Any], prob: str) -> Dict[str, Any]:
    """Convert a flat JSONL candidate into the API-shaped problem dict."""
    title = (
        candidate.get("title")
        or candidate.get("name")
        or candidate.get("problem_name")
        or f"Problem {prob}"
    )
    description = candidate.get("description") or candidate.get("statement") or ""
    input_desc = candidate.get("input") or candidate.get("input_specification") or ""
    output_desc = candidate.get("output") or candidate.get("output_specification") or ""
    examples: List[Any] = candidate.get("examples") or candidate.get("samples") or []

    # Build sections as expected by make_html_problem
    sections: List[Dict[str, Any]] = []
    if description:
        sections.append({
            "title": "Statement",
            "value": {"content": f"<p>{description}</p>"}
        })
    if input_desc:
        sections.append({
            "title": "Input",
            "value": {"content": f"<p>{input_desc}</p>"}
        })
    if output_desc:
        sections.append({
            "title": "Output",
            "value": {"content": f"<p>{output_desc}</p>"}
        })
    if isinstance(examples, list) and examples:
        # Support examples as list of [inp, out] or dicts
        html_parts: List[str] = []
        for ex in examples:
            if isinstance(ex, (list, tuple)) and len(ex) >= 2:
                inp, out = ex[0], ex[1]
            elif isinstance(ex, dict):
                inp = ex.get("input") or ex.get("in") or ""
                out = ex.get("output") or ex.get("out") or ""
            else:
                inp, out = "", ""
            inp_html = f"<pre>{inp}</pre>" if inp else ""
            out_html = f"<pre>{out}</pre>" if out else ""
            if inp_html or out_html:
                html_parts.append(f"<div><strong>Input</strong>{inp_html}<strong>Output</strong>{out_html}</div>")
        if html_parts:
            sections.append({
                "title": "Examples",
                "value": {"content": "".join(html_parts)}
            })

    if not sections:
        sections = [{"title": "Statement", "value": {"content": "<p>No statement</p>"}}]

    api_problem = {
        "meta": {"title": title},
        "statement": {"content": {"sections": sections}},
    }
    return api_problem


def get_all_problems_from_eval_data(cid: int, eval_data_path: str) -> Dict[str, Any]:
    """
    Load problems from a local JSONL file and return them in the same shape as
    get_all_problems: {"problems": [{"prob": str, "json_str": str}, ...]}.

    Only problems matching the given contest id (cid) are returned.
    """
    problems: List[Dict[str, str]] = []
    try:
        with open(eval_data_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    candidate = json.loads(line)
                except Exception:
                    continue
                contest_id = _extract_contest_id(candidate)
                if contest_id != cid:
                    continue
                prob = _build_prob(candidate)
                if not prob:
                    continue
                api_problem = _to_api_problem(candidate, prob)
                problems.append({
                    "prob": prob,
                    "json_str": json.dumps(api_problem, ensure_ascii=False)
                })
        return {"problems": problems}
    except Exception as e:
        return {"error": f"[EVAL] Failed to load eval data: {str(e)}", "problems": []}
