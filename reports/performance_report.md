# SVARA Performance Report

## What is measured

After each HTTP or streaming conversation turn, SVARA stores backend processing duration, outcome and non-sensitive error category in SQLite. The dashboard labels the metric **Backend Turn P95**.

## What it does not measure

Backend Turn P95 is not microphone-to-spoken-response latency. It excludes browser capture, network transport, Deepgram processing, provider queueing and spoken playback. No measured WER, transcription accuracy, provider token usage, voice usage or rupee cost is claimed.

## Evidence

On 2026-12-05, the automated backend suite passed **82 tests**. This verifies deterministic workflow behavior and mocked provider contracts; it is not a production latency benchmark.

Use the live metrics endpoint/dashboard for the current sample count and backend timing. Do not compare it with an end-to-end voice latency target.
