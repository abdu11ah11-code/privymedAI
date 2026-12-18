// Public landing page (landing redesign, 2026-12-06).
// Honesty rules: the example note is synthetic; the detections shown are the real output of
// the hybrid and regex systems on it (checked against /api/redact); every score comes from
// reports/eval/final/m8_final.json (tests/test_landing_numbers.py); screenshots are of the
// running app (web/src/assets/landing).
import { IS_STATIC } from "./backend";
import { ArrowRight, ArrowDown, Check, Minus } from "lucide-react";
import { useEffect } from "react";
import { Link, useSearchParams } from "react-router";
import policyShot from "./assets/landing/policy.webp";
import reviewShot from "./assets/landing/review.webp";
import { REPO } from "./layouts";

const NOTE = "Ayesha Khan, 46, was seen at Margalla Teaching Hospital on 14 March 2025 by Dr. Imran Malik. Chest pain resolved and troponin was negative. Follow-up in two weeks; call 0321-7784512.";
// Real hybrid output on NOTE (label mode).
const HYBRID: Array<[string, string]> = [
  ["Ayesha Khan", "PATIENT"], ["Margalla Teaching Hospital", "HOSPITAL"], ["14 March 2025", "DATE"],
  ["Imran Malik", "STAFF"], ["0321-7784512", "PHONE"],
];
// Real regex output on NOTE: the patient name has no cue word, so the rules miss it.
const REGEX = HYBRID.filter(([v]) => v !== "Ayesha Khan");

type Piece = { text: string; label?: string };
function pieces(found: Array<[string, string]>): Piece[] {
  const hits = found.map(([v, label]) => ({ start: NOTE.indexOf(v), end: NOTE.indexOf(v) + v.length, label })).sort((a, b) => a.start - b.start);
  const out: Piece[] = [];
  let pos = 0;
  for (const h of hits) {
    if (h.start > pos) out.push({ text: NOTE.slice(pos, h.start) });
    out.push({ text: NOTE.slice(h.start, h.end), label: h.label });
    pos = h.end;
  }
  if (pos < NOTE.length) out.push({ text: NOTE.slice(pos) });
  return out;
}

function Marked({ found, missed }: { found: Array<[string, string]>; missed?: string }) {
  return (
    <p className="lp-note">
      {pieces(found).map((p, i) => {
        if (p.label) return <mark key={i} className={`lp-ent ent-${p.label}`}><span className="sr-label">[{p.label}: </span>{p.text}<span className="sr-label">]</span></mark>;
        if (missed && p.text.includes(missed)) {
          const [a, b] = p.text.split(missed);
          return <span key={i}>{a}<span className="lp-missed">{missed}<span className="sr-label"> (missed)</span></span>{b}</span>;
        }
        return <span key={i}>{p.text}</span>;
      })}
    </p>
  );
}

function Redacted() {
  return (
    <p className="lp-note">
      {pieces(HYBRID).map((p, i) => (p.label ? <span key={i} className={`lp-tok tok-${p.label}`}>{p.label}</span> : <span key={i}>{p.text}</span>))}
    </p>
  );
}

function HeroDemo() {
  return (
    <figure className="lp-demo" aria-label="Example: a synthetic note before and after redaction">
      <div className="lp-demo-head">
        <span>Discharge note</span>
        <span className="lp-chip">Synthetic example</span>
      </div>
      <div className="lp-demo-body">
        <div className="lp-demo-label">Detected by the hybrid system</div>
        <Marked found={HYBRID} />
        <ul className="lp-legend" aria-label="Entity types found">
          {HYBRID.map(([, l]) => <li key={l}><i className={`dot-${l}`} aria-hidden />{l.charAt(0) + l.slice(1).toLowerCase()}</li>)}
        </ul>
      </div>
      <div className="lp-demo-step" aria-hidden><ArrowDown size={15} /> Label policy applied</div>
      <div className="lp-demo-body lp-demo-out">
        <div className="lp-demo-label">Shared text</div>
        <Redacted />
      </div>
      <figcaption className="lp-demo-foot">Real output of the hybrid system on this invented note. Age and clinical findings are kept.</figcaption>
    </figure>
  );
}

