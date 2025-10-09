import json
import argparse
import re
import traceback
from llm_client import get_response
from api import get_all_problems, get_all_problems_from_eval_data, submit_code, check_status, hello, check_auth
from calc_rating import calc_elo_rating, get_percentile


def make_html_problem(problem):
    title = problem["meta"]["title"]
    sections = problem["statement"]["content"]["sections"]
    html_output = '<html><body>'
    for ith, section in enumerate(sections):
        if ith == 0:
            html_output += f"<h1>{title}</h1>"
        else:
            html_output += f"<h2>{section['title']}</h2>"
        html_output += f"<div>{section['value']['content']}</div>"
    html_output += '</body></html>'
    return html_output


def extract_code_blocks(text):
    pattern = r'```(\w*)\n(.*?)\n```'
    matches = re.findall(pattern, text, re.DOTALL)
    return matches


lang_map = {
    'kotlin': 88,  # Kotlin 1.9.21
    'cpp': 91,     # GNU G++23 14.2 (64 bit, msys2)
    'ruby': 67,    # Ruby 3.2.2
    'd': 28,       # D DMD32 v2.105.0
    'python': 70,  # PyPy 3.10 (7.3.15, 64bit)
    'pascal': 51,  # PascalABC.NET 3.8.3
    'rust': 75,    # Rust 1.75.0 (2021)
    'go': 32,      # Go 1.22.2
    'node.js': 55, # Node.js 15.8.0 (64bit)
    'haskell': 12, # Haskell GHC 8.10.1
    'javascript': 34, # JavaScript V8 4.8.0
    'csharp': 79,  # C# 10, .NET SDK 6.0
    'perl': 13,    # Perl 5.20.1
    'java': 87,    # Java 21 64bit
    'ocaml': 19,   # OCaml 4.02.1
    'delphi': 3,   # Delphi 7
    'php': 6,      # PHP 8.1.7
    'scala': 20,   # Scala 2.12.8
    'c': 43        # GNU GCC C11 5.1.0
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default="Qwen/Qwen2.5-Coder-7B-Instruct")
    parser.add_argument("--bid", type=int, default=1980)
    parser.add_argument("--eid", type=int, default=1981)
    parser.add_argument("--eval-data-path", type=str, default=None, help="Path to eval JSONL with problems for offline evaluation")
    args = parser.parse_args()
    model = args.model

    instruction = """"You are a coding expert. Given a competition-level coding problem, you need to write a C++ program to solve it. You may start by outlining your thought process. In the end, please provide the complete code in a code block enclosed with ``` ```."""

    is_giga = isinstance(model, str) and ("giga" in model.lower())
    if not is_giga:
        print(hello())

        auth = check_auth()
        # Make authentication optional: warn but do not exit on failure
        try:
            if getattr(auth, "status_code", None) != 200:
                try:
                    print(getattr(auth, "text", "Authentication failed"))
                except Exception:
                    pass
                print("WARNING: Authentication failed; proceeding without OpenAI auth.")
            else:
                print("Authenticated")
        except Exception:
            print("WARNING: Could not verify authentication; proceeding without OpenAI auth.")
    else:
        print("INFO: Skipping OpenAI health/auth checks for GigaChat model")

    status_dict = {}
    for id in range(args.bid, args.eid + 1):
        if args.eval_data_path:
            problems = get_all_problems_from_eval_data(id, args.eval_data_path)
        else:
            problems = get_all_problems(id, True)
        print(f"Problems: {problems}")
        if not isinstance(problems, dict) or "problems" not in problems or not isinstance(problems["problems"], list):
            print("No valid problems structure returned; skipping contest")
            continue
        problems = problems["problems"]
        print(f"id: {id}, len(problems) = {len(problems)}")
        if not problems:
            continue
        for ith, problem in enumerate(problems):
            print(f"Processing {id}, {ith}, problem: {problem}")
            if not isinstance(problem, dict) or "json_str" not in problem:
                print("Invalid problem entry; skipping")
                continue
            problem_data = json.loads(problem["json_str"])
            print(problem_data.keys())
            html_problem = make_html_problem(problem_data)
            print(html_problem)
            prompt = f"{instruction}\n\n{html_problem}"

            if "prob" not in problem or not isinstance(problem["prob"], str):
                print("Problem missing 'prob'; skipping")
                continue
            status_dict[problem["prob"]] = []
            # if 'D' in problem["prob"]:
            #     break
            for _ in range(8):
                try:
                    response = get_response(prompt, model)
                    print("DEBUG: LLM raw response received")
                    print(response)
                    code_blocks = extract_code_blocks(response)
                    if not code_blocks:
                        print("DEBUG: No code block extracted; response preview:")
                        print(response[:400])
                        print("No code found")
                        status_dict[problem["prob"]].append("No code")
                        continue
                    code_block = code_blocks[0]
                    code = code_block[1]
                    # Normalize language tag from code fence and fallback to C++ if unknown
                    if code_block[0]:
                        raw_lang = code_block[0].strip().lower()
                        print(f"DEBUG: raw code fence language tag='{code_block[0]}' -> raw_lang='{raw_lang}'")
                        # Common aliases mapping
                        alias_map = {
                            "c++": "cpp",
                            "c#": "csharp",
                            "py": "python",
                            "python3": "python",
                            "js": "javascript",
                            "node": "node.js",
                        }
                        if raw_lang in alias_map:
                            normalized_lang = alias_map[raw_lang]
                        else:
                            normalized_lang = raw_lang
                        lang_id = lang_map.get(normalized_lang, lang_map["cpp"])  # default to C++
                        print(f"DEBUG: normalized_lang='{normalized_lang}', chosen lang_id={lang_id}")
                    else:
                        print("DEBUG: no language tag in fence; defaulting to 'cpp'")
                        lang_id = lang_map["cpp"]
                    print(f"DEBUG: code preview (first 200 chars):\n{code[:200]}")
                    submission_id = submit_code(problem["prob"], lang_id, code, tag=model)
                    # status = check_status(submission_id)
                    print(f"DEBUG: submit_code returned: type={type(submission_id).__name__}, value={submission_id}")
                    print(f"Submitted {problem['prob']}, submission_id: {submission_id}")
                    if isinstance(submission_id, dict) and "submission_id" in submission_id:
                        submission_id = submission_id["submission_id"]
                    else:
                        print("DEBUG: Invalid submission response structure; expected dict with 'submission_id'")
                        print(f"DEBUG: submission_id value detail: {repr(submission_id)}")
                        status_dict[problem["prob"]].append("Error")
                        continue
                    status_dict[problem["prob"]].append(submission_id)
                except Exception as e:
                    print(f"Error: {e}")
                    print(f"DEBUG: exception class={type(e).__name__}, repr={e!r}")
                    print("DEBUG: full traceback follows:")
                    traceback.print_exc()
                    status_dict[problem["prob"]].append("Error")
                    continue
                # exit()
        
    for key, value in status_dict.items():
        for ith, submission_id in enumerate(value):
            print(f"{key} {ith}: {submission_id}")
            if submission_id == "No code":
                continue
            status = check_status(submission_id)
            print(f"{key} {ith}: {status}")
            if isinstance(status, dict) and 'status_canonical' in status:
                status_dict[key][ith] = status['status_canonical']
            else:
                status_dict[key][ith] = "Unknown"

    print(f"status_dict: {status_dict}")
    print(f"Processing {id}, len(problems) = {len(problems)}")
    ratings = {}
    rating_list = []
    for id in range(args.bid, args.eid + 1):
        rating_value = calc_elo_rating(id, status_dict)
        ratings[id] = rating_value
        if isinstance(rating_value, (int, float)):
            rating_list.append(rating_value)
    print(f"ratings: {ratings}")
    if rating_list:
        average_rating = sum(rating_list) / len(rating_list)
        percentile = get_percentile(average_rating)
        print(f"Average rating: {average_rating}, percentile: {percentile}")
    else:
        print("No ratings computed.")