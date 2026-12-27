import { useEffect, useRef, useState } from "react";
import { api, inr } from "./api";
import { Icon } from "./icons";

function cleanDisplay(value: string): string {
  return value
    .replace(/\s*\(D\d{4,}\)/g, "")
    .replace(/\bD\d{4,}\b/g, "")
    .replace(/\bORD-[A-Z0-9]+\b/g, "order")
    .replace(/\bcfm_[A-Za-z0-9_-]+\b/g, "confirmation")
    .replace(/\brnw_[A-Za-z0-9_-]+\b/g, "renewal")
    .replace(/Ã¢â‚¬/g, "")
    .replace(/â‚¹/g, "Rs ")
    .replace(/â€”/g, "-")
    .replace(/â€“/g, "-")
    .replace(/â€™/g, "'")
    .replace(/â€œ/g, '"')
    .replace(/Â/g, "")
    .replace(/\s\?\s/g, " - ")
    .replace(/\?{2,}/g, "-")
    .replace(/[ \t]{2,}/g, " ")
    .trim();
}

function redactTrace(value: any): string {
  return JSON.stringify(value || {})
    .replace(/\bD\d{4,}\b/g, "[dish]")
    .replace(/\bORD-[A-Z0-9]+\b/g, "[order]")
    .replace(/\bcfm_[A-Za-z0-9_-]+\b/g, "[confirmation]")
    .replace(/\brnw_[A-Za-z0-9_-]+\b/g, "[renewal]");
}

export function DishCard({
  d,
  onAdd,
  busy,
}: {
  d: any;
  onAdd?: (id: string, qty: number) => void;
  busy?: boolean;
}) {
  const [qty, setQty] = useState(1);

  const dot =
    d.veg_type === "veg"
      ? "bg-green-600"
      : d.veg_type === "egg"
        ? "bg-yellow-500"
        : "bg-red-600";

  return (
    <article
      className="flex flex-col justify-between rounded-xl border border-stone-200 bg-white p-3"
      aria-label={d.name}
    >
      <div>
        <div className="flex items-start justify-between gap-2">
          <h4 className="font-semibold leading-tight">
            <span
              className={`mr-1.5 inline-block h-2.5 w-2.5 rounded-sm align-middle ${dot}`}
              title={d.veg_type}
              aria-label={d.veg_type}
            />
            {d.name}
          </h4>
          <span className="whitespace-nowrap font-bold">{inr(d.price)}</span>
        </div>

        <p className="text-sm text-stone-600">
          {d.restaurant_name} - {d.cuisine}
        </p>

        <p className="mt-1 text-xs text-stone-600">
          Spice {d.spice_level}/5 - ~{d.estimated_delivery_minutes} min - Rating{" "}
          {d.rating ?? "-"}
        </p>

        <p className="mt-1 text-xs text-stone-600">
          {d.allergens == null
            ? "Allergen data unavailable"
            : d.allergens.length
              ? `Contains: ${d.allergens.join(", ").replace("_", " ")}`
              : "Declared allergen-free (catalogue data)"}
          {d.jain_friendly ? " - Jain-friendly" : ""}
        </p>
      </div>

      {onAdd && (
        <div className="mt-3 flex items-center gap-2">
          <label className="sr-only" htmlFor={`q-${d.id}`}>
            Quantity
          </label>
          <input
            id={`q-${d.id}`}
            className="input w-16"
            type="number"
            min={1}
            max={10}
            value={qty}
            onChange={(event) =>
              setQty(
                Math.max(
                  1,
                  Math.min(10, parseInt(event.target.value || "1", 10))
                )
              )
            }
          />
          <button
            className="btn-primary flex-1"
            disabled={busy}
            onClick={() => onAdd(d.id, qty)}
          >
            Add to cart
          </button>
        </div>
      )}
    </article>
  );
}

