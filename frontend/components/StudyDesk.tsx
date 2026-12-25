"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import ProblemNote from "@/components/ProblemNote";
import { fmt, pdfUrl, type Dict, type Lang } from "@/lib/i18n";
import { postJson } from "@/lib/request";
import { forgetThread, readThread, saveThread, tabStore, type ChatReply, type Citation, type Message } from "@/lib/thread";

// react-pdf runs only in the browser and is loaded when the panel first opens.
const PdfViewer = dynamic(() => import("@/components/PdfViewer"), { ssr: false });

type Step = keyof Dict["study"]["steps"];

// No streaming (citations are checked before display): the steps only follow time.
const STEPS: { step: Step; afterMs: number }[] = [
  { step: "route", afterMs: 0 },
  { step: "search", afterMs: 700 },
  { step: "write", afterMs: 1600 },
  { step: "verify", afterMs: 3800 },
];

type Props = {
  lang: Lang;
  t: Dict;
  course: string;
  scope: string;
  examples: string[];
  initialPage?: number;
  prompts?: string[]; // demo: the questions with a stored answer
  onlinePdf?: string | null; // demo: no local PDF, link to the book online
};

export default function StudyDesk({ lang, t, course, scope, examples, initialPage, prompts, onlinePdf }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<Step>("route");
  const [opened, setOpened] = useState<Citation | null>(initialPage ? { page: initialPage, excerpt: "" } : null);
  const input = useRef<HTMLTextAreaElement>(null);
  const lastQuestion = useRef<HTMLParagraphElement>(null);
  const reader = useRef<HTMLElement>(null);
  const asked = useRef(false); // a restored conversation must not scroll the page

  // On narrow screens the book is below the chat: scroll to it when a page opens.
  function openPage(citation: Citation) {
    setOpened(citation);
    if (window.matchMedia("(max-width: 1180px)").matches) {
      setTimeout(() => reader.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    }
  }

  // "/" focuses the question box, unless the user is already typing somewhere.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const typing = event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement;
      if (event.key === "/" && !typing) {
        event.preventDefault();
        input.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // The question goes to the top of the screen: its answer is read from the first line.
  useEffect(() => {
    if (asked.current) lastQuestion.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [messages, busy]);

  // Back from the quiz or another page: the conversation of this tab is still there.
  useEffect(() => setMessages(readThread(course, tabStore())), [course]);
  useEffect(() => {
    if (!busy && messages.length > 0) saveThread(course, messages, tabStore());
  }, [course, messages, busy]);

  function clear() {
    forgetThread(course, tabStore());
    setMessages([]);
    input.current?.focus();
  }

  // Try again: the failed question and its error leave the thread, then it is asked again.
  function retry(index: number) {
    const failed = messages[index - 1];
    setMessages((old) => old.filter((_, i) => i !== index && i !== index - 1));
    ask(failed.text);
  }

  async function ask(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    asked.current = true;
    setMessages((old) => [...old, { role: "user", text: message }]);
    setQuestion("");
    setStep("route");
    setBusy(true);
    const timers = STEPS.map(({ step, afterMs }) => setTimeout(() => setStep(step), afterMs));
    const response = await postJson<ChatReply>("/api/chat", { message, lang, course });
    timers.forEach(clearTimeout);
    if (response.ok) {
      const reply = response.data;
      setMessages((old) => [...old, { role: "assistant", text: reply.answer ?? "", reply }]);
      if (reply.citations.length > 0) setOpened(reply.citations[0]);
    } else {
      setMessages((old) => [...old, { role: "assistant", text: "", problem: response.problem }]);
    }
    setBusy(false);
  }

  function onComposerKey(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask(question);
    }
  }

  const suggestions = [
    ...(prompts ?? examples.slice(0, 2).map((name) => fmt(t.study.explainNotion, { name }))),
    t.study.quizMe,
    t.study.whatToReview,
  ];

  return (
    <div className="study">
      <section className="chat" aria-labelledby="study-title">
        <header className="page-head">
          <h1 id="study-title">{t.study.title}</h1>
          <p className="lede">{t.study.lede}</p>
          {messages.length > 0 && !busy && (
            <button type="button" className="btn btn-sm btn-secondary" onClick={clear} style={{ justifySelf: "start" }}>
              <Icon name="refresh" />
              {t.study.clear}
            </button>
          )}
        </header>

        <div className="thread" aria-live="polite">
          {messages.length === 0 && (
            <div className="card empty-chat">
              <h2>{t.study.emptyTitle}</h2>
              <p className="muted">{fmt(t.study.emptyText, { scope })}</p>
              <div className="suggestions">
                <span className="eyebrow">{t.study.try}</span>
                {suggestions.map((text) => (
                  <button key={text} type="button" className="suggestion" onClick={() => ask(text)}>
                    <Icon name="spark" />
                    {text}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message, index) =>
            message.role === "user" ? (
              <p key={index} className="msg msg-user" ref={lastQuestion}>
                <span className="sr-only">{t.study.you}: </span>
                {message.text}
              </p>
            ) : (
              <article key={index} className="msg msg-bot">
                <span className="sr-only">{t.study.assistant}</span>
                {message.reply && <Badges reply={message.reply} t={t} />}
                {message.text && <p className="msg-text">{message.text}</p>}
                {message.problem && (
                  <ProblemNote problem={message.problem} course={course} t={t} onRetry={busy ? undefined : () => retry(index)} />
                )}
                {(message.reply?.status === "demo_only" || (prompts && message.problem)) && (
                  <>
                    {message.reply && <p className="msg-text">{t.demo.onlyExamples}</p>}
                    <div className="suggestions">
                      {suggestions.map((text) => (
                        <button key={text} type="button" className="suggestion" onClick={() => ask(text)}>
                          <Icon name="spark" />
                          {text}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                {message.reply?.route === "quiz" && message.reply.status !== "no_notions" && (
                  <Link className="btn btn-primary btn-sm" href="/quiz" style={{ justifySelf: "start" }}>
                    <Icon name="quiz" />
                    {t.study.goQuiz}
                  </Link>
                )}
                {message.reply?.route === "plan" && <PlanList plan={message.reply.plan ?? []} t={t} />}
                {message.reply && message.reply.citations.length > 0 && (
                  <div className="cites">
                    {message.reply.citations.map((citation) => (
                      <button
                        key={citation.page}
                        type="button"
                        className="chip"
                        aria-pressed={opened?.page === citation.page}
                        onClick={() => openPage(citation)}
                        title={fmt(t.study.openPage, { page: citation.page })}
                      >
                        <Icon name="book" />
                        p. {citation.page}
                      </button>
                    ))}
                  </div>
                )}
              </article>
            ),
          )}

          {busy && (
            <div role="status" aria-label={t.study.steps[step]}>
            <ol className="steps">
              {STEPS.map((item, i) => {
                const current = STEPS.findIndex((s) => s.step === step);
                const state = i < current ? "done" : i === current ? "active" : "todo";
                return (
                  <li key={item.step} className="step" data-state={state}>
                    {state === "done" && <Icon name="check" />}
                    {t.study.steps[item.step]}
                  </li>
                );
              })}
            </ol>
            </div>
          )}
        </div>

        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            ask(question);
          }}
        >
          <label htmlFor="question" className="sr-only">
            {t.study.placeholder}
          </label>
          <textarea
            id="question"
            ref={input}
            rows={1}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={onComposerKey}
            placeholder={t.study.placeholder}
            maxLength={2000}
            aria-describedby="composer-hint"
          />
          <button type="submit" className="btn btn-primary" disabled={busy || !question.trim()}>
            <Icon name="send" />
            {t.study.ask}
          </button>
          <p id="composer-hint" className="hint keyboard-only" style={{ gridColumn: "1 / -1", padding: "0 var(--space-3) var(--space-1)" }}>
            {t.study.shortcut}
          </p>
        </form>
      </section>

      <aside ref={reader} className="card reader" aria-label={t.reader.title} data-empty={!opened}>
        {opened ? (
          <>
            <div className="reader-head">
              <span className="eyebrow">{t.reader.title}</span>
              <h2 style={{ fontSize: "var(--text-lg)" }}>{fmt(t.reader.page, { page: opened.page })}</h2>
              <span className="spacer" />
              <a
                className="btn btn-sm btn-ghost"
                href={onlinePdf ? `${onlinePdf}#page=${opened.page}` : pdfUrl(course, opened.page)}
                target="_blank"
                rel="noreferrer"
              >
                <Icon name="external" />
                {t.reader.newTab}
              </a>
              <button type="button" className="btn btn-sm btn-ghost icon-btn" onClick={() => setOpened(null)} title={t.reader.close}>
                <Icon name="cross" label={t.reader.close} />
              </button>
            </div>
            {opened.excerpt && <blockquote className="excerpt">{opened.excerpt}…</blockquote>}
            {onlinePdf ? (
              <p className="callout">
                <Icon name="info" />
                {t.demo.reader}
              </p>
            ) : (
              <div className="pdf-frame">
                <PdfViewer
                  course={course}
                  page={opened.page}
                  excerpt={opened.excerpt}
                  loadingText={t.reader.loading}
                  errorText={t.reader.error}
                />
              </div>
            )}
          </>
        ) : (
          <div className="reader-empty">
            <Icon name="book" />
            <h2 style={{ fontSize: "var(--text-lg)", color: "var(--ink)" }}>{t.reader.emptyTitle}</h2>
            <p style={{ maxWidth: "36ch" }}>{t.reader.emptyText}</p>
          </div>
        )}
      </aside>
    </div>
  );
}

function Badges({ reply, t }: { reply: ChatReply; t: Dict }) {
  const route = t.study.routes[reply.route as keyof Dict["study"]["routes"]] ?? reply.route;
  return (
    <div className="msg-meta">
      <span className="badge badge-route">
        <Icon name="spark" />
        {t.study.agent}: {route}
      </span>
      {reply.status === "ok" && reply.citations.length > 0 && (
        <span className="badge badge-ok">
          <Icon name="shield" />
          {t.study.verified}
        </span>
      )}
      {reply.status === "not_found" && (
        <span className="badge">
          <Icon name="info" />
          {t.study.notFound}
        </span>
      )}
      {reply.status === "no_notions" && (
        <span className="badge">
          <Icon name="info" />
          {t.study.noNotions}
        </span>
      )}
      {reply.status === "demo_only" && (
        <span className="badge">
          <Icon name="info" />
          {t.demo.badge}
        </span>
      )}
      {reply.status === "degraded" && (
        <span className="badge">
          <Icon name="alert" />
          {t.study.degraded}
        </span>
      )}
    </div>
  );
}

function PlanList({ plan, t }: { plan: NonNullable<ChatReply["plan"]>; t: Dict }) {
  if (plan.length === 0) return <p className="muted">{t.study.noPlan}</p>;
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      <strong>{t.study.plan}</strong>
      <ol className="result-list">
        {plan.map((row) => (
          <li key={row.notion_id} className="result-row">
            <span>{row.name}</span>
            <span className="hint">{row.score.toFixed(1)} / 5</span>
            <div className="meter meter-WEAK" aria-hidden="true">
              <span style={{ width: `${(row.score / 5) * 100}%` }} />
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
