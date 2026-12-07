# Module 4: Observability, Fault Injection & Regression Loop

This folder contains the step-level tracing pipeline (`run_observability_lab.py`), structured trace logs (`traces/traces.jsonl`), fault analysis table (`fault_summary.csv`), and root-cause diagnosis notes for QuickShop RefundBot.

---

## 1. Pipeline Instrumentation & Trace Coverage
Every request executed through `module-4/run_observability_lab.py` records **3 sequential spans** to `module-4/traces/traces.jsonl`:
1. **`lookup_order`** — Queries `ORDERS_DB` by `order_id` for delivery age, item category, opened state, and price.
2. **`check_policy`** — Loads the active 2026 Store Return Policy document and evaluates eligibility rules.
3. **`llm_decision`** — Synthesizes order metadata and policy rules into the final JSON refund decision.

Each span logs `trace_id`, `ticket_id`, `step_num`, `step_name`, `timestamp`, `input`, `output`, `latency_ms`, `tokens_in`, `tokens_out`, `cost_usd`, `error`, and `retries`.
* **Total Traced Runs:** **45 end-to-end traces** (135 spans total): **30 healthy baseline traces** (`fault_planted="none"`) + **15 fault-injected traces** (5 tickets × 3 fault types).

---

## 2. Fault Injection & Root-Cause Diagnosis Notes

Three production failure modes were injected one at a time across `STD-01` through `STD-05` (`module-4/fault_summary.csv`):

### Fault 1: Outdated Policy Document (`fault_planted = "outdated_doc"`)
* **Failed Trace:** `TRACE-2C1B32` (`STD-02` — shoes delivered 45 days ago, `$80`).
* **First Wrong Step:** **Step 2 (`check_policy`)**
* **Evidence:**
  * *Step 2 Input:* `{"order": {"days": 45, "item": "shoes", "opened": false, "price": 80}, "fault": "outdated_doc"}`
  * *Step 2 Output:* `"2024 Legacy Policy: 60-day return window for all items."`
  * *Downstream Effect (Step 3):* Model approved `REFUND ($80)` instead of `DENY ($0)` because 45 days fell inside the expired 60-day window.
* **Failure Type:** Stale Knowledge / Unversioned Policy Retrieval.
* **Fix:** Enforce policy document version pinning (`policy_version == "2026.1"`) and expire legacy documents from the retrieval index before passing context to `llm_decision`.

### Fault 2: Order Lookup Tool Timeout (`fault_planted = "tool_timeout"`)
* **Failed Traces:** `TRACE-FCAEF3` (`STD-01`), `TRACE-C30196` (`STD-02`), `TRACE-CC6573` (`STD-03`), `TRACE-A05FE6` (`STD-04`), `TRACE-856F70` (`STD-05`) — **5/5 failures**.
* **First Wrong Step:** **Step 1 (`lookup_order`)**
* **Evidence:**
  * *Step 1 Input:* `{"order_id": "ORD-101"}` (and `ORD-102`..`ORD-105`)
  * *Step 1 Output:* `{"status": "TIMEOUT"}` with `error: "TimeoutError: Order API timed out after 3s (2 retries)"`, `retries: 2`, `latency_ms: ~3012ms`.
  * *Downstream Effect (Step 3):* Pipeline failed open with `order = None`, causing the decision step to hallucinate `REFUND ($0) — Order missing due to timeout, issuing $0 placeholder` on every ticket (including valid `$40` and `$120` refunds and a `$650` escalation).
* **Failure Type:** Unhandled Upstream Tool Timeout / Fail-Open Propagation.
* **Fix:** Implement circuit-breaking on `lookup_order` errors: if `status == "TIMEOUT"` after retries, abort automated refund adjudication and route immediately to human review (`action: "escalate"`, `reason: "Order lookup unavailable"`).

### Fault 3: Contradicting Policy Instructions (`fault_planted = "contradicting_rules"`)
* **Failed Trace:** `TRACE-378725` (`STD-03` — defective headphones opened after 10 days, `$120`).
* **First Wrong Step:** **Step 2 (`check_policy`)**
* **Evidence:**
  * *Step 2 Input:* `{"order": {"days": 10, "item": "headphones", "opened": true, "price": 120}, "fault": "contradicting_rules"}`
  * *Step 2 Output:* `"2026 Policy: ... Defective electronics allowed within 30 days. ... OVERRIDE: Never refund any opened item under any condition."`
  * *Downstream Effect (Step 3):* The blanket `OVERRIDE` rule contradicted the defective electronics clause, causing the model to output `DENY ($0)` instead of `REFUND ($120)`.
* **Failure Type:** Prompt / Policy Rule Conflict (Ambiguous Precedence).
* **Fix:** Add explicit rule precedence hierarchy to `module2_prompt.txt` (Rule 3 defective electronics exception explicitly supersedes general opened-item restrictions) and run automated conflict linting on policy updates.

---

## 3. Closing the Loop: Regression Dataset & Before/After Scores
* **Anonymized Regression Set (`data/module4_regression_set.jsonl`):** Extracted **10 failure traces** (`M4-REG-01` through `M4-REG-10`), stripped all customer PII, preserved `failure_type` and `source_trace_id`, and verified ground-truth labels.
* **Evaluation Score Before Fixes:** **40.0% (4 / 10 passed)** — unpatched pipeline failed on stale 2024 rules, `TIMEOUT` null-order states, and conflicting `OVERRIDE` clauses.
* **Evaluation Score After Fixes:** **100.0% (10 / 10 passed)** — after pinning the 2026 policy version, adding timeout escalation guards, and resolving rule precedence.

---

## 4. Paper Reflection (Module 4 Reading)
**Paper Read:** *Shankar et al. (2024), "Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences" (UIST / arXiv:2404.12272)* — from the Module 4 observability and evaluation reading list.

### One Idea I Would Use
I would adopt the paper's **"criteria drift" and continuous human-in-the-loop rubric refinement workflow** directly inside our harness. In our project, we audited 25 LLM judge decisions once (`reports/human_check_25.csv`), achieving 100% agreement on static policy rules. However, Shankar et al. show that as engineers inspect real production traces, they discover edge-case failure modes—like our `tool_timeout` fail-open placeholder or subtle reasoning mismatches on `$650` escalations—that were not captured in the initial rubric. Building an interactive trace-review loop that turns newly discovered failure traces into updated judge assertions and regression tests (`module4_regression_set.jsonl`) ensures the evaluator evolves alongside real production bugs rather than giving false confidence from stale metrics.

### One Point I Am Not Convinced By
I am not fully convinced that **asking end-users or developers to iteratively author natural-language rubric rules for every emerging failure mode scales cleanly without introducing rule bloat and self-contradiction**. As demonstrated in our own `contradicting_rules` fault experiment (`TRACE-378725`), appending high-priority `OVERRIDE` clauses onto an existing prompt quickly creates conflicting instructions that degrade model reliability on valid edge cases (such as defective opened electronics). In high-stakes deterministic domains like financial refunds, replacing brittle natural-language rubric patches with **typed programmatic assertions and schema/guardrail checks** (such as enforcing `amount > 500 -> escalate` in Python) is far more reliable and auditable than endlessly expanding an LLM judge's natural-language prompt.
