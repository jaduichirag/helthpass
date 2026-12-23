import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useAuth } from "../auth";
import { PageTitle, ROLE_LABEL } from "../components";
import { GUIDES, FAQ } from "../guides";

// Step-by-step guides for the signed-in role, plus common questions.
export function Help() {
  const { session } = useAuth();
  const loc = useLocation();
  const guides = GUIDES[session?.role] || [];
  const [open, setOpen] = useState(() => loc.hash.slice(1) || guides[0]?.[0]);
  const [query, setQuery] = useState("");

  useEffect(() => {
    const id = loc.hash.slice(1);
    if (id) {
      setOpen(id);
      setTimeout(() => document.getElementById(`g-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    }
  }, [loc.hash]);

  const q = query.trim().toLowerCase();
  const shown = q
    ? guides.filter(([, title, steps, tip]) => [title, ...steps, tip || ""].join(" ").toLowerCase().includes(q))
    : guides;

  return (
    <>
      <PageTitle title="Help" />
      <p className="muted" style={{ marginTop: -6 }}>
        Guides for {ROLE_LABEL[session?.role]?.toLowerCase() || "your account"}s: what to do, step by step.
      </p>
      <input className="help-search" placeholder="Search the guides, e.g. OTP, prescription, revoke…"
        value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="help-grid">
        <div className="help-list">
          {shown.map(([id, title, steps, tip]) => {
            const isOpen = q ? true : open === id;
            return (
              <section key={id} id={`g-${id}`} className={`card help-item ${isOpen ? "open" : ""}`}>
                <button className="help-q" onClick={() => setOpen(isOpen && !q ? null : id)} aria-expanded={isOpen}>
                  <b>{title}</b><span>{isOpen ? "−" : "+"}</span>
                </button>
                {isOpen && (
                  <div className="help-a">
                    <ol>{steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
                    {tip && <div className="help-tip"><b>Tip:</b> {tip}</div>}
                  </div>
                )}
              </section>
            );
          })}
          {!shown.length && <div className="list-empty">No guide matches “{query}”.</div>}
        </div>
        <aside className="side-stack">
          <div className="card">
            <h3>Common questions</h3>
            <dl className="faq-mini">
              {FAQ.map(([qq, a]) => (<div key={qq}><dt>{qq}</dt><dd>{a}</dd></div>))}
            </dl>
          </div>
          <div className="card">
            <h3>Still stuck?</h3>
            <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>
              Hospital staff: ask your hospital admin first. Everyone else: contact the CareMyBit team with your ID and a
              screenshot. We will never ask for your OTP or password.
            </p>
          </div>
        </aside>
      </div>
    </>
  );
}
