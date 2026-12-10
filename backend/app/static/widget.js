/* Agent Builder chat widget.
 * <script src="https://your-server/widget.js" data-agent="AGENT_ID" data-key="API_KEY"
 *         data-title="Ask HR" data-color="#4f46e5" data-greeting="Hi! How can I help?" async></script>
 * Use a key restricted to this agent and to your site's origin (Publish → API keys).
 */
(function () {
  var script = document.currentScript;
  if (!script) return;
  var AGENT = script.getAttribute("data-agent");
  var KEY = script.getAttribute("data-key");
  var API = script.getAttribute("data-api") || new URL(script.src).origin;
  var COLOR = script.getAttribute("data-color") || "#4f46e5";
  var TITLE = script.getAttribute("data-title") || "";
  var GREETING = script.getAttribute("data-greeting") || "Hi! How can I help?";
  if (!AGENT || !KEY) {
    console.warn("[agent-builder widget] data-agent and data-key are required");
    return;
  }
  var STORE = "ab-widget-conv-" + AGENT;
  var convId = null;
  try { convId = localStorage.getItem(STORE); } catch (e) {}

  var host = document.createElement("div");
  host.setAttribute("data-agent-builder-widget", "");
  document.body.appendChild(host);
  var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

  root.innerHTML =
    "<style>" +
    ":host{all:initial}*{box-sizing:border-box;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}" +
    ".btn{position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;border:0;cursor:pointer;background:" + COLOR + ";color:#fff;box-shadow:0 6px 24px rgba(0,0,0,.2);display:flex;align-items:center;justify-content:center;z-index:2147483646}" +
    ".panel{position:fixed;right:20px;bottom:88px;width:min(380px,calc(100vw - 40px));height:min(560px,calc(100vh - 120px));background:#fff;color:#18181b;border-radius:16px;box-shadow:0 12px 48px rgba(0,0,0,.22);display:none;flex-direction:column;overflow:hidden;z-index:2147483647}" +
    ".panel.open{display:flex}" +
    ".head{background:" + COLOR + ";color:#fff;padding:14px 16px;display:flex;align-items:center;gap:8px}" +
    ".head b{flex:1;font-size:15px}.head button{background:none;border:0;color:#fff;cursor:pointer;font-size:13px;opacity:.85}" +
    ".msgs{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px;background:#fafafa}" +
    ".m{max-width:85%;padding:9px 12px;border-radius:14px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-wrap:break-word}" +
    ".u{align-self:flex-end;background:" + COLOR + ";color:#fff;border-bottom-right-radius:4px}" +
    ".a{align-self:flex-start;background:#fff;border:1px solid #e4e4e7;border-bottom-left-radius:4px}" +
    ".a a{color:" + COLOR + "}.a code{background:#f4f4f5;padding:1px 4px;border-radius:4px;font-size:12px}" +
    ".err{align-self:center;color:#b91c1c;font-size:12px}" +
    ".typing{align-self:flex-start;color:#71717a;font-size:12px}" +
    "form{display:flex;gap:8px;padding:10px;border-top:1px solid #e4e4e7;background:#fff}" +
    "textarea{flex:1;resize:none;border:1px solid #d4d4d8;border-radius:10px;padding:9px 10px;font-size:14px;max-height:120px;outline:none}" +
    "textarea:focus{border-color:" + COLOR + "}" +
    "form button{border:0;border-radius:10px;background:" + COLOR + ";color:#fff;padding:0 14px;cursor:pointer;font-weight:600}" +
    "form button:disabled{opacity:.5;cursor:default}" +
    ".foot{text-align:center;font-size:10px;color:#a1a1aa;padding:0 0 6px;background:#fff}" +
    "</style>" +
    '<button class="btn" aria-label="Open chat"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg></button>' +
    '<div class="panel" role="dialog" aria-label="Chat">' +
    '<div class="head"><b></b><button class="new" title="New conversation">New</button><button class="close" aria-label="Close">✕</button></div>' +
    '<div class="msgs" aria-live="polite"></div>' +
    '<form><textarea rows="1" placeholder="Type a message…"></textarea><button type="submit">Send</button></form>' +
    '<div class="foot">Powered by Agent Builder</div></div>';

  var $ = function (s) { return root.querySelector(s); };
  var panel = $(".panel"), msgs = $(".msgs"), input = $("textarea"), send = $("form button"), title = $(".head b");
  title.textContent = TITLE || "Chat";

  function headers() {
    return { "Content-Type": "application/json", Authorization: "Bearer " + KEY, "X-Agent-Builder-Widget": "1" };
  }
  if (!TITLE) {
    fetch(API + "/v1/agents/" + AGENT + "/info", { headers: headers() })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (a) { if (a && a.name) title.textContent = a.name; })
      .catch(function () {});
  }

  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; });
  }
  function format(text) {
    return escapeHtml(text)
      .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  }
  function bubble(cls, text) {
    var d = document.createElement("div");
    d.className = "m " + cls;
    d.innerHTML = cls === "a" ? format(text) : escapeHtml(text);
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }
  function note(cls, text) {
    var d = document.createElement("div");
    d.className = cls;
    d.textContent = text;
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }
  function clearView() {
    msgs.innerHTML = "";
    bubble("a", GREETING);
  }
  function reset() {
    convId = null;
    try { localStorage.removeItem(STORE); } catch (e) {}
    clearView();
  }
  clearView();
  if (convId) {  // continue the previous conversation on this site
    fetch(API + "/v1/agents/" + AGENT + "/conversations/" + convId, { headers: headers() })
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (list) {
        list.forEach(function (m) {
          if (m.role === "user") bubble("u", m.content);
          else if (m.role === "assistant" && m.content) bubble("a", m.content);
        });
      })
      .catch(function () { convId = null; try { localStorage.removeItem(STORE); } catch (e) {} });
  }

  $(".btn").onclick = function () { panel.classList.toggle("open"); if (panel.classList.contains("open")) input.focus(); };
  $(".close").onclick = function () { panel.classList.remove("open"); };
  $(".new").onclick = reset;
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("form").requestSubmit(); }
  });

  $("form").onsubmit = function (e) {
    e.preventDefault();
    var text = input.value.trim();
    if (!text || send.disabled) return;
    input.value = "";
    send.disabled = true;
    bubble("u", text);
    var typing = note("typing", "…");
    var answer = null, acc = "";
    fetch(API + "/v1/agents/" + AGENT + "/chat", {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({ message: text, conversation_id: convId, stream: true }),
    })
      .then(function (res) {
        if (!res.ok) return res.json().then(function (b) { throw new Error(b.detail || res.statusText); }, function () { throw new Error(res.statusText); });
        var reader = res.body.getReader(), decoder = new TextDecoder(), buf = "";
        function pump() {
          return reader.read().then(function (r) {
            if (r.done) return;
            buf += decoder.decode(r.value, { stream: true });
            var i;
            while ((i = buf.indexOf("\n\n")) !== -1) {
              var block = buf.slice(0, i); buf = buf.slice(i + 2);
              var ev = "", data = "";
              block.split("\n").forEach(function (l) {
                if (l.indexOf("event:") === 0) ev = l.slice(6).trim();
                else if (l.indexOf("data:") === 0) data += l.slice(5).trim();
              });
              if (!data) continue;
              var d = JSON.parse(data);
              if (ev === "conversation") { convId = d.id; try { localStorage.setItem(STORE, convId); } catch (x) {} }
              else if (ev === "token") {
                if (!answer) { typing.remove(); answer = bubble("a", ""); }
                acc += d.text; answer.innerHTML = format(acc); msgs.scrollTop = msgs.scrollHeight;
              } else if (ev === "error") { note("err", d.message); }
              else if (ev === "approval") { note("err", "This action needs approval in Agent Builder."); }
            }
            return pump();
          });
        }
        return pump();
      })
      .catch(function (err) { note("err", "Error: " + err.message); })
      .then(function () { if (typing.parentNode) typing.remove(); send.disabled = false; input.focus(); });
  };
})();
