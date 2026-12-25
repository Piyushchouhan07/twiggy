"use client";

import React, { useRef, useState, useSyncExternalStore } from "react";
import { Mic, MicOff, Volume2, VolumeX } from "lucide-react";

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
}

const noopSubscribe = () => () => {};

function getSpeechSupport(): boolean {
  if (typeof window === "undefined") return false;
  const win = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionInstance;
    webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
  };
  return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
}

export function VoiceControls({
  onTranscript,
  speakEnabled,
  onToggleSpeak,
}: {
  onTranscript: (text: string) => void;
  speakEnabled: boolean;
  onToggleSpeak: () => void;
}) {
  const supported = useSyncExternalStore(noopSubscribe, getSpeechSupport, () => false);
  const [listening, setListening] = useState(false);
  const recRef = useRef<SpeechRecognitionInstance | null>(null);

  const toggleMic = () => {
    if (!supported) return;
    if (listening) {
      recRef.current?.stop();
      setListening(false);
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (ev) => {
      const text = ev.results?.[0]?.[0]?.transcript;
      if (text) onTranscript(text);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 2 }}>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        onClick={onToggleSpeak}
        title={speakEnabled ? "Mute Genie voice reply" : "Read Genie replies aloud"}
        aria-label="Toggle voice output"
      >
        {speakEnabled ? <Volume2 size={16} color="var(--accent)" /> : <VolumeX size={16} />}
      </button>
      {supported && (
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={toggleMic}
          title={listening ? "Stop listening" : "Voice ordering (en-IN / Hinglish)"}
          aria-label="Toggle voice input"
          style={listening ? { background: "var(--accent-soft)", color: "var(--accent)" } : undefined}
        >
          {listening ? <MicOff size={16} /> : <Mic size={16} />}
        </button>
      )}
    </div>
  );
}
