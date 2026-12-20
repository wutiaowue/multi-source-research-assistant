class VoiceProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buffer = new Int16Array(1600)
    this.length = 0
    this.stopping = false
    this.port.onmessage = ({ data }) => {
      if (data === 'stop') {
        this.stopping = true
        if (this.length) this.flush()
        this.port.postMessage('stop')
      }
    }
  }

  flush() {
    const { buffer } = this.buffer.slice(0, this.length)
    this.port.postMessage(buffer, [buffer])
    this.length = 0
  }

  process(inputs) {
    if (this.stopping) return false
    for (const sample of inputs[0]?.[0] ?? []) {
      this.buffer[this.length++] = Math.max(-32768, Math.min(32767, Math.round(sample * 32768)))
      if (this.length === this.buffer.length) this.flush()
    }
    return true
  }
}

registerProcessor('voice-processor', VoiceProcessor)
