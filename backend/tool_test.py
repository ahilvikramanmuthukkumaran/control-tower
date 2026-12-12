import json
import os
from pathlib import Path
from dotenv import load_dotenv
from groq import Groq

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
MODEL = "openai/gpt-oss-20b"

def get_port_status(port: str) -> str:
    print("TOOL CALLED WITH:", repr(port))
    return "closed" if "chennai" in port.lower() else "open"

tools = [{
    "type": "function",
    "function": {
        "name": "get_port_status",
        "description": "Get whether a port is open or closed",
        "parameters": {
            "type": "object",
            "properties": {"port": {"type": "string", "description": "Port name"}},
            "required": ["port"],
        },
    },
}]

messages = [{"role": "user", "content": "Is Chennai port open?"}]
first = client.chat.completions.create(
    model=MODEL, messages=messages, tools=tools, tool_choice="auto"
)
msg = first.choices[0].message

if msg.tool_calls:
    messages.append(msg)
    for call in msg.tool_calls:
        args = json.loads(call.function.arguments)
        result = get_port_status(**args)
        messages.append({
            "role": "tool",
            "tool_call_id": call.id,
            "name": call.function.name,
            "content": result,
        })
    final = client.chat.completions.create(model=MODEL, messages=messages)
    print(final.choices[0].message.content)
else:
    print("NO TOOL CALL, model answered directly")
    print(msg.content)