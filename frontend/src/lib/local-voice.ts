import processorUrl from './voice-processor.js?url&no-inline'

export type VoiceEvents = {
  start(): void
  result(text: string): void
  end(error?: string): void
}

export type VoiceSession = { start(): void; stop(): void; abort(): void }

export function createLocalVoice(events: VoiceEvents): VoiceSession {
  let audio: AudioContext | undefined
  let microphone: MediaStream | undefined
  let recorder: AudioWorkletNode | undefined
  let socket: WebSocket | undefined
  let closed = false

  function abort() {
    if (closed) return
    closed = true
    microphone?.getTracks().forEach((track) => track.stop())
    recorder?.port.close()
    recorder?.disconnect()
    if (audio) void audio.close()
    socket?.close()
  }

  function finish(error?: string) {
    if (closed) return
    abort()
    events.end(error)
  }

  function audioError(error: unknown) {
    const name = error instanceof DOMException ? error.name : ''
    finish(name === 'NotAllowedError' ? '请在浏览器的网站权限中允许使用麦克风，再试一次。'
      : name === 'NotFoundError' || name === 'NotReadableError' ? '没有可用的麦克风，请检查设备后重试。'
        : '无法启动麦克风，请检查浏览器与设备后重试。')
  }

  async function record(context: AudioContext, connection: WebSocket) {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } })
    if (closed) {
      stream.getTracks().forEach((track) => track.stop())
      return
    }
    microphone = stream
    const node = new AudioWorkletNode(context, 'voice-processor')
    recorder = node
    node.onprocessorerror = () => finish('麦克风音频处理失败，请重试。')
    node.port.onmessage = ({ data: chunk }) => {
      if (closed || connection.readyState !== WebSocket.OPEN) return
      if (connection.bufferedAmount > 128_000) {
        finish('本地语音识别连接拥堵，请重试。')
        return
      }
      connection.send(chunk)
      if (chunk === 'stop') microphone?.getTracks().forEach((track) => track.stop())
    }
    context.createMediaStreamSource(stream).connect(node).connect(context.destination)
    events.start()
  }

  async function start() {
    try {
      const context = new AudioContext({ sampleRate: 16000 })
      audio = context
      await Promise.all([context.resume(), context.audioWorklet.addModule(processorUrl)])
      if (closed) return

      const url = new URL('/ws/voice/transcribe', window.location.href)
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      const connection = new WebSocket(url)
      socket = connection
      connection.onclose = () => finish('无法连接本地语音识别，请确认项目后端已启动。')
      connection.onmessage = ({ data }) => {
        if (closed) return
        const message = JSON.parse(data)
        if (message.kind === 'ready') {
          void record(context, connection).catch(audioError)
        } else if (message.kind === 'partial' || message.kind === 'final') {
          events.result(message.text)
          if (message.kind === 'final') finish()
        } else if (message.kind === 'error') {
          finish(message.message)
        }
      }
    } catch (error) {
      audioError(error)
    }
  }

  return { start, stop: () => recorder?.port.postMessage('stop'), abort }
}
