/**
 * Audio helpers for Sayso voice recording.
 *
 * Converts MediaRecorder blobs (WebM/Opus, Ogg, MP4) into standard 16 kHz mono
 * 16-bit PCM WAV files so faster-whisper and PyAV always receive a clean,
 * valid container — and keeps a zero-gain PCM fallback capture in case a
 * browser's MediaRecorder emits an incomplete WebM header on Windows.
 */

const TARGET_SAMPLE_RATE = 16000

function writeAscii(view: DataView, offset: number, text: string): void {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i))
  }
}

function downsampleLinear(samples: Float32Array, fromRate: number, toRate: number): Float32Array {
  if (fromRate === toRate || samples.length === 0) return samples
  const ratio = fromRate / toRate
  const outLength = Math.max(1, Math.round(samples.length / ratio))
  const out = new Float32Array(outLength)
  for (let i = 0; i < outLength; i += 1) {
    const pos = i * ratio
    const idx = Math.floor(pos)
    const nextIdx = Math.min(samples.length - 1, idx + 1)
    const frac = pos - idx
    out[i] = samples[idx] * (1 - frac) + samples[nextIdx] * frac
  }
  return out
}

export function encodePcmToWav16k(samples: Float32Array, inputSampleRate: number): Blob {
  const resampled = downsampleLinear(samples, inputSampleRate, TARGET_SAMPLE_RATE)
  const dataBytes = resampled.length * 2
  const buffer = new ArrayBuffer(44 + dataBytes)
  const view = new DataView(buffer)

  writeAscii(view, 0, 'RIFF')
  view.setUint32(4, 36 + dataBytes, true)
  writeAscii(view, 8, 'WAVE')
  writeAscii(view, 12, 'fmt ')
  view.setUint32(16, 16, true) // PCM chunk size
  view.setUint16(20, 1, true) // PCM format
  view.setUint16(22, 1, true) // Mono
  view.setUint32(24, TARGET_SAMPLE_RATE, true)
  view.setUint32(28, TARGET_SAMPLE_RATE * 2, true) // Byte rate
  view.setUint16(32, 2, true) // Block align
  view.setUint16(34, 16, true) // Bits per sample
  writeAscii(view, 36, 'data')
  view.setUint32(40, dataBytes, true)

  let offset = 44
  for (let i = 0; i < resampled.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, resampled[i]))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += 2
  }

  return new Blob([buffer], { type: 'audio/wav' })
}

export async function convertAudioBlobToWav16k(blob: Blob): Promise<Blob> {
  const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!AudioCtx) {
    throw new Error('AudioContext is not available in this browser.')
  }

  const audioCtx = new AudioCtx()
  try {
    const arrayBuffer = await blob.arrayBuffer()
    const decoded = await audioCtx.decodeAudioData(arrayBuffer.slice(0))
    const length = decoded.length
    const channels = decoded.numberOfChannels
    const mono = new Float32Array(length)

    for (let ch = 0; ch < channels; ch += 1) {
      const channelData = decoded.getChannelData(ch)
      for (let i = 0; i < length; i += 1) {
        mono[i] += channelData[i] / channels
      }
    }

    return encodePcmToWav16k(mono, decoded.sampleRate)
  } finally {
    audioCtx.close().catch(() => {})
  }
}

export interface PcmCaptureHandle {
  stopAndBuildWav: () => Blob | null
  dispose: () => void
}

/**
 * Starts a silent (zero-gain) Web Audio PCM capture on an active microphone stream.
 * Used as a fallback if MediaRecorder emits an unreadable WebM/Opus container.
 */
export function startPcmFallbackCapture(stream: MediaStream): PcmCaptureHandle | null {
  const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!AudioCtx) return null

  try {
    const audioCtx = new AudioCtx()
    const source = audioCtx.createMediaStreamSource(stream)
    const processor = audioCtx.createScriptProcessor(4096, 1, 1)
    const zeroGain = audioCtx.createGain()
    zeroGain.gain.value = 0

    const chunks: Float32Array[] = []
    let totalSamples = 0
    let disposed = false

    processor.onaudioprocess = (event) => {
      if (disposed) return
      const input = event.inputBuffer.getChannelData(0)
      chunks.push(new Float32Array(input))
      totalSamples += input.length
    }

    source.connect(processor)
    processor.connect(zeroGain)
    zeroGain.connect(audioCtx.destination)

    const sampleRate = audioCtx.sampleRate

    const dispose = () => {
      if (disposed) return
      disposed = true
      processor.onaudioprocess = null
      try {
        source.disconnect()
        processor.disconnect()
        zeroGain.disconnect()
      } catch {
        // Ignore already disconnected nodes
      }
      if (audioCtx.state !== 'closed') {
        audioCtx.close().catch(() => {})
      }
    }

    return {
      stopAndBuildWav: () => {
        const captured = chunks.slice()
        const count = totalSamples
        dispose()
        if (count < Math.floor(sampleRate * 0.15)) {
          return null
        }
        const merged = new Float32Array(count)
        let offset = 0
        for (const chunk of captured) {
          merged.set(chunk, offset)
          offset += chunk.length
        }
        return encodePcmToWav16k(merged, sampleRate)
      },
      dispose,
    }
  } catch {
    return null
  }
}
