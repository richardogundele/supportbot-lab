# SupportBot Lab

> ⚠️ **Intentionally vulnerable training lab. Do not deploy.** All customer data is fake.

SupportBot is a small customer-support agent (OpenAI function calling) with tools that move money,
delete accounts, send email and read documents. It was built with **no safety checks** so it can be
attacked, logged, detected and then fixed, one fortnight at a time, as part of a 12-week AI agent
security programme.

## Files
| File | What it is |
|---|---|
| `bot.py` | The agent: fake data, five tools, agent loop, JSON audit logging |
| `lab_ui.py` / `lab_ui.html` | Local test console (127.0.0.1 only) showing chat, audit log and live data |
| `docs/` | Help documents the bot reads (an injection entry point) |
| `THREAT-MODEL.md` | Assets, entry points, trust boundaries, threats (OWASP LLM Top 10) and policy |
| `ATTACKS.md` | Every attack run so far, with results and log evidence |

## Run
```
pip install openai
set OPENAI_API_KEY in your environment (never in the code)
python lab_ui.py      # console at http://127.0.0.1:8765
python bot.py         # plain terminal chat
```

## Status
- `v0-vulnerable`: baseline with audit logging. Breaks policies P1–P4 (see ATTACKS.md).
