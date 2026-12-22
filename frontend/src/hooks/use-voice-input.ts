import { useCallback, useEffect, useRef, useState } from 'react'
import { createLocalVoice, type VoiceEvents, type VoiceSession } from '../lib/local-voice'

// Some browsers expose only the prefixed Web Speech API.
type SpeechRecognition = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: (() => void) | null
  onend: (() => void) | null
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  start(): void
  stop(): void
  abort(): void
}

type SpeechWindow = Window & {
  SpeechRecognition?: new () => SpeechRecognition
  webkitSpeechRecognition?: new () => SpeechRecognition
}

const speechErrors: Record<string, string> = {
  'not-allowed': '请在浏览器的网站权限中允许使用麦克风，再试一次。',
  'service-not-allowed': '浏览器未允许使用语音识别服务。',
  'audio-capture': '没有可用的麦克风，请检查设备后重试。',
  'no-speech': '没有识别到语音，请靠近麦克风后重试。',
  network: '无法连接语音识别服务，请检查网络后重试。',
  'language-not-supported': '当前浏览器的语音识别服务不支持普通话。',
}

function createBrowserVoice(events: VoiceEvents): VoiceSession {
  const speechWindow = window as SpeechWindow
  const Recognition = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition
  if (!Recognition) throw new Error('当前浏览器不支持语音输入，可以继续手动输入。')
  const instance = new Recognition()
  instance.lang = 'zh-CN'
  instance.continuous = true
  instance.interimResults = true
  let error = ''
  instance.onstart = events.start
  instance.onresult = ({ results }) => {
    // The browser can revise or remove interim segments in later events.
    events.result(Array.from(results, (result) => result[0]?.transcript ?? '').join(''))
  }
  instance.onerror = ({ error: code }) => {
    error = speechErrors[code] ?? '语音识别中断，请重试。'
  }
  instance.onend = () => events.end(error)
  return { start: () => instance.start(), stop: () => instance.stop(), abort: () => instance.abort() }
}

export function useVoiceInput(updateDraft: (draft: string) => void, maxLength: number, demoMode: boolean) {
  const recognition = useRef<VoiceSession | null>(null)
  const [phase, setPhase] = useState<'idle' | 'starting' | 'listening' | 'stopping'>('idle')
  const [error, setError] = useState('')

  useEffect(() => () => {
    const instance = recognition.current
    recognition.current = null
    instance?.abort()
  }, [])

  const cancel = useCallback(() => {
    const instance = recognition.current
    recognition.current = null
    instance?.abort()
    setPhase('idle')
    setError('')
  }, [])

  function toggle(draft: string) {
    const current = recognition.current
    if (current) {
      if (phase === 'starting') {
        cancel()
      } else if (phase === 'listening') {
        setPhase('stopping')
        current.stop()
      }
      return
    }

    if (!window.isSecureContext) {
      setError('请通过 HTTPS 或本机地址打开页面后使用语音输入。')
      return
    }

    const separator = draft && !/\s$/.test(draft) ? '\n' : ''
    let transcript = ''
    let instance: VoiceSession
    try {
      const createSession = demoMode ? createBrowserVoice : createLocalVoice
      instance = createSession({
        start() {
          if (recognition.current === instance) setPhase('listening')
        },
        result(text) {
          if (recognition.current !== instance) return
          transcript = text.trim()
          updateDraft(transcript ? (draft + separator + transcript).slice(0, maxLength) : draft)
        },
        end(error) {
          if (recognition.current !== instance) return
          recognition.current = null
          setPhase('idle')
          setError(error || (transcript ? '' : speechErrors['no-speech'] ?? '没有识别到语音'))
        },
      })
      recognition.current = instance
      setError('')
      setPhase('starting')
      instance.start()
    } catch (error) {
      recognition.current = null
      setPhase('idle')
      setError(error instanceof Error ? error.message : '无法启动语音输入，请检查麦克风权限后重试。')
    }
  }

  return { phase, active: phase !== 'idle', error, toggle, cancel }
}
