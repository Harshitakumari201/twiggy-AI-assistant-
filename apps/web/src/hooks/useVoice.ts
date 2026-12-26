import { useCallback, useEffect, useRef, useState } from 'react'

interface SpeechRecognitionEventLike {
  resultIndex: number
  results: ArrayLike<{
    isFinal: boolean
    0: { transcript: string }
  }>
}

interface SpeechRecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null
  onerror: ((ev: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*[-*•]\s+/gm, '')
    .replace(/₹/g, 'rupees ')
    .replace(/\s+/g, ' ')
    .trim()
}

export function useVoice() {
  const [supported] = useState(() => getSpeechRecognitionCtor() !== null)
  const [ttsSupported] = useState(
    () => typeof window !== 'undefined' && 'speechSynthesis' in window,
  )
  const [listening, setListening] = useState(false)
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState(false)
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null)
  const [voiceError, setVoiceError] = useState<string | null>(null)

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  // Keep strong ref to active utterance so Chrome GC never kills it mid-speech
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null)
  const voicesRef = useRef<SpeechSynthesisVoice[]>([])
  const speakTimerRef = useRef<number | null>(null)

  useEffect(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    const loadVoices = () => {
      voicesRef.current = window.speechSynthesis.getVoices()
    }
    loadVoices()
    window.speechSynthesis.addEventListener?.('voiceschanged', loadVoices)
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', loadVoices)
    }
  }, [])

  // Unlock Chrome's speechSynthesis queue directly inside a user click gesture
  const unlockSpeech = useCallback(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    try {
      window.speechSynthesis.resume()
      const primer = new SpeechSynthesisUtterance('')
      primer.volume = 0
      window.speechSynthesis.speak(primer)
    } catch {
      // ignore
    }
  }, [])

  const stopListening = useCallback(() => {
    try {
      recognitionRef.current?.stop()
    } catch {
      // already stopped
    }
    setListening(false)
  }, [])

  const startListening = useCallback(
    (onTranscript: (text: string, isFinal: boolean) => void) => {
      const Ctor = getSpeechRecognitionCtor()
      if (!Ctor) {
        setVoiceError('Voice input works best in Chrome or Edge.')
        return
      }
      setVoiceError(null)
      unlockSpeech()

      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort()
        } catch {
          // ignore
        }
      }

      const recognition = new Ctor()
      recognition.lang = 'en-IN'
      recognition.continuous = false
      recognition.interimResults = true

      let finalText = ''
      let latestText = ''
      let sent = false

      recognition.onresult = (ev) => {
        let interim = ''
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const chunk = ev.results[i][0]?.transcript ?? ''
          if (ev.results[i].isFinal) {
            finalText += chunk
          } else {
            interim += chunk
          }
        }
        latestText = `${finalText}${interim}`.trim()
        if (latestText) {
          onTranscript(latestText, false)
        }
      }

      recognition.onerror = (ev) => {
        if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
          setVoiceError('Microphone permission denied. Please allow mic access in browser settings.')
        } else if (ev.error === 'no-speech') {
          setVoiceError('No speech detected. Try speaking closer to your mic.')
        } else if (ev.error !== 'aborted') {
          setVoiceError(`Voice error: ${ev.error}`)
        }
        setListening(false)
      }

      recognition.onend = () => {
        setListening(false)
        const trimmed = (finalText || latestText).trim()
        if (trimmed && !sent) {
          sent = true
          onTranscript(trimmed, true)
        }
        recognitionRef.current = null
      }

      recognitionRef.current = recognition
      try {
        recognition.start()
        setListening(true)
      } catch {
        setVoiceError('Could not start microphone.')
        setListening(false)
      }
    },
    [unlockSpeech],
  )

  const stopSpeaking = useCallback(() => {
    if (speakTimerRef.current != null) {
      window.clearTimeout(speakTimerRef.current)
      speakTimerRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    utteranceRef.current = null
    setSpeakingMessageId(null)
  }, [])

  const speak = useCallback((text: string, messageId?: string) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
    const clean = stripMarkdownForSpeech(text)
    if (!clean) return

    if (speakTimerRef.current != null) {
      window.clearTimeout(speakTimerRef.current)
    }

    const synth = window.speechSynthesis
    synth.cancel()
    synth.resume()

    // Small delay after cancel() avoids Chrome dropping the new utterance
    speakTimerRef.current = window.setTimeout(() => {
      speakTimerRef.current = null
      const utterance = new SpeechSynthesisUtterance(clean)
      utterance.lang = 'en-IN'
      utterance.rate = 1.0

      const voices = voicesRef.current.length ? voicesRef.current : synth.getVoices()
      const preferred =
        voices.find((v) => v.lang.toLowerCase() === 'en-in') ??
        voices.find((v) => v.lang.toLowerCase().startsWith('hi')) ??
        voices.find((v) => v.lang.toLowerCase().startsWith('en-')) ??
        null
      if (preferred) utterance.voice = preferred

      utterance.onend = () => {
        utteranceRef.current = null
        setSpeakingMessageId(null)
      }
      utterance.onerror = () => {
        utteranceRef.current = null
        setSpeakingMessageId(null)
      }

      utteranceRef.current = utterance
      setSpeakingMessageId(messageId ?? 'auto')
      synth.resume()
      synth.speak(utterance)
    }, 60)
  }, [])

  useEffect(() => {
    return () => {
      if (speakTimerRef.current != null) {
        window.clearTimeout(speakTimerRef.current)
      }
      try {
        recognitionRef.current?.abort()
      } catch {
        // ignore
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel()
      }
    }
  }, [])

  return {
    supported,
    ttsSupported,
    listening,
    voiceReplyEnabled,
    setVoiceReplyEnabled,
    speakingMessageId,
    voiceError,
    setVoiceError,
    unlockSpeech,
    startListening,
    stopListening,
    speak,
    stopSpeaking,
  }
}