// Strict F1 from the one-time final evaluation (E-012); tests/test_landing_numbers.py checks them.
export const FINAL_F1: Array<{ key: string; name: string; what: string; id: string; ood: string }> = [
  { key: "regex", name: "Regex rules", what: "Hand-written patterns and cue words for formatted values such as phone numbers, CNICs and dates.", id: "0.9071", ood: "0.5127" },
  { key: "presidio", name: "Microsoft Presidio", what: "spaCy named-entity recognition plus Presidio's recognisers, mapped to PrivyMed's nine types.", id: "0.6793", ood: "0.5305" },
  { key: "roberta", name: "RoBERTa token classifier", what: "RoBERTa-base fine-tuned on synthetic notes to tag each token with an entity type.", id: "0.9850", ood: "0.8074" },
  { key: "deberta", name: "DeBERTa token classifier", what: "DeBERTa-v3-base fine-tuned the same way; the most accurate system, and slower.", id: "0.9952", ood: "0.8515" },
  { key: "llm", name: "Local language model", what: "Qwen 3.5 4B run locally with a few-shot prompt, as a comparison.", id: "0.9301", ood: "0.8200" },
  { key: "hybrid", name: "Hybrid (the app's default; v1.0)", what: "RoBERTa plus three rules, each added to fix an error pattern measured on development data.", id: "0.9890", ood: "0.8318" },
];

const STEPS: Array<[string, string]> = [
  ["Input", "Paste or upload synthetic clinical-style text."],
  ["Detect", "A detection system marks names, dates, identifiers, contact details and places — nine entity types."],
  ["Apply policy", "The institute's policy sets which types are removed and how. Reviewers can correct detections first."],
  ["Redact", "Entities are masked, labelled or replaced with surrogates; every other character is kept."],
  ["Evaluate", "Each system is scored on frozen synthetic test sets, with confidence intervals."],
];

