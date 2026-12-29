import ast, json, operator, os
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from flask import Flask, request

app = Flask(__name__)
# Online: the key comes from the server settings. On your computer: from key.txt
KEY = os.environ.get("OPENROUTER_API_KEY") or open("key.txt").read().strip()

# ---------- TOOLS ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod,
       ast.USub: operator.neg, ast.Pow: operator.pow}

def solve(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp):
        a, b = solve(node.left), solve(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1000000):
            raise ValueError("number too big")
        return OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp):
        return OPS[type(node.op)](solve(node.operand))
    raise ValueError("not maths")

def calculator(expression=""):
    return str(solve(ast.parse(expression[:100], mode="eval").body))

def clock():
    return datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A, %d %B %Y, %I:%M %p IST")

def wikipedia(topic=""):
    r = requests.get("https://en.wikipedia.org/w/api.php", timeout=20,
        headers={"User-Agent": "MalliAgent/1.0 (student project)"},
        params={"action": "query", "format": "json", "generator": "search",
                "gsrsearch": topic, "gsrlimit": 1, "prop": "extracts",
                "exintro": 1, "explaintext": 1})
    pages = r.json().get("query", {}).get("pages", {})
    return next(iter(pages.values()))["extract"][:1500] if pages else "Nothing found"

TOOLS = {"calculator": calculator, "clock": clock, "wikipedia": wikipedia}

def describe(name, text, arg=None):
    props = {arg: {"type": "string"}} if arg else {}
    return {"type": "function", "function": {"name": name, "description": text,
            "parameters": {"type": "object", "properties": props,
                           "required": list(props)}}}

SPECS = [describe("calculator", "Solve maths like 458*72", "expression"),
         describe("clock", "Current date and time in India"),
         describe("wikipedia", "Look up facts about a topic", "topic")]

SYSTEM = """You are Malli, a friendly and honest AI agent for students.
Reply in the same language the user uses. Use simple words.
Keep answers short unless asked for more. Give one example when it helps.
Use your tools for maths, date or time, and facts. Say when you are not sure."""
# ---------- AGENT LOOP: think, use a tool, then answer ----------
def run_agent(history):
    messages = [{"role": "system", "content": SYSTEM}] + history
    used = []
    for step in range(5):
        r = requests.post("https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": "Bearer " + KEY},
            json={"model": "openrouter/free", "messages": messages, "tools": SPECS},
            timeout=90)
        msg = r.json()["choices"][0]["message"]
        if not msg.get("tool_calls"):
            return msg.get("content") or "Please ask again.", used
        messages.append(msg)
        for call in msg["tool_calls"]:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
                result = TOOLS[name](**args)
                used.append(name)
            except Exception as e:
                result = "Tool error: " + str(e)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
    return "That was too hard. Try a simpler question.", used

# ---------- WEB PAGE ----------
PAGE = """<!doctype html>
<head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Malli</title>
<meta name="google-site-verification" content="qzCT0rDN3KJy0XWAe9cHh_Arpw3_UWMQZFH9gndbimE" />
<style>
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#33141f;font-family:system-ui,sans-serif}
header{position:sticky;top:0;padding:16px;text-align:center;color:#33141f;
  background:linear-gradient(90deg,#ff8ab5,#ffa63d);font-size:24px;font-weight:800}
#chat{max-width:600px;margin:auto;padding:12px 12px 100px}
.me,.ai{padding:12px 16px;border-radius:18px;margin:10px 0;white-space:pre-wrap;line-height:1.5}
.me{background:#ffd9e8;margin-left:48px}
.ai{background:#fff2e2;border:2px solid #ffa63d;margin-right:32px}
#bar{position:fixed;bottom:0;left:0;right:0;max-width:600px;margin:auto;
  display:flex;gap:8px;padding:12px;background:#fff}
#q{flex:1;min-width:0;font-size:16px;padding:12px 16px;border:2px solid #ff8ab5;border-radius:24px}
#send{border:0;border-radius:24px;padding:0 20px;font-weight:700;background:#ffa63d;color:#33141f}
</style></head><body>
<header>Malli</header>
<div id="chat"><div class="ai">Hi! I am Malli. Ask me anything.</div></div>
<div id="bar">
  <input id="q" placeholder="Message Malli" maxlength="1000">
  <button id="send">Send</button>
</div>
<script>
const $ = id => document.getElementById(id);
let history = [];
function bubble(text, who) {
  const d = document.createElement("div");
  d.className = who;
  d.textContent = text;
  $("chat").appendChild(d);
  d.scrollIntoView({block: "center"});
  return d;
}
async function ask() {
  const text = $("q").value.trim();
  if (!text || $("send").disabled) return;
  $("q").value = "";
  $("send").disabled = true;
  bubble(text, "me");
  const wait = bubble("Thinking...", "ai");
  history.push({role: "user", content: text});
  try {
    const r = await fetch("/ask", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(history.slice(-9))});
    const data = await r.json();
    wait.textContent = data.answer;
    if (data.ok) history.push({role: "assistant", content: data.answer});
    else history.pop();
  } catch (e) {
    wait.textContent = "Could not connect. Try again.";
    history.pop();
  }
  $("send").disabled = false;
}
$("send").onclick = ask;
$("q").onkeydown = e => { if (e.key === "Enter") ask(); };
function save() {
  localStorage.setItem("malli", JSON.stringify(history.slice(-30)));
}
history = JSON.parse(localStorage.getItem("malli") || "[]");
history.forEach(m => bubble(m.content, m.role === "user" ? "me" : "ai"));
const go = async () => { await ask(); save(); };
$("send").onclick = go;
$("q").onkeydown = e => { if (e.key === "Enter") go(); };
const fresh = document.createElement("button");
fresh.textContent = "New chat";
fresh.style.cssText = "float:right;font-size:14px";
fresh.onclick = () => { localStorage.removeItem("malli"); location.reload(); };
document.querySelector("header").appendChild(fresh);
</script>"""

@app.route("/")
def home():
    return PAGE

@app.route("/sitemap.xml")
def sitemap():
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://malli-agent.onrender.com/</loc></url></urlset>'
    return xml, 200, {"Content-Type": "application/xml"}
def ask():
    try:
        history = [{"role": "assistant" if m["role"] == "assistant" else "user",
                    "content": str(m["content"])[:3000]} for m in request.get_json()[-9:]]
        answer, used = run_agent(history)
        if used:
            answer += "\n\n(Tools used: " + ", ".join(used) + ")"
        return {"ok": True, "answer": answer}
    except Exception as e:
        print(e)
        return {"ok": False, "answer": "Malli is busy now. Please try again in a minute."}

if __name__ == "__main__":
    app.run()
