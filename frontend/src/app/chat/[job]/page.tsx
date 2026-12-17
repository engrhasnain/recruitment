"use client";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Message, Public, usePublic } from "@/components/public";
import { Button, Field, inputCls } from "@/components/ui";
import { Any, api } from "@/lib/api";

export default function ChatPage() {
  const { job } = useParams<{ job: string }>();
  const { data: d, error } = usePublic(`/public/chat/jobs/${job}`);
  const [chat, setChat] = useState<Any>(null);
  const [name, setName] = useState("");
  const [lang, setLang] = useState("en");
  const [text, setText] = useState("");
  const [fail, setFail] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [chat]);
  const go = async (path: string, body: object) => {
    setBusy(true);
    setFail("");
    try { setChat(await api.post(path, body)); setText(""); } catch (e) { setFail((e as Error).message); } finally { setBusy(false); }
  };
  if (error) return <Public><Message title="This page is not available">{error}</Message></Public>;
  if (!d) return <Public><p role="status">Loading…</p></Public>;
  if (!chat)
    return (
      <Public agency={d.agency}>
        <h1 className="text-2xl font-bold tracking-tight">{d.job}, {d.city}</h1>
        <p className="mt-2 text-soft">Answer six short questions in chat. An AI assistant asks them, and a consultant reads every answer. You can ask for a person at any time.</p>
        <form className="mt-6 space-y-4 rounded-lg border border-line bg-card p-5" onSubmit={(e) => { e.preventDefault(); go("/public/chat", { job_id: Number(job), name, language: lang }); }}>
          <Field label="Your name"><input required maxLength={80} autoComplete="name" className={inputCls} value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Language"><select className={inputCls} value={lang} onChange={(e) => setLang(e.target.value)}>{d.languages.map((l: Any) => <option key={l.code} value={l.code}>{l.label}</option>)}</select></Field>
          {fail && <p role="alert" className="text-stop">{fail}</p>}
          <Button type="submit" kind="main" busy={busy} className="w-full">Start the chat</Button>
        </form>
      </Public>
    );
  return (
    <Public agency={chat.agency} wide>
      <div className="flex items-baseline justify-between gap-3"><h1 className="font-semibold">{chat.job}, {chat.city}</h1><span className="num text-sm text-soft">{chat.status === "finished" ? "Finished" : `Question ${Math.min(chat.step + 1, chat.steps)} of ${chat.steps}`}</span></div>
      <ul className="mt-4 space-y-3" aria-live="polite">{chat.messages.map((m: Any, i: number) => <li key={i} className={m.from === "candidate" ? "ml-10 rounded-lg bg-brand p-3 text-white" : "mr-10 rounded-lg border border-line bg-card p-3"}><span className="sr-only">{m.from === "candidate" ? "You: " : "AI assistant: "}</span>{m.text}</li>)}</ul>
      {chat.status !== "finished" && <form className="sticky bottom-0 mt-4 flex gap-2 bg-page py-3" onSubmit={(e) => { e.preventDefault(); if (text.trim()) go(`/public/chat/${chat.token}`, { text }); }}><input autoFocus maxLength={2000} aria-label="Your answer" placeholder="Type your answer" className={inputCls} value={text} onChange={(e) => setText(e.target.value)} /><Button type="submit" kind="main" busy={busy} disabled={!text.trim()}>Send</Button></form>}
      {fail && <p role="alert" className="text-stop">{fail}</p>}
      {chat.status !== "finished" && <button disabled={busy} className="text-sm text-link underline" onClick={() => go(`/public/chat/${chat.token}`, { text: "HUMAN" })}>Talk to a person instead</button>}
      <div ref={end} />
    </Public>
  );
}