function Trace({ trace }: { trace?: any[] }) {
  if (!trace?.length) return null;

  return (
    <details className="mt-2 rounded-lg bg-stone-100 p-2 text-xs">
      <summary className="cursor-pointer font-semibold">
        Tool trace ({trace.length} MCP call{trace.length > 1 ? "s" : ""}, secrets
        redacted)
      </summary>
      <ol className="mt-1 space-y-1">
        {trace.map((item, index) => (
          <li key={index} className="font-mono break-words">
            <span className={item.ok ? "text-green-700" : "text-red-700"}>
              {item.ok ? "OK" : "ERR"}
            </span>{" "}
            {item.tool}({redactTrace(item.args)}) - {item.ms} ms -{" "}
            {cleanDisplay(String(item.summary || ""))}
          </li>
        ))}
      </ol>
    </details>
  );
}

type Msg = {
  role: "user" | "assistant";
  text: string;
  extra?: any;
};

export default function Chat({
  onCartChange,
  onOrder,
  onAdd,
  profile,
}: {
  onCartChange: () => void;
  onOrder: (id: string) => void;
  onAdd: (id: string, quantity: number) => void;
  profile?: any;
}) {
  const [msgs, setMsgs] = useState<Msg[]>([
    {
      role: "assistant",
      text:
        "Hi, I'm Genie. Ask for dishes, add items, or say checkout. " +
        "I never order without your explicit approval.",
    },
  ]);

  const [input, setInput] = useState("");
  const [cid, setCid] = useState<string | null>(null);
  const [pending, setPending] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const [voiceReplies, setVoiceReplies] = useState<boolean>(
    () => localStorage.getItem("twiggy_voice_replies") !== "false"
  );

  const recognitionRef = useRef<any>(null);
  const voiceBaseRef = useRef("");
  const voiceCancelledRef = useRef(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, busy]);

  useEffect(() => {
    return () => {
      recognitionRef.current?.abort();
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }

  function speak(text: string) {
    if (!voiceReplies || !("speechSynthesis" in window)) return;

    const spokenText = cleanDisplay(text)
      .replace(/\bRs\b/gi, "rupees")
      .replace(/\bD\d{4,}\b/gi, "")
      .replace(/\s{2,}/g, " ")
      .trim();

    if (!spokenText) return;

    const utterance = new SpeechSynthesisUtterance(spokenText);
    utterance.lang = "en-IN";
    utterance.rate = 1;
    utterance.pitch = 1;

    const voices = window.speechSynthesis.getVoices();
    const indianVoice =
      voices.find((voice) => voice.lang.toLowerCase().startsWith("en-in")) ||
      voices.find((voice) => voice.lang.toLowerCase().startsWith("en"));

    if (indianVoice) utterance.voice = indianVoice;

    utterance.onstart = () => setSpeaking(true);
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);

    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }

  function toggleVoiceReplies() {
    const next = !voiceReplies;
    setVoiceReplies(next);
    localStorage.setItem("twiggy_voice_replies", String(next));

    if (!next) stopSpeaking();
  }

  function startVoiceInput() {
    setVoiceError(null);

    const SpeechRecognition =
      (window as any).SpeechRecognition ||
      (window as any).webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setVoiceError(
        "Voice input is not supported in this browser. Use Chrome or Edge."
      );
      return;
    }

    if (listening) {
      voiceCancelledRef.current = true;
      recognitionRef.current?.stop();
      return;
    }

    voiceCancelledRef.current = false;
    voiceBaseRef.current = input.trim();

    const recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.lang = "en-IN";

    let finalTranscript = "";
    let interimTranscript = "";

    recognition.onstart = () => {
      setListening(true);
      setVoiceError(null);
    };

    recognition.onresult = (event: any) => {
      finalTranscript = "";
      interimTranscript = "";

      for (let index = 0; index < event.results.length; index++) {
        const result = event.results[index];
        const text = result[0].transcript;

        if (result.isFinal) {
          finalTranscript += text;
        } else {
          interimTranscript += text;
        }
      }

      const merged = [
        voiceBaseRef.current,
        finalTranscript || interimTranscript,
      ]
        .filter(Boolean)
        .join(" ");

      setInput(merged.slice(0, 1000));
    };

    recognition.onerror = (event: any) => {
      if (event.error === "aborted") return;

      const messages: Record<string, string> = {
        "not-allowed":
          "Microphone permission denied. Allow microphone access and try again.",
        "audio-capture": "No microphone was found.",
        "no-speech": "No speech was detected. Please try again.",
        network: "Voice input network error. Please try again.",
      };

      setVoiceError(
        messages[event.error] || "Voice input failed. Please try again."
      );
      setListening(false);
    };

    recognition.onend = () => {
      setListening(false);

      const text = (finalTranscript || interimTranscript).trim();

      if (text && !voiceCancelledRef.current) {
        setInput(text);
        void send(text);
      } else if (interimTranscript.trim()) {
        setInput(interimTranscript.trim());
      }
    };

    recognitionRef.current = recognition;

    try {
      recognition.start();
    } catch {
      setVoiceError("Could not start voice input. Please try again.");
      setListening(false);
    }
  }

  function stopVoiceInput() {
    voiceCancelledRef.current = true;
    recognitionRef.current?.stop();
    setListening(false);
  }

  async function send(text: string) {
    if (!text.trim() || busy) return;

    setVoiceError(null);

    if (listening) {
      voiceCancelledRef.current = true;
      recognitionRef.current?.stop();
      setListening(false);
    }

    setMsgs((current) => [...current, { role: "user", text }]);
    setInput("");
    setBusy(true);

    try {
      const result = await api("/api/chat", {
        method: "POST",
        body: {
          message: text,
          conversation_id: cid,
        },
      });

      const reply = cleanDisplay(String(result.reply || ""));

      setCid(result.conversation_id);
      setPending(result.pending);

      setMsgs((current) => [
        ...current,
        {
          role: "assistant",
          text: reply,
          extra: result,
        },
      ]);

      onCartChange();

      const orderId = result.order_id || result.order?.id;

      if (result.outcome === "ordered" && orderId) {
        onOrder(orderId);
      }

      speak(reply);
    } catch (caught: any) {
      const warning = cleanDisplay(
        `Warning: ${caught.message || "Something went wrong"}`
      );

      setMsgs((current) => [
        ...current,
        {
          role: "assistant",
          text: warning,
        },
      ]);

      speak(warning);
    } finally {
      setBusy(false);
    }
  }

  const approveLabel =
    pending?.type === "confirm_cancel"
      ? "Yes, confirm"
      : pending?.stage === 2
        ? "Yes, confirm again"
        : "Yes, place order";

  return (
    <section className="card flex h-full min-h-0 flex-col" aria-label="Chat with Genie">
      <div className="mb-2 flex flex-wrap items-center justify-end gap-2">
        

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleVoiceReplies}
            className={`rounded-full px-3 py-1 text-xs font-bold ${
              voiceReplies
                ? "bg-orange-100 text-orange-700"
                : "bg-stone-100 text-stone-500"
            }`}
          >
            Voice replies: {voiceReplies ? "On" : "Off"}
          </button>

          {speaking && (
            <button
              type="button"
              onClick={stopSpeaking}
              className="rounded-full bg-red-50 px-3 py-1 text-xs font-bold text-red-600"
            >
              Stop voice
            </button>
          )}
        </div>
      </div>

      {profile && (
        <div className="mb-2 rounded-lg bg-orange-50 px-3 py-2 text-xs text-stone-600">
          Your profile: {profile.diet} - {profile.city} - budget{" "}
          {inr(profile.budget)} - avoid{" "}
          {profile.allergens?.length ? profile.allergens.join(", ") : "none"}
        </div>
      )}

      <div
        className="flex-1 space-y-3 overflow-y-auto pr-1"
        role="log"
        aria-live="polite"
        aria-relevant="additions"
      >
        {msgs.map((message, index) => (
          <div
            key={index}
            className={message.role === "user" ? "text-right" : ""}
          >
            <div
              className={`inline-block max-w-[92%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-left text-sm ${
                message.role === "user"
                  ? "bg-brand-600 text-white"
                  : "bg-stone-100 text-stone-900"
              }`}
            >
              {message.text}
            </div>

            {message.role === "assistant" && (
              <button
                type="button"
                onClick={() => speak(message.text)}
                className="ml-2 text-xs font-semibold text-stone-500 hover:text-orange-600"
              >
                Replay voice
              </button>
            )}

            {message.extra && (
              <div className="mt-1 text-left">
                <p className="text-xs text-stone-600">
                  {message.extra.mode === "gemini"
                    ? `Gemini (${message.extra.model})`
                    : message.extra.mode === "deterministic-fallback"
                      ? "Deterministic fallback (Gemini not used)"
                      : message.extra.mode}
                  {" - "}
                  {message.extra.latency_ms} ms
                  {(message.extra.usage?.calls ??
                  message.extra.usage?.model_calls)
                    ? ` - ${message.extra.usage.prompt_tokens}+${message.extra.usage.output_tokens} tokens`
                    : ""}
                </p>

                {message.extra.cards?.length > 0 && (
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {message.extra.cards
                      .slice(0, 6)
                      .map((dish: any) => (
                        <DishCard
                          key={dish.id}
                          d={dish}
                          onAdd={onAdd}
                        />
                      ))}
                  </div>
                )}

                <Trace trace={message.extra.trace} />
              </div>
            )}
          </div>
        ))}

        {busy && (
          <p className="text-sm text-stone-600" role="status">
            Genie is working...
          </p>
        )}

        <div ref={end} />
      </div>

      {pending && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-sm">
          <span>
            Waiting for your decision
            {pending.total ? ` on ${inr(pending.total)}` : ""}:
          </span>
          <button
            className="btn-primary"
            disabled={busy}
            onClick={() => send(approveLabel)}
          >
            {approveLabel}
          </button>
          <button
            className="btn-ghost"
            disabled={busy}
            onClick={() => send("no")}
          >
            No
          </button>
        </div>
      )}

      <div className="mt-2 flex flex-wrap gap-1">
        {[
          "Show me something veg under Rs 300",
          "View my cart",
          "Checkout",
        ].map((suggestion) => (
          <button
            key={suggestion}
            className="rounded-full border border-stone-300 px-2 py-1 text-xs hover:bg-stone-100"
            onClick={() => send(suggestion)}
            disabled={busy}
          >
            {suggestion}
          </button>
        ))}
      </div>

      <form
        className="mt-2 flex flex-wrap gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          send(input);
        }}
      >
        <label htmlFor="chat-input" className="sr-only">
          Message Genie
        </label>

        <input
          id="chat-input"
          className="input min-w-[160px] flex-1"
          placeholder={
            listening ? "Listening... speak now" : "What would you like to eat?"
          }
          value={input}
          maxLength={1000}
          onChange={(event) => setInput(event.target.value)}
        />

        <button
          type="button"
          className={`btn-ghost whitespace-nowrap px-3 ${
            listening ? "text-red-600" : ""
          }`}
          onClick={listening ? stopVoiceInput : startVoiceInput}
          disabled={busy}
          aria-label={listening ? "Stop voice input" : "Start voice input"}
          aria-pressed={listening}
          title={listening ? "Click to stop listening" : "Speak"}
        >
          {listening ? (
            <>
              <Icon name="close" size={14} /> Stop
            </>
          ) : (
            <>
              <Icon name="mic" size={16} /> Speak
            </>
          )}
        </button>

        <button className="btn-primary" disabled={busy || !input.trim()}>
          Send
        </button>
      </form>

      {voiceError && (
        <p className="mt-1 text-xs text-red-600" role="alert">
          {voiceError}
        </p>
      )}
    </section>
  );
}