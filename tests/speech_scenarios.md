# SVARA speech test plan

This is a manual, privacy-safe evaluation plan for the English (India) demo
transcription path. Use a developer reading the synthetic phrases below; do not
include real names, phone numbers, or customer data. Audio is sent to the
configured speech provider and is not included in this repository.

## Scenarios

| Condition | Spoken reference | What to verify |
|---|---|---|
| Normal pace | “I would like to book a consultation for tomorrow at ten thirty.” | Words and time are represented clearly; transcript appears for review before submission. |
| Short pause | “What time do you open… on Saturday?” | Pauses do not silently submit partial text. |
| Service name | “I need an express repair appointment.” | “Express repair” is recognized and can be corrected before sending. |
| Booking reference | “Please help me with booking SVR-DEMO01.” | Letters and digits are shown for review; do not proceed with an incorrect reference. |
| Quiet speech | Repeat the booking sentence quietly at normal distance. | Empty or unclear results produce an explicit retry message. |
| Background sound | Repeat the hours question with low-level room noise. | Review the displayed transcript; note omissions or substitutions. |
| Silence | Record several seconds without speaking. | No blank or invented request is sent to the conversation API. |

## Procedure and reporting

1. Confirm microphone permission and backend provider configuration.
2. Record each phrase once at a normal speaking distance. Record again only
   when testing the explicit retry path.
3. Compare the displayed transcript to the spoken reference before sending.
   Verify that editing the transcript changes what reaches the assistant.
4. Record the condition, exact transcript, whether a correction was needed,
   and any provider/browser error. Do not retain the audio.
5. If calculating word error rate, use the same fixed phrase set and report
   the number of samples and aggregate substitutions, deletions, and
   insertions. Do not turn this small demo set into a broad accuracy claim.

## Current evidence

- The API adapter requests Deepgram Nova-3 with `en-IN`; the browser records
  mono audio with echo cancellation, noise suppression, and automatic gain
  control when supported.
- The UI now shows the recognized transcript for review and correction before
  sending it to the conversation endpoint.
- The current backend returns transcript text without a confidence score.
  Treat every result as requiring review; double-check names, dates, and times.
  Do not report a confidence-based accuracy result unless the backend exposes
  and validates a confidence value.
- Automated backend tests mock the provider. They verify the request contract,
  not recognition quality.
- Real speech samples have not been evaluated. In the last browser check,
  microphone permission was denied, so no accuracy score is available.
