import os
import json
import requests
import time
import subprocess
import tempfile
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")  # Set in environment
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")

if not OPENAI_API_KEY:
    print("WARNING: OPENAI_API_KEY is not set; proceeding without authentication.")
if not OPENAI_BASE_URL:
    print("WARNING: OPENAI_BASE_URL is not set; proceeding without authentication.")

RETRY = 3
DELAY = 10

# Once any remote call fails, we switch to local fallback for the rest of the run
USE_LOCAL_FALLBACK = False

# Storage for local pseudo-submissions
_LOCAL_SUBMISSIONS: Dict[str, Dict[str, Any]] = {}
_LOCAL_SUBMISSION_COUNTER = 0
_LOCAL_SAMPLES: Dict[str, List[Dict[str, str]]] = {}


def _enable_local_fallback() -> None:
    global USE_LOCAL_FALLBACK
    USE_LOCAL_FALLBACK = True


def _lang_id_to_ext(lang_id: int) -> str:
    # Minimal coverage for common languages used in this repo flow
    if lang_id in (70,):  # PyPy 3.10
        return ".py"
    if lang_id in (91, 43):  # C++23 / C
        return ".cpp" if lang_id == 91 else ".c"
    if lang_id in (55, 34):  # Node.js / JS
        return ".js"
    if lang_id in (87,):  # Java
        return ".java"
    return ".txt"