export function Home() {
  const [params] = useSearchParams();
  useEffect(() => {
    const id = params.get("s");
    if (id) document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  }, [params]);
  return (
    <div className="lp">
      <section className="lp-hero">
        <div className="container lp-hero-grid">
          <div className="lp-hero-copy">
            <p className="lp-kicker">Clinical text de-identification</p>
            <h1>Make clinical text safer to use for research.</h1>
            <p className="lp-lede">
              PrivyMed finds names, dates, identifiers and places in clinical notes and redacts them before the text is shared.
              It combines rule-based detection with a fine-tuned language model, and leaves the clinical content around them intact.
            </p>
            <div className="lp-actions">
              <Link className="btn btn-primary btn-lg" to="/demo">Explore the demo <ArrowRight size={16} aria-hidden /></Link>
              <Link className="btn btn-quiet btn-lg" to="/?s=how">How it works</Link>
            </div>
            <p className="lp-small">Open source research prototype, built and evaluated on synthetic data.</p>
          </div>
          <HeroDemo />
        </div>
      </section>

      <section className="lp-section" id="problem">
        <div className="container lp-split">
          <div>
            <p className="lp-kicker">The problem</p>
            <h2>Identifiers in clinical notes rarely come with a label.</h2>
            <p className="lp-body">
              A phone number or ID card number has a shape that a pattern can find. A patient's name in the middle of a sentence
              does not: nothing marks it except the way the sentence is written. Notes, letters and messages are full of these cases,
              and every missed value is a person who could be identified.
            </p>
            <p className="lp-body">
              On notes written in styles none of the systems had seen, regex rules reached a strict F1 of 0.513; the fine-tuned
              DeBERTa model reached 0.852.
            </p>
          </div>
          <div className="lp-compare">
            <div className="lp-compare-row">
              <div className="lp-compare-head"><span>Regex rules</span><span className="lp-count lp-count-warn">4 of 5 found</span></div>
              <Marked found={REGEX} missed="Ayesha Khan" />
              <p className="lp-compare-note">The patient name has no cue such as “Dr.” or “Patient:”, so the rules miss it.</p>
            </div>
            <div className="lp-compare-row">
              <div className="lp-compare-head"><span>Hybrid model</span><span className="lp-count">5 of 5 found</span></div>
              <Marked found={HYBRID} />
              <p className="lp-compare-note">The fine-tuned model reads context; the rules then fix its known errors.</p>
            </div>
            <p className="lp-source">Real outputs of both systems on the same synthetic sentence.</p>
          </div>
        </div>
      </section>

      <section className="lp-section" id="how">
        <div className="container">
          <div className="lp-head">
            <p className="lp-kicker">How it works</p>
            <h2>From raw note to shareable text in five steps.</h2>
          </div>
          <ol className="lp-steps">
            {STEPS.map(([t, d], i) => (
              <li key={t}>
                <span className="lp-step-n" aria-hidden>{i + 1}</span>
                <h3>{t}</h3>
                <p>{d}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="lp-section" id="technology">
        <div className="container">
          <div className="lp-head">
            <p className="lp-kicker">Technology</p>
            <h2>Six systems, compared on the same benchmark.</h2>
            <p className="lp-body">
              Strict F1 (exact boundaries and type) from one final run on two frozen synthetic test sets: 1,000 notes in familiar
              formats, and 201 notes written in styles no system had seen. These are results of detection model v1.0. The app now runs v2.0, a different model with 19 types chosen on
              a new held-out synthetic set, on the server, and v1.2 in this in-browser demo; neither has results on the test sets above.
            </p>
          </div>
          <div className="lp-tech" role="table" aria-label="Detection systems and final test scores">
            <div className="lp-tech-row lp-tech-th" role="row">
              <span role="columnheader">System</span>
              <span role="columnheader" className="num">Familiar formats</span>
              <span role="columnheader" className="num">Unseen styles</span>
            </div>
            {FINAL_F1.map((s) => (
              <div className={`lp-tech-row${s.key === "hybrid" ? " is-app" : ""}`} role="row" key={s.key}>
                <span role="rowheader"><strong>{s.name}</strong><small>{s.what}</small></span>
                <span role="cell" className="num" data-label="Familiar formats">{s.id}</span>
                <span role="cell" className="num" data-label="Unseen styles">{s.ood}</span>
              </div>
            ))}
          </div>
          <div className="lp-eval">
            <p>
              <strong>Entity-level evaluation.</strong> Each prediction must match a gold span's start, end and type. Scores carry
              95% bootstrap intervals, the share of PII characters left visible is reported next to them, and the test sets were
              used once, after every system was frozen.
            </p>
            <a href={`${REPO}/blob/main/docs/REPORT.md`} target="_blank" rel="noreferrer noopener">Read the results report <ArrowRight size={14} aria-hidden /></a>
          </div>
        </div>
      </section>

      <section className="lp-section lp-tint" id="product">
        <div className="container">
          <div className="lp-head">
            <p className="lp-kicker">Product</p>
            <h2>Review, correct and redact in one place.</h2>
          </div>
          <div className="lp-shots">
            <figure className="lp-shot lp-shot-main">
              <img src={reviewShot} alt="The redaction tool: detected entities beside the redacted text, with corrections applied" width={1232} height={582} loading="eager" />
              <figcaption><strong>Review.</strong> Add entities the model missed (here, a clinic name), remove false positives, then redact again with your corrections.</figcaption>
            </figure>
            <figure className="lp-shot lp-shot-side">
              <img src={policyShot} alt="Institute policy settings: entity types, replacement mode and detection system" width={944} height={905} loading="eager" />
              <figcaption><strong>Institute policy.</strong> Administrators choose what is redacted, how, and by which system.</figcaption>
            </figure>
          </div>
        </div>
      </section>

      <section className="lp-section" id="security">
        <div className="container">
          <div className="lp-head">
            <p className="lp-kicker">Security and privacy</p>
            <h2>Careful with text, and clear about its limits.</h2>
          </div>
          <div className="lp-two">
            <div>
              <h3>How PrivyMed handles text</h3>
              <ul className="lp-list">
                <li><Check size={16} aria-hidden /><span>Text you redact is processed in memory and never stored or written to logs. Dataset files that institutes upload are stored, and must be synthetic.</span></li>
                <li><Check size={16} aria-hidden /><span>Each institute sets one policy for its users: entity types, replacement mode and detection system.</span></li>
                <li><Check size={16} aria-hidden /><span>Five roles, from owner to viewer, enforced on the server.</span></li>
                <li><Check size={16} aria-hidden /><span>An audit log records every signed-in redaction as counts only, never text.</span></li>
                <li><Check size={16} aria-hidden /><span>{IS_STATIC ? "This demo runs the model inside your browser: text never leaves the device." : "On the static demo build, the model runs inside your browser."}</span></li>
              </ul>
            </div>
            <div>
              <h3>What it cannot promise</h3>
              <ul className="lp-list lp-list-limits">
                <li><Minus size={16} aria-hidden /><span>It is a research prototype for synthetic text. Do not use it with real patient data.</span></li>
                <li><Minus size={16} aria-hidden /><span>Automated detection misses things: even the best system left 1.0% of PII characters visible on unseen styles.</span></li>
                <li><Minus size={16} aria-hidden /><span>Redaction is not anonymisation. Rare conditions, ages and places can still point to a person.</span></li>
                <li><Minus size={16} aria-hidden /><span>No regulatory compliance or certification is claimed.</span></li>
              </ul>
            </div>
          </div>
          <Link className="lp-link" to="/security">Security details <ArrowRight size={14} aria-hidden /></Link>
        </div>
      </section>

      <section className="lp-cta">
        <div className="container lp-cta-inner">
          <div>
            <h2>See what it finds in a synthetic note.</h2>
            <p>Researchers can try the demo in the browser. Institutions can apply for a workspace with their own policy and audit log.</p>
          </div>
          <div className="lp-actions">
            <Link className="btn btn-lg lp-btn-light" to="/demo">Explore the demo</Link>
            <Link className="btn btn-lg lp-btn-ghost" to="/apply">Request institutional access</Link>
          </div>
        </div>
      </section>
    </div>
  );
}
