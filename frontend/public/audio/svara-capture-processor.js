const TARGET_SAMPLE_RATE = 16000;

function lowPassFilter(input, inputSampleRate, targetSampleRate) {
  if (inputSampleRate <= targetSampleRate || input.length < 8) {
    return input;
  }
  const cutoffHz = Math.min(7200, targetSampleRate * 0.45);
  const fc = cutoffHz / inputSampleRate;
  const taps = 15;
  const half = (taps - 1) >> 1;
  const kernel = new Float32Array(taps);
  let norm = 0;
  for (let n = 0; n < taps; n++) {
    const k = n - half;
    const sinc = k === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * k) / (Math.PI * k);
    const win = 0.5 - 0.5 * Math.cos((2 * Math.PI * n) / (taps - 1));
    kernel[n] = sinc * win;
    norm += kernel[n];
  }
  for (let n = 0; n < taps; n++) {
    kernel[n] /= norm;
  }

  const filtered = new Float32Array(input.length);
  for (let i = 0; i < input.length; i++) {
    let acc = 0;
    for (let k = -half; k <= half; k++) {
      const idx = Math.min(input.length - 1, Math.max(0, i + k));
      acc += input[idx] * kernel[k + half];
    }
    filtered[i] = acc;
  }
  return filtered;
}

function downsampleTo16kPcm(input, inputSampleRate) {
  let samples = input;
  if (inputSampleRate !== TARGET_SAMPLE_RATE) {
    const filtered = lowPassFilter(input, inputSampleRate, TARGET_SAMPLE_RATE);
    const ratio = inputSampleRate / TARGET_SAMPLE_RATE;
    const outputLength = Math.max(1, Math.floor(input.length / ratio));
    samples = new Float32Array(outputLength);
    for (let i = 0; i < outputLength; i++) {
      const pos = i * ratio;
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const s0 = filtered[idx] || 0;
      const s1 = filtered[Math.min(filtered.length - 1, idx + 1)] || s0;
      samples[i] = s0 + (s1 - s0) * frac;
    }
  }

  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    const int16 = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
    view.setInt16(i * 2, Math.max(-32768, Math.min(32767, int16)), true);
  }
  return buffer;
}

class SvaraCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    // ~40ms chunks at the native AudioContext sample rate (e.g. 1920 samples at 48 kHz)
    this.chunkSize = Math.max(512, Math.round(sampleRate * 0.04));
    this.buffer = new Float32Array(this.chunkSize);
    this.offset = 0;
    this.muted = false;
    this.port.onmessage = (event) => {
      if (event.data && event.data.type === "mute") {
        this.muted = Boolean(event.data.muted);
      }
    };
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) {
      return true;
    }
    const channel = input[0];
    let readOffset = 0;
    while (readOffset < channel.length) {
      const remaining = this.chunkSize - this.offset;
      const toCopy = Math.min(remaining, channel.length - readOffset);
      this.buffer.set(channel.subarray(readOffset, readOffset + toCopy), this.offset);
      this.offset += toCopy;
      readOffset += toCopy;

      if (this.offset >= this.chunkSize) {
        const frame = this.buffer;
        let sum = 0;
        for (let i = 0; i < frame.length; i++) {
          sum += frame[i] * frame[i];
        }
        const rms = Math.sqrt(sum / frame.length);
        if (!this.muted) {
          const pcm = downsampleTo16kPcm(frame, sampleRate);
          this.port.postMessage({ type: "audio", pcm, rms }, [pcm]);
        } else {
          this.port.postMessage({ type: "audio", pcm: null, rms: 0 });
        }
        this.buffer = new Float32Array(this.chunkSize);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("svara-capture-processor", SvaraCaptureProcessor);
