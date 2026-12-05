export const TARGET_SAMPLE_RATE = 16000;

export type VadConfig = {
  minSpeechRms: number;
  noiseMultiplier: number;
  bargeInMinRms: number;
  bargeInNoiseMultiplier: number;
  bargeInConsecutiveFrames: number;
  hangoverFrames: number;
};

export const DEFAULT_VAD_CONFIG: VadConfig = {
  // The browser's echo cancellation and auto-gain leave a small, steady RMS
  // even in a quiet room. These values deliberately sit above that floor but
  // still preserve normal conversational speech.
  minSpeechRms: 0.018,
  noiseMultiplier: 2.25,
  bargeInMinRms: 0.036,
  bargeInNoiseMultiplier: 3.0,
  bargeInConsecutiveFrames: 4,
  hangoverFrames: 8,
};

export function computeRms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) {
    const s = samples[i];
    sum += s * s;
  }
  return Math.sqrt(sum / samples.length);
}

/**
 * Low-pass filter (Hann-windowed sinc FIR) to prevent aliasing when downsampling,
 * preserving speech frequencies up to ~7.2 kHz for 16 kHz output.
 */
function lowPassFilter(input: Float32Array, inputSampleRate: number, targetSampleRate: number): Float32Array {
  if (inputSampleRate <= targetSampleRate || input.length < 8) {
    return input;
  }
  const cutoffHz = Math.min(7200, targetSampleRate * 0.45);
  const fc = cutoffHz / inputSampleRate;
  const taps = 15; // odd kernel size, zero-phase symmetric
  const half = (taps - 1) >> 1;
  const kernel = new Float32Array(taps);
  let norm = 0;
  for (let n = 0; n < taps; n++) {
    const k = n - half;
    const sinc = k === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * k) / (Math.PI * k);
    const window = 0.5 - 0.5 * Math.cos((2 * Math.PI * n) / (taps - 1));
    kernel[n] = sinc * window;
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

/**
 * Resample mono Float32 audio to 16 kHz with anti-aliasing low-pass filtering
 * and linear interpolation (handles both integer and fractional ratios like 44.1 kHz).
 */
export function resampleTo16kFloat32(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate: number = TARGET_SAMPLE_RATE,
): Float32Array {
  if (input.length === 0) return new Float32Array(0);
  if (inputSampleRate === targetSampleRate) {
    return input;
  }
  const filtered = lowPassFilter(input, inputSampleRate, targetSampleRate);
  const ratio = inputSampleRate / targetSampleRate;
  const outputLength = Math.max(1, Math.floor(input.length / ratio));
  const output = new Float32Array(outputLength);
  for (let i = 0; i < outputLength; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = filtered[idx] ?? 0;
    const s1 = filtered[Math.min(filtered.length - 1, idx + 1)] ?? s0;
    output[i] = s0 + (s1 - s0) * frac;
  }
  return output;
}

/**
 * Convert mono Float32 [-1, 1] samples into little-endian 16-bit signed PCM.
 */
export function float32ToInt16Pcm(samples: Float32Array): ArrayBuffer {
  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    const int16 = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
    view.setInt16(i * 2, Math.max(-32768, Math.min(32767, int16)), true);
  }
  return buffer;
}

export function downsampleTo16kPcm(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate: number = TARGET_SAMPLE_RATE,
): ArrayBuffer {
  const resampled = resampleTo16kFloat32(input, inputSampleRate, targetSampleRate);
  return float32ToInt16Pcm(resampled);
}