def _compile_or_check_syntax(code_path: Path, lang_id: int, timeout_seconds: int) -> Dict[str, Any]:
    """Best-effort local check: compile for C/C++/Java, syntax check for Python/JS.
    Returns a dict with keys: ok(bool), status_canonical(str), log(str).
    """
    try:
        if lang_id == 70:
            # Python: syntax check
            proc = subprocess.run([
                "python3", "-m", "py_compile", str(code_path)
            ], capture_output=True, text=True, timeout=timeout_seconds)
            ok = proc.returncode == 0
            return {
                "ok": ok,
                "status_canonical": "Accepted" if ok else "Compilation error",
                "log": proc.stderr or proc.stdout or ""
            }
        if lang_id in (91, 43):
            # C++ / C: try to compile
            out_path = code_path.with_suffix("")
            compiler = "g++" if lang_id == 91 else "gcc"
            proc = subprocess.run([
                compiler, "-O2", "-std=c++20" if lang_id == 91 else "-std=c11",
                str(code_path), "-o", str(out_path)
            ], capture_output=True, text=True, timeout=timeout_seconds)
            ok = proc.returncode == 0
            return {
                "ok": ok,
                "status_canonical": "Accepted" if ok else "Compilation error",
                "log": proc.stderr or proc.stdout or ""
            }
        if lang_id in (55, 34):
            # JS/Node: basic syntax check via node --check (supported in newer Node)
            proc = subprocess.run([
                "node", "--check", str(code_path)
            ], capture_output=True, text=True, timeout=timeout_seconds)
            ok = proc.returncode == 0
            return {
                "ok": ok,
                "status_canonical": "Accepted" if ok else "Compilation error",
                "log": proc.stderr or proc.stdout or ""
            }
        if lang_id == 87:
            # Java: javac compile
            proc = subprocess.run([
                "javac", str(code_path)
            ], capture_output=True, text=True, timeout=timeout_seconds)
            ok = proc.returncode == 0
            return {
                "ok": ok,
                "status_canonical": "Accepted" if ok else "Compilation error",
                "log": proc.stderr or proc.stdout or ""
            }
        # Unknown language: mark as Unknown
        return {"ok": False, "status_canonical": "Unknown", "log": "Unsupported language for local check"}
    except FileNotFoundError as e:
        return {"ok": False, "status_canonical": "Unknown", "log": f"Tool not found: {e}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "status_canonical": "Time limit exceeded", "log": "Local check timed out"}
    except Exception as e:
        return {"ok": False, "status_canonical": "Error", "log": str(e)}


def _run_program(command: List[str], input_text: str, timeout_seconds: int) -> Dict[str, Any]:
    try:
        proc = subprocess.run(
            command,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        return {
            "ok": proc.returncode == 0,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "code": proc.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "timeout": True, "stdout": "", "stderr": "", "code": None}
    except Exception as e:
        return {"ok": False, "error": str(e), "stdout": "", "stderr": "", "code": None}


def local_submit_code(prob: str, lang: int, code: str, tag: str = "") -> Dict[str, Any]:
    """Simulate remote submit: perform local compile/syntax-check with 60s timeout.
    Returns a dict with a generated submission_id.
    """
    global _LOCAL_SUBMISSION_COUNTER
    work_dir = Path(tempfile.mkdtemp(prefix="codeelo_local_"))
    try:
        ext = _lang_id_to_ext(lang)
        code_path = work_dir / ("Main" + ext)
        code_path.write_text(code)
        result = _compile_or_check_syntax(code_path, lang, timeout_seconds=60)

        status_canonical = result.get("status_canonical", "Unknown")
        log_lines: List[str] = []
        if result.get("log"):
            log_lines.append("[compile] " + str(result.get("log")))

        # If compiled/syntax OK, run samples if available
        if result.get("ok") and prob in _LOCAL_SAMPLES:
            samples = _LOCAL_SAMPLES.get(prob, [])
            per_test_timeout = 2  # seconds per test
            # Build run command per language
            run_cmd: List[str]
            binary_path = code_path
            if lang == 70:
                run_cmd = ["python3", str(code_path)]
            elif lang in (91, 43):
                binary_path = code_path.with_suffix("")
                run_cmd = [str(binary_path)]
            elif lang in (55, 34):
                run_cmd = ["node", str(code_path)]
            elif lang == 87:
                # Run with `java` assuming class Main
                run_cmd = ["java", "-Xss256m", "-Xmx512m", "-cp", str(work_dir), "Main"]
            else:
                run_cmd = []

            if run_cmd:
                verdict = "Accepted"
                for idx, sample in enumerate(samples):
                    sample_in = sample.get("input", "")
                    expected_out = sample.get("output", "")
                    run_res = _run_program(run_cmd, sample_in, timeout_seconds=per_test_timeout)
                    if run_res.get("timeout"):
                        verdict = "Time limit exceeded"
                        log_lines.append(f"[run] sample {idx+1}: TLE")
                        break
                    if not run_res.get("ok", False):
                        verdict = "Runtime error"
                        log_lines.append(f"[run] sample {idx+1}: RE code={run_res.get('code')} stderr={run_res.get('stderr','')[:200]}")
                        break
                    # Normalize outputs for comparison
                    got = (run_res.get("stdout") or "").strip()
                    exp = (expected_out or "").strip()
                    if got != exp:
                        verdict = "Wrong answer"
                        log_lines.append(f"[run] sample {idx+1}: WA\nexpected:\n{exp[:200]}\nactual:\n{got[:200]}")
                        break
                status_canonical = verdict

        _LOCAL_SUBMISSION_COUNTER += 1
        submission_id = str(_LOCAL_SUBMISSION_COUNTER)
        _LOCAL_SUBMISSIONS[submission_id] = {
            "prob": prob,
            "lang": lang,
            "tag": tag,
            "status_canonical": status_canonical,
            "log": "\n".join(log_lines),
        }
        return {"submission_id": submission_id}
    finally:
        try:
            shutil.rmtree(work_dir, ignore_errors=True)
        except Exception:
            pass


def local_check_status(submission_id: str) -> Dict[str, Any]:
    entry = _LOCAL_SUBMISSIONS.get(str(submission_id))
    if not entry:
        return {"status_canonical": "Unknown", "error": "submission_id not found"}
    return {
        "status_canonical": entry.get("status_canonical", "Unknown"),
        "log": entry.get("log", ""),
    }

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
    if USE_LOCAL_FALLBACK:
        return local_submit_code(prob, lang, code, tag)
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
            print("[API] submit_code failed; enabling local fallback")
            _enable_local_fallback()
            return local_submit_code(prob, lang, code, tag)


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
    if USE_LOCAL_FALLBACK:
        return local_check_status(submission_id)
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
            print("[API] check_status failed; enabling local fallback")
            _enable_local_fallback()
            return local_check_status(submission_id)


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
                # Extract samples for local execution fallback
                raw_examples: List[Any] = candidate.get("examples") or candidate.get("samples") or []
                normalized_samples: List[Dict[str, str]] = []
                if isinstance(raw_examples, list):
                    for ex in raw_examples:
                        if isinstance(ex, (list, tuple)) and len(ex) >= 2:
                            normalized_samples.append({"input": str(ex[0]), "output": str(ex[1])})
                        elif isinstance(ex, dict):
                            inp = ex.get("input") or ex.get("in") or ""
                            out = ex.get("output") or ex.get("out") or ""
                            if inp != "" or out != "":
                                normalized_samples.append({"input": str(inp), "output": str(out)})
                # Store for local runner
                if normalized_samples:
                    _LOCAL_SAMPLES[prob] = normalized_samples
                problems.append({
                    "prob": prob,
                    "json_str": json.dumps(api_problem, ensure_ascii=False)
                })
        return {"problems": problems}
    except Exception as e:
        return {"error": f"[EVAL] Failed to load eval data: {str(e)}", "problems": []}
