import { useEffect, useRef } from 'react'

interface AudioWaveformProps {
  stream: MediaStream | null
  active: boolean
  mode: 'idle' | 'recording' | 'speaking' | 'processing'
}

export function AudioWaveform({ stream, active, mode }: AudioWaveformProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let rafId = 0
    let audioCtx: AudioContext | null = null
    let analyser: AnalyserNode | null = null
    let source: MediaStreamAudioSourceNode | null = null
    let dataArray: Uint8Array<ArrayBuffer> | null = null

    if (active && mode === 'recording' && stream) {
      try {
        audioCtx = new AudioContext()
        analyser = audioCtx.createAnalyser()
        analyser.fftSize = 128
        analyser.smoothingTimeConstant = 0.78
        source = audioCtx.createMediaStreamSource(stream)
        source.connect(analyser)
        dataArray = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount))
      } catch {
        analyser = null
      }
    }

    const barCount = 34
    let phase = 0

    const draw = () => {
      const width = canvas.width
      const height = canvas.height
      ctx.clearRect(0, 0, width, height)

      const gap = 5
      const totalGap = gap * (barCount - 1)
      const barWidth = Math.max(3, (width - totalGap) / barCount)
      const centerY = height / 2

      if (analyser && dataArray) {
        analyser.getByteFrequencyData(dataArray)
      }

      if (mode === 'recording') {
        ctx.fillStyle = '#0D0B09'
      } else if (mode === 'speaking') {
        ctx.fillStyle = '#2EA334'
      } else if (mode === 'processing') {
        ctx.fillStyle = '#5A4434'
      } else {
        ctx.fillStyle = '#B9A78D'
      }

      phase += mode === 'recording' ? 0.12 : mode === 'speaking' ? 0.14 : 0.05

      for (let i = 0; i < barCount; i++) {
        let ratio = 0.08
        if (mode === 'recording' && dataArray) {
          const idx = Math.min(dataArray.length - 1, Math.floor((i / barCount) * (dataArray.length * 0.7)))
          const energy = dataArray[idx] / 255
          ratio = Math.max(0.12, energy * 0.9 + 0.08 * Math.sin(phase + i * 0.45))
        } else if (mode === 'speaking') {
          const wave = Math.abs(Math.sin(phase + i * 0.35)) * Math.cos(phase * 0.6 - i * 0.18)
          ratio = Math.max(0.12, Math.abs(wave) * 0.85)
        } else if (mode === 'processing') {
          ratio = 0.14 + 0.28 * Math.pow(0.5 + 0.5 * Math.sin(phase * 1.4 - i * 0.3), 2)
        } else {
          ratio = 0.08 + 0.03 * Math.sin(phase + i * 0.35)
        }

        const barHeight = Math.max(4, ratio * (height - 10))
        const x = i * (barWidth + gap)
        const y = centerY - barHeight / 2
        const r = Math.min(barWidth / 2, barHeight / 2)

        ctx.beginPath()
        ctx.roundRect(x, y, barWidth, barHeight, r)
        ctx.fill()
      }

      rafId = requestAnimationFrame(draw)
    }

    draw()

    return () => {
      cancelAnimationFrame(rafId)
      if (source) source.disconnect()
      if (audioCtx && audioCtx.state !== 'closed') {
        audioCtx.close().catch(() => {})
      }
    }
  }, [stream, active, mode])

  return (
    <canvas
      ref={canvasRef}
      width={360}
      height={58}
      className="h-14 w-full max-w-sm"
      aria-label="Audio level visualizer"
    />
  )
}
