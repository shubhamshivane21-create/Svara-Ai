import test from "node:test";
import assert from "node:assert/strict";
import {
  computeRms,
  downsampleTo16kPcm,
  float32ToInt16Pcm,
  resampleTo16kFloat32,
} from "../src/audio/pcmResampler.ts";

function sineWave(freqHz: number, sampleRate: number, durationSec: number, amplitude = 0.5): Float32Array {
  const length = Math.floor(sampleRate * durationSec);
  const out = new Float32Array(length);
  for (let i = 0; i < length; i++) {
    out[i] = amplitude * Math.sin((2 * Math.PI * freqHz * i) / sampleRate);
  }
  return out;
}

test("48 kHz -> 16 kHz downsampling produces exact expected sample count and Int16 byte length", () => {
  const input = sineWave(1000, 48000, 0.04, 0.5); // 1920 samples = 40ms
  const pcm = downsampleTo16kPcm(input, 48000);
  assert.equal(pcm.byteLength, 640 * 2); // 640 samples * 2 bytes
});

test("44.1 kHz -> 16 kHz fractional downsampling produces valid Int16 PCM without NaN or clipping", () => {
  const input = sineWave(440, 44100, 0.05, 0.8);
  const resampled = resampleTo16kFloat32(input, 44100);
  assert.equal(resampled.length, Math.floor(input.length / (44100 / 16000)));
  for (let i = 0; i < resampled.length; i++) {
    assert.ok(Number.isFinite(resampled[i]));
    assert.ok(Math.abs(resampled[i]) <= 1.0);
  }
  const pcm = float32ToInt16Pcm(resampled);
  assert.equal(pcm.byteLength, resampled.length * 2);
});

test("anti-aliasing filter preserves 1 kHz speech frequency and attenuates >12 kHz ultrasonic tone", () => {
  const speechTone = sineWave(1000, 48000, 0.05, 0.5);
  const highFreqNoise = sineWave(15000, 48000, 0.05, 0.5);

  const speechOut = resampleTo16kFloat32(speechTone, 48000);
  const highFreqOut = resampleTo16kFloat32(highFreqNoise, 48000);

  const speechRms = computeRms(speechOut.subarray(16, speechOut.length - 16));
  const highFreqRms = computeRms(highFreqOut.subarray(16, highFreqOut.length - 16));

  assert.ok(speechRms > 0.25, `Expected 1 kHz speech RMS > 0.25, got ${speechRms}`);
  assert.ok(highFreqRms < 0.08, `Expected 15 kHz attenuated RMS < 0.08, got ${highFreqRms}`);
});

test("float32ToInt16Pcm clamps out-of-range samples and writes little-endian signed 16-bit PCM", () => {
  const samples = new Float32Array([-1.5, -1.0, 0.0, 1.0, 1.5]);
  const pcm = float32ToInt16Pcm(samples);
  const view = new DataView(pcm);
  assert.equal(view.getInt16(0, true), -32768);
  assert.equal(view.getInt16(2, true), -32768);
  assert.equal(view.getInt16(4, true), 0);
  assert.equal(view.getInt16(6, true), 32767);
  assert.equal(view.getInt16(8, true), 32767);
});

test("16 kHz input passes through without length distortion", () => {
  const input = sineWave(800, 16000, 0.02, 0.4);
  const resampled = resampleTo16kFloat32(input, 16000);
  assert.equal(resampled.length, input.length);
});
