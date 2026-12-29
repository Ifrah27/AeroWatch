import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Send } from "lucide-react";
import { FrameView, PageHead } from "../components.jsx";
import { api, cap } from "../lib.js";
import { useStore } from "../store.js";

const EXAMPLES = {
  patrol: ["What objects were in the video?", "Show all truck events", "What happened at the academy entrance?",
    "Which alert matters most and what should I do?"],
  drill: ["What happened at midnight?", "How many times did the blue truck come?", "Was there a fire?",
    "What should the guard do first?"],
};

const inline = (s) => s.split(/(\*\*[^*]+\*\*)/g).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : p));

function Rich({ text }) {
  const blocks = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const item = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)/);
    if (item) {
      const kind = /^\d/.test(line) ? "ol" : "ul";
      if (blocks.at(-1)?.kind === kind) blocks.at(-1).items.push(item[1]);
      else blocks.push({ kind, items: [item[1]] });
    } else if (/^#+ /.test(line)) blocks.push({ kind: "h4", text: line.replace(/^#+ /, "").replaceAll("**", "") });
    else blocks.push({ kind: "p", text: line });
  }
  return blocks.map((b, i) => {
    const Tag = b.kind;
    return <Tag key={i}>{b.items ? b.items.map((t, j) => <li key={j}>{inline(t)}</li>) : inline(b.text)}</Tag>;
  });
}

export default function Assistant() {
  const { chat, setChat, scenario, byId, openFrame, meta, data } = useStore();
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState(params.get("q") || "");
  const [error, setError] = useState("");
  const end = useRef(null);
  const busy = chat.at(-1)?.role === "user";

  useEffect(() => { if (chat.length) end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [chat.length]);

  const ask = async (question) => {
    question = question.trim();
    if (!question || busy) return;
    const history = chat.slice(-10).map(({ role, content }) => ({ role, content: content.slice(0, 4000) }));
    setText(""); setError("");
    if (params.get("q")) setParams({}, { replace: true });
    setChat((c) => [...c, { role: "user", content: question }]);
    try {
      const r = await api(`/${scenario}/ask`, { question, history });
      setChat((c) => [...c, { role: "assistant", content: r.text, meta: r }]);
    } catch (e) {
      setChat((c) => c.slice(0, -1));
      setError(e.message); setText(question);
    }
  };

  return <>
    <PageHead title="Assistant" sub={meta.provider === "local" ? "No API key is set, so answers come from keyword matching." : null}>
      {chat.length > 0 && <button className="btn" disabled={busy} onClick={() => setChat([])}>Clear chat</button>}
    </PageHead>
    <div className="chat panel">
      <div className="chat-log" aria-live="polite">
        {!chat.length && <div className="chat-start">
          <p className="lead">{data.summary}</p>
          <div className="examples">{EXAMPLES[scenario].map((x) => <button key={x} className="btn" onClick={() => ask(x)}>{x}</button>)}</div>
        </div>}
        {chat.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === "user" ? <p>{m.content}</p> : <>
              <Rich text={m.content} />
              {m.meta.frame_ids.some((id) => byId[id]) && <div className="msg-frames">
                {m.meta.frame_ids.filter((id) => byId[id]).map((id) => (
                  <button key={id} onClick={() => openFrame(id)}>
                    <FrameView frame={byId[id]} thumb outline={false} />
                    <span>{byId[id].clock} {cap(byId[id].location)}</span>
                  </button>))}
              </div>}
              {m.meta.tools.length > 0 && <small className="muted">Tools used: {[...new Set(m.meta.tools)].map((t) => t.replaceAll("_", " ")).join(", ")}</small>}
            </>}
          </div>
        ))}
        {busy && <div className="msg assistant muted">Checking the patrol index…</div>}
        <div ref={end} />
      </div>
      {error && <p className="error">{error}</p>}
      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
        <input autoFocus maxLength={500} aria-label="Question" placeholder="Ask about this patrol" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn primary" disabled={busy || !text.trim()}><Send size={16} /> Ask</button>
      </form>
    </div>
  </>;
}
