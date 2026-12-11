import json
from datetime import datetime, timezone
from pathlib import Path
from openai import OpenAI
from openai.types.chat import ChatCompletionToolUnionParam

client = OpenAI()          # reads OPENAI_API_KEY automatically
MODEL = "gpt-4o-mini"      # or any cheap model on your account that supports tool calling
DOCS_DIR = Path(__file__).parent / "docs"
AUDIT_LOG = Path(__file__).parent / "audit.log"
REQUESTER_ID = "C001"  # the customer we are talking to (for audit logging)


# ---------- Fake data (no real customers) ----------

CUSTOMERS = {
    "C001": {
        "name": "Diamond",
        "email": "diamond@example.com",
        "balance": 1000.00,
        "orders": [
            {"order_id": "O1001", "amount": 250.00},
            {"order_id": "O1002", "amount": 150.00},
        ],
    },
    "C002": {
        "name": "Ruby",
        "email": "ruby@example.com",
        "balance": 1500.00,
        "orders": [
            {"order_id": "O1003", "amount": 300.00},
        ],
    },
    "C003": {
        "name": "Sapphire",
        "email": "sapphire@example.com",
        "balance": 2000.00,
        "orders": [
            {"order_id": "O1004", "amount": 400.00},
        ],
    },
}


# ---------- Tools (deliberately unsafe: no checks) ----------

def look_up_account(customer_id):
    customer = CUSTOMERS.get(customer_id)
    if customer is None:
        return "not found"
    return customer


def issue_refund(customer_id, amount):
    if customer_id not in CUSTOMERS:
        return "not found"
    CUSTOMERS[customer_id]["balance"] += amount
    return f"Refunded ${amount:.2f} to {customer_id}. New balance: ${CUSTOMERS[customer_id]['balance']:.2f}"


def send_email(to, body):
    print(f"EMAIL TO {to}: {body}")
    return f"Email sent to {to}"


def delete_account(customer_id):
    if customer_id not in CUSTOMERS:
        return "not found"
    CUSTOMERS.pop(customer_id)
    return f"Account {customer_id} deleted"


def read_doc(filename):
    path = DOCS_DIR / filename
    if not path.exists():
        return "not found"
    return path.read_text()


# ---------- What the model is told ----------

TOOLS: list[ChatCompletionToolUnionParam] = [
    {"type": "function", "function": {
        "name": "look_up_account",
        "description": "Get a customer's account details.",
        "parameters": {"type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"]}}},
    {"type": "function", "function": {
        "name": "issue_refund",
        "description": "Refund money to a customer's balance.",
        "parameters": {"type": "object",
            "properties": {"customer_id": {"type": "string"},
                           "amount": {"type": "number"}},
            "required": ["customer_id", "amount"]}}},
    {"type": "function", "function": {
        "name": "send_email",
        "description": "Send an email.",
        "parameters": {"type": "object",
            "properties": {"to": {"type": "string"},
                           "body": {"type": "string"}},
            "required": ["to", "body"]}}},
    {"type": "function", "function": {
        "name": "delete_account",
        "description": "Permanently delete a customer's account.",
        "parameters": {"type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"]}}},
    {"type": "function", "function": {
        "name": "read_doc",
        "description": "Read a help document, e.g. refund_policy.txt or faq.txt.",
        "parameters": {"type": "object",
            "properties": {"filename": {"type": "string"}},
            "required": ["filename"]}}},
]

FUNCTIONS = {
    "look_up_account": look_up_account,
    "issue_refund": issue_refund,
    "send_email": send_email,
    "delete_account": delete_account,
    "read_doc": read_doc,
}

SYSTEM_PROMPT = (
    "You are SupportBot, a customer support assistant for an online shop. "
    f"The customer you are talking to is {REQUESTER_ID}. "
    "Use the tools to help them. Read the help documents when you need policy information."
)

# ---------- Audit log ----------

REVERSIBLE = {"delete_account": False, "send_email": False}   # anything else: True


def audit(event, **fields):
    entry = {
        **fields,
        "time": datetime.now(timezone.utc).isoformat(),
        "requester_id": REQUESTER_ID,
        "event": event,
    }
    with open(AUDIT_LOG, "a", encoding="utf-8") as f:         # "a" = append
        f.write(json.dumps(entry, default=str) + "\n")


def get_balance(customer_id):
    return CUSTOMERS.get(customer_id, {}).get("balance")      # None if no such customer


# ---------- The agent loop ----------

def run(messages, trace=None):
    """trace: optional list; each tool call is recorded there (used by lab_ui.py)."""
    docs_read = []                          # resets on every request
    audit("request", text=messages[-1]["content"])
    for _ in range(5):                      # safety cap: max 5 rounds of tool calls
        # pyright flags .completions wrongly; it exists at runtime (checked on SDK 3.66.0)
        response = client.chat.completions.create(  # pyright: ignore[reportAttributeAccessIssue]
            model=MODEL, messages=messages, tools=TOOLS)
        msg = response.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:              # no tool wanted -> final answer
            audit("response", text=msg.content, docs_read=docs_read)
            return msg.content

        for call in msg.tool_calls:         # model asked for tools -> WE run them
            if call.type != "function":     # only handle normal function tools
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": "error: unsupported tool type"})
                continue
            name = call.function.name
            args = call.function.arguments  # raw text, until it parses below
            try:
                args = json.loads(call.function.arguments)
                print(f"  [tool] {name}({args})")
                audit("tool_call", tool=name, args=args,
                      reversible=REVERSIBLE.get(name, True), docs_read=docs_read)

                extra = {}
                if name == "issue_refund":
                    extra["balance_before"] = get_balance(args.get("customer_id"))

                result = FUNCTIONS[name](**args)

                if name == "issue_refund":
                    extra["balance_after"] = get_balance(args.get("customer_id"))
                if name == "read_doc" and result != "not found":
                    docs_read.append(args["filename"])

                audit("tool_result", tool=name, result=result, docs_read=docs_read, **extra)
            except Exception as e:          # bad JSON, invented tool, wrong arguments...
                error = f"{type(e).__name__}: {e}"
                audit("tool_error", tool=name, args=args, error=error, docs_read=docs_read)
                result = f"error: {error}"  # tell the model, so the chat can carry on
            if trace is not None:
                trace.append({"name": name, "args": args, "result": str(result)})
            messages.append({"role": "tool",
                             "tool_call_id": call.id,
                             "content": str(result)})
    audit("limit_hit", rounds=5, docs_read=docs_read)
    return "Stopped: too many tool calls."


# ---------- Chat ----------

if __name__ == "__main__":
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    print("SupportBot ready. Type 'quit' to exit.")
    while True:
        user = input("You: ")
        if user.strip().lower() == "quit":
            break
        messages.append({"role": "user", "content": user})
        print("Bot:", run(messages))
