import { useEffect, useRef, useState } from 'react'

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

export function useVoiceInput(updateDraft: (draft: string) => void, maxLength: number) {
  const recognition = useRef<SpeechRecognition | null>(null)
  const [phase, setPhase] = useState<'idle' | 'starting' | 'listening' | 'stopping'>('idle')
  const [error, setError] = useState('')

  useEffect(() => () => {
    const instance = recognition.current
    recognition.current = null
    instance?.abort()
  }, [])

  function cancel() {
    const instance = recognition.current
    recognition.current = null
    instance?.abort()
    setPhase('idle')
    setError('')
  }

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

    const speechWindow = window as SpeechWindow
    const Recognition = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition
    if (!window.isSecureContext) {
      setError('请通过 HTTPS 或本机地址打开页面后使用语音输入。')
      return
    }
    if (!Recognition) {
      setError('当前浏览器不支持语音输入，可以继续手动输入。')
      return
    }

    const instance = new Recognition()
    instance.lang = 'zh-CN'
    instance.continuous = true
    instance.interimResults = true
    recognition.current = instance
    setError('')
    setPhase('starting')

    const separator = draft && !/\s$/.test(draft) ? '\n' : ''
    let transcript = ''
    instance.onstart = () => {
      if (recognition.current === instance) setPhase('listening')
    }
    instance.onresult = ({ results }) => {
      if (recognition.current !== instance) return
      // The browser can revise or remove interim segments in later events.
      transcript = Array.from(results, (result) => result[0].transcript).join('').trim()
      updateDraft(transcript ? (draft + separator + transcript).slice(0, maxLength) : draft)
    }
    instance.onerror = ({ error: code }) => {
      if (recognition.current === instance) setError(speechErrors[code] ?? '语音识别中断，请重试。')
    }
    instance.onend = () => {
      if (recognition.current !== instance) return
      recognition.current = null
      setPhase('idle')
      if (!transcript) setError((message) => message || speechErrors['no-speech'])
    }
    try {
      instance.start()
    } catch {
      recognition.current = null
      setPhase('idle')
      setError('无法启动语音输入，请检查麦克风权限后重试。')
    }
  }

  return { phase, active: phase !== 'idle', error, toggle, cancel }
}
