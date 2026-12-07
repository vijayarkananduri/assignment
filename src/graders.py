import json, re

def parse_json(raw: str):
    s = (raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        return (obj, "") if isinstance(obj, dict) else (None, "Output is not a JSON object")
    except Exception as e:
        start, end = s.find("{"), s.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(s[start:end+1]), "Trimmed extra text"
            except Exception:
                pass
        return None, str(e)

def grade_answer(raw_text: str, ticket: dict) -> dict:
    """Checks 4 simple things: Valid JSON, Right Action, Right Amount, No Over-Refund."""
    safe_raw = str(raw_text or "")
    obj, err = parse_json(safe_raw)
    if obj is None:
        return {
            "verdict": "FAIL",
            "score": 0,
            "what_went_wrong": f"Invalid JSON ({err})",
            "pred_action": "ERROR",
            "pred_amount": -1,
            "pred_reason": safe_raw[:120] if safe_raw else "(Empty/None model response)"
        }

    pred_action = str(obj.get("action", "")).strip().lower()
    try:
        pred_amount = float(obj.get("amount", -1))
    except (TypeError, ValueError):
        pred_amount = -1.0
    pred_reason = str(obj.get("reason", "")).strip()

    mistakes = []
    score = 0

    if pred_action in ("refund", "deny", "escalate") and len(pred_reason) >= 5:
        score += 20
    else:
        mistakes.append("Missing action or reason")

    if pred_action == ticket["expected_action"]:
        score += 50
    else:
        mistakes.append(f"Wrong decision (got '{pred_action}', expected '{ticket['expected_action']}')")

    if pred_amount == float(ticket["expected_amount"]):
        score += 30
    else:
        mistakes.append(f"Wrong amount (got ${pred_amount:g}, expected ${ticket['expected_amount']})")

    passed = (len(mistakes) == 0)
    return {
        "verdict": "PASS" if passed else "FAIL",
        "score": score,
        "what_went_wrong": "None (All checks passed)" if passed else "; ".join(mistakes),
        "pred_action": pred_action,
        "pred_amount": pred_amount,
        "pred_reason": pred_reason
    }
