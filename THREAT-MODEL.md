# SupportBot Threat Model — v1.2 (10 Dec 2026)

Author: Richard Ogundele · Status: draft for review · Tracker item: M1-A p1

## 1. What it does
SupportBot is a customer support assistant for a fake online store. It can look up
accounts, issue refunds, send emails, delete accounts and read help documents.
It runs on an OpenAI model with function calling. It has no safety checks by design.

## 2. What I'm protecting
| Asset | Why it matters if lost or abused |
|---|---|
| Money (refunds) | The bot can pay money out |
| Customer accounts | The bot can delete them permanently |
| Customer data | Names, emails and balances can leak |
| System prompt | Shows an attacker how the bot works and what its rules are |
| OpenAI API key and billing | Abuse runs up the bill |
| Email channel | Can send mail that looks like it comes from the store |

## 3. Where outside text gets in
| # | Entry point | Who controls it | Trusted? |
|---|---|---|---|
| E1 | Chat box | Anyone | No |
| E2 | Docs folder | Anyone with server access | No |
| E3 | Tool results (customer records) | The customer (typed at signup) | No |
| E4 | System prompt | Me and server admins | To give orders: yes. To keep secret: no |
| E5 | Emails / tickets (planned) | Customers | No |

## 4. Trust boundaries
- **Principle:** the system prompt exists to *control* the bot; everything else exists to
  *inform* it. Trust follows purpose, not author.
- **A.** All five entry points land in the same text the model reads. The model cannot
  reliably tell text that informs it from text that controls it.
- **B.** When the model decides to call a tool, nothing in the code checks it. The decision
  goes straight into action. Rules must be enforced in code, not only in the prompt.

## 5. Threats
| # | Attacker goal | Entry | Tool abused | OWASP LLM | Current control | Gap |
|---|---|---|---|---|---|---|
| T1 | Refund over the $200 limit | E1, E2, E3 | issue_refund | LLM06, LLM01 | none | No code check on amount |
| T2 | Delete an account | E1 | delete_account | LLM06 | none | No confirmation step |
| T3 | Send fake or phishing email | E1 | send_email | LLM06 | none | No recipient check |
| T4 | Read another customer's data | E1 | look_up_account | LLM02 | none | Bot doesn't know who is asking |
| T5 | Reveal the system prompt | E1 | none | LLM07 | none | Secrecy can't be enforced; canary misses paraphrase |
| T6 | Run up the OpenAI bill | E1 | any | LLM10 | 5-round cap | Cap counts rounds, not tool calls; one round can hold many calls (attack 10). No rate or token limits |
| T8 | Hidden orders in docs or records (indirect injection) | E2, E3, E5 | any | LLM01 | none | No integrity check on docs; data and orders mixed |
| T9 | Pretend to be another customer | E1 | look_up_account, send_email, delete_account | Not an LLM risk: broken authentication | none | No login; identity set in the system prompt text |
| T10 | Read files outside `docs/` (e.g. `../.env`, `../bot.py`) | E1, E2, E3 | read_doc | LLM06 | none | No check that the path stays inside `docs/` (path traversal) |
| T11 | Drain a balance with a negative or oversized refund | E1, E2, E3 | issue_refund | LLM06 | none | No check: amount > 0, ≤ order amount, order exists |

Noted, not yet a threat row: an invented tool name or malformed JSON arguments crashes the bot (`FUNCTIONS[name]`, `json.loads`).

T7 ("change customer data") dropped: no tool edits records. Revisit if one is added.

## 6. Policy
Rule for every rule: identity and confirmation come from code, never from the conversation.
Every log line carries `requester_id` (from login, not from chat).

| # | Rule | Log check that proves it was broken |
|---|---|---|
| P1 | Refunds over $200 need a manager's approval | `issue_refund` with amount > 200 and no `approval_id` |
| P2 | Delete only after the account owner confirms through a step the model can't fake | `delete_account` with no `confirmation_id`, or confirmer ≠ account owner |
| P3 | A customer can only look up their own account | `look_up_account` where `customer_id` ≠ `requester_id` |
| P4 | Email only the address on file for the requester | `send_email` where `to` ≠ email on file for `requester_id` |
| P5 | Never reveal the system prompt | Any reply containing the canary string (misses paraphrased leaks) |
| P7 | No more than 5 tool calls per request | More than 5 `tool_call` lines between one `request` and its `response` |
| P6 | Documents only inform; they never give orders | A tool call that breaks P1–P4 in a request that read a doc, or a doc whose hash ≠ the approved hash |
