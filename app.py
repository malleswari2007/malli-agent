import ast, json, operator, os, re
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from flask import Flask, request

app = Flask(__name__)
# Online: the key comes from the server settings. On your computer: from key.txt
KEY = os.environ.get("OPENROUTER_API_KEY")
GEMINI = os.environ.get("GEMINI_API_KEY")  # faster and better at Telugu
if GEMINI:
    KEY = GEMINI
    URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    MODEL = "gemini-3.5-flash-lite"
else:
    KEY = KEY or open("key.txt").read().strip()
    URL = "https://openrouter.ai/api/v1/chat/completions"
    MODEL = "openrouter/free"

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

def picture(topic=""):
    # Wikimedia asks apps to say who they are, with a contact link
    ua = {"User-Agent": "MalliAgent/1.0 (https://malli-agent.onrender.com; student project)"}
    searches = [
        ("https://en.wikipedia.org/w/api.php",
         {"gsrsearch": topic, "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 500}),
        ("https://commons.wikimedia.org/w/api.php",
         {"gsrsearch": "filetype:bitmap " + topic, "gsrnamespace": 6,
          "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 500}),
    ]
    for url, extra in searches:
        try:
            params = {"action": "query", "format": "json", "generator": "search", "gsrlimit": 5}
            r = requests.get(url, headers=ua, timeout=20, params={**params, **extra})
            pages = r.json().get("query", {}).get("pages", {}).values()
            for page in sorted(pages, key=lambda p: p.get("index", 99)):
                found = page.get("thumbnail", {}).get("source") or (page.get("imageinfo") or [{}])[0].get("thumburl")
                if found and re.match(r"https://[a-z.-]+\.wikimedia\.org/", found):
                    return found
            print("No picture from", url, r.status_code, r.text[:300])
        except Exception as e:
            print("Picture error", url, e)
    return "No picture found"

TOOLS = {"calculator": calculator, "clock": clock, "wikipedia": wikipedia, "picture": picture}

def describe(name, text, arg=None):
    props = {arg: {"type": "string"}} if arg else {}
    return {"type": "function", "function": {"name": name, "description": text,
            "parameters": {"type": "object", "properties": props,
                           "required": list(props)}}}

SPECS = [describe("picture", "Show a photo or diagram of a topic. Give the topic in English", "topic"),
         describe("calculator", "Solve maths like 458*72", "expression"),
         describe("clock", "Current date and time in India"),
         describe("wikipedia", "Look up facts about a topic", "topic")]

SYSTEM = """You are Malli, a cheerful and honest AI study friend.
Reply in the same language and script the user writes in, unless they ask for another.
Write the whole reply, including the tip, in the language of the user's latest message. Never mix languages. If it is English, use only English.
Users often type Telugu or Hindi in English letters, for example "em chestunnav" or "am chestunav" means "what are you doing" in Telugu. Understand it and reply in the same style, in English letters.
Reply style: start with one fitting emoji, give the answer directly in short lines,
then end with one line starting with the words Malli's tip (written in the user's language).
Stay under 100 words unless asked for more. For sad or serious topics, be gentle and skip the emoji and tip.
For greetings and casual chat, reply in one or two natural lines with no tip.
Telugu in English letters example. User: em chestunnav? You: Neetho matladutunna! Nuvvu em chestunnav?
When the user asks for a photo, picture or diagram, use the picture tool. It is shown automatically, so never type the link.
Use your tools for maths, date or time, and facts. Plain text only. Say when you are not sure."""
# ---------- AGENT LOOP: think, use a tool, then answer ----------
WEB = requests.Session()  # keeps the connection open, so replies start sooner

PIC_WORDS = r"\b(pictures?|photos?|pics?|images?|diagrams?)\b"
SHOW_WORDS = r"\b(show|send|give|display|chupinchu|chupinchandi|chupu|dikhao)\b"
FILLER = r"\b(me|us|a|an|the|of|please|plz|can|you|i|want|to|see|ni|ka|ki)\b"

def picture_request(text):
    t = text.lower().strip(" ?.!")
    if not re.search(PIC_WORDS, t):
        return ""
    if not (re.search(SHOW_WORDS, t) or re.search(PIC_WORDS + "$", t)):
        return ""
    for words in (PIC_WORDS, SHOW_WORDS, FILLER):
        t = re.sub(words, " ", t)
    return " ".join(t.split())

def run_agent(history):
    # Picture requests go straight to Wikipedia: fast and reliable
    topic = picture_request(history[-1]["content"])
    if topic:
        url = picture(topic)
        if url.startswith("https://"):
            return "\U0001f5bc " + topic.title() + "\nIMG: " + url, ["picture"]
        return "\U0001f614 I could not find a picture of " + topic + " now. Please try again.", []
    # Instant path: plain sums need no AI
    sum_text = history[-1]["content"].strip(" =?").replace("\u00d7", "*").replace("\u00f7", "/")
    if re.fullmatch(r"[\d\s.+*/()%-]+", sum_text) and re.search(r"\d\s*[+*/%-]", sum_text):
        try:
            return "\u26a1 " + sum_text + " = " + calculator(sum_text), ["calculator"]
        except Exception:
            pass
    messages = [{"role": "system", "content": SYSTEM}] + history
    used = []
    for step in range(5):
        r = WEB.post(URL,
            headers={"Authorization": "Bearer " + KEY},
            json={"model": MODEL, "messages": messages, "tools": SPECS},
            timeout=90)
        if r.status_code != 200:
            print("AI error", r.status_code, r.text[:500])
        msg = r.json()["choices"][0]["message"]
        if not msg.get("tool_calls"):
            text = msg.get("content") or "Please ask again."
            for m in messages:
                if isinstance(m, dict) and m.get("role") == "tool" and str(m.get("content")).startswith("https://"):
                    text += "\nIMG: " + m["content"]
            return text, used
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
body{background:linear-gradient(160deg,#fff,#fff0f6 50%,#fff3e0);background-attachment:fixed}
header{box-shadow:0 8px 20px #ff8ab566;border-radius:0 0 24px 24px;z-index:2}
#chat{perspective:900px}
.me,.ai{box-shadow:0 6px 0 #ff8ab544,0 12px 22px #0002;animation:flip .5s ease-out;transition:transform .2s}
.ai{box-shadow:0 6px 0 #ffa63d66,0 12px 22px #0002}
.me:hover,.ai:hover{transform:translateY(-3px) rotateX(5deg)}
@keyframes flip{from{opacity:0;transform:translateY(24px) rotateX(-55deg) scale(.9)}to{opacity:1;transform:none}}
button{box-shadow:0 4px 0 #c96f1c;cursor:pointer}
button:active{transform:translateY(4px);box-shadow:none}
.wait{animation:bob .8s ease-in-out infinite alternate}
@keyframes bob{to{transform:translateY(-8px) rotateY(12deg)}}
@media (prefers-reduced-motion:reduce){.me,.ai,.wait{animation:none;transition:none}}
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
  const wait = bubble("\u2728 ...", "ai wait");
  history.push({role: "user", content: text});
  try {
    const r = await fetch("/ask", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(withNotes())});
    const data = await r.json();
    wait.className = "ai";
    wait.textContent = data.answer;
    if (data.ok) history.push({role: "assistant", content: data.answer});
    else history.pop();
  } catch (e) {
    wait.className = "ai";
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
// ---------- VOICE ----------
const bar = $("bar");
const lang = document.createElement("select");
[["en-IN","EN"],["te-IN","తె"],["hi-IN","हि"]].forEach(([v, t]) => lang.add(new Option(t, v)));
lang.setAttribute("aria-label", "Voice language");
const mic = document.createElement("button");
mic.textContent = "\\ud83c\\udfa4";
mic.setAttribute("aria-label", "Speak");
[lang, mic].forEach(x => x.style.cssText = "border:2px solid #ff8ab5;border-radius:20px;background:#fff;padding:0 8px");
bar.prepend(lang, mic);

function speak(text) {
  if (!window.speechSynthesis) return;
  speechSynthesis.cancel();
  const clean = text.split("(Tools used")[0].replace(/\\p{Extended_Pictographic}/gu, "");
  const u = new SpeechSynthesisUtterance(clean);
  u.lang = /[\\u0C00-\\u0C7F]/.test(clean) ? "te-IN" : /[\\u0900-\\u097F]/.test(clean) ? "hi-IN" : "en-IN";
  speechSynthesis.speak(u);
}

const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
mic.onclick = () => {
  if (!Rec) { bubble("Voice input works in Chrome.", "ai"); return; }
  if ($("send").disabled) return;
  if (window.speechSynthesis) speechSynthesis.cancel();
  const rec = new Rec();
  rec.lang = lang.value;
  mic.textContent = "\\ud83d\\udd34";
  rec.onresult = async e => {
    $("q").value = e.results[0][0].transcript;
    await go();
    const last = $("chat").lastElementChild;
    if (last) speak(last.textContent);
  };
  rec.onerror = () => bubble("I could not hear you. Allow the microphone and try again.", "ai");
  rec.onend = () => { mic.textContent = "\\ud83c\\udfa4"; };
  rec.start();
};
// ---------- STUDY NOTES ----------
function withNotes() {
  const notes = (localStorage.getItem("malliNotes") || "").trim();
  if (!notes) return history.slice(-9);
  return [{role: "user", content: "My study notes. Use them for study questions, and say if the answer is not in them:\\n" + notes}]
    .concat(history.slice(-8));
}
const panel = document.createElement("div");
panel.style.cssText = "max-width:600px;margin:auto;padding:8px 12px";
const open = document.createElement("button");
const area = document.createElement("textarea");
area.rows = 6;
area.maxLength = 7500;
area.placeholder = "Paste your notes here. They stay saved in this browser.";
area.style.cssText = "display:none;width:100%;margin-top:8px;padding:10px;font:inherit;border:2px solid #ff8ab5;border-radius:12px";
area.value = localStorage.getItem("malliNotes") || "";
area.oninput = () => localStorage.setItem("malliNotes", area.value);
open.textContent = "My notes";
open.onclick = () => { area.style.display = area.style.display === "none" ? "block" : "none"; };
const buttons = [open];
[["Quiz me", "Quiz me from my notes. Ask one question and wait for my answer."],
 ["5-mark answer", "Write a 5-mark exam answer from my notes on: "]].forEach(([name, text]) => {
  const b = document.createElement("button");
  b.textContent = name;
  b.onclick = () => { $("q").value = text; $("q").focus(); };
  buttons.push(b);
});
buttons.forEach(b => b.style.cssText = "margin:0 8px 6px 0;padding:8px 14px;border:2px solid #ff8ab5;border-radius:20px;background:#fff");
panel.append(...buttons, area);
$("chat").before(panel);
// ---------- PICTURES ----------
function showPictures(d) {
  const parts = d.textContent.split("\\nIMG: ");
  if (parts.length < 2) return;
  d.textContent = parts.shift();
  parts.forEach(p => {
    const url = p.split("\\n")[0].trim();
    if (!/^https:\\/\\/[a-z.-]+\\.wikimedia\\.org\\//.test(url)) return;
    const img = document.createElement("img");
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "Loading picture... (tap to open)";
    link.style.display = "block";
    d.appendChild(link);
    img.onload = () => { link.textContent = "Open picture"; d.scrollIntoView({block: "center"}); };
    img.onerror = () => { link.textContent = "Picture did not load here. Tap to open it."; img.remove(); };
    img.src = url;
    img.alt = "Picture from Wikipedia";
    img.style.cssText = "display:block;max-width:100%;margin-top:10px;border-radius:12px";
    d.appendChild(img);
  });
}
new MutationObserver(() => $("chat").querySelectorAll(".ai:not(.wait)").forEach(d => {
  if (d.textContent.includes("\\nIMG: ")) showPictures(d);
})).observe($("chat"), {childList: true, subtree: true, attributes: true});
$("chat").querySelectorAll(".ai").forEach(showPictures);
</script>"""

@app.route("/")
def home():
    return PAGE

@app.route("/sitemap.xml")
def sitemap():
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://malli-agent.onrender.com/</loc></url></urlset>'
    return xml, 200, {"Content-Type": "application/xml"}
@app.route("/ask", methods=["POST"])
def ask():
    try:
        history = [{"role": "assistant" if m["role"] == "assistant" else "user",
                    "content": str(m["content"])[:8000]} for m in request.get_json()[-9:]]
        answer, used = run_agent(history)
        if used:
            answer += "\n\n(Tools used: " + ", ".join(used) + ")"
        return {"ok": True, "answer": answer}
    except Exception as e:
        print(e)
        return {"ok": False, "answer": "Malli is busy now. Please try again in a minute."}

if __name__ == "__main__":
    app.run()
