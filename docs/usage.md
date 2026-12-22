# Usage

To use care_token_display in a project:

```python
import token_display
```

## Waiting patients

The board lists the next waiting tokens of each doctor or service with their
expected wait. Set the default with the `SHOW_WAIT_TIMES` and
`WAIT_TIMES_TOKENS_PER_RESOURCE` plugin settings.

| Param                     | Default                   | Description                                                                                    |
| ------------------------- | ------------------------- | ---------------------------------------------------------------------------------------------- |
| `wait_times`              | `SHOW_WAIT_TIMES` setting | `true` or `false`: show or hide the waiting patients on this display.                          |
| `only_with_active_tokens` | `false`                   | `true` hides rooms and counters without tokens. The waiting patients of those rooms stay listed. |

## Audio announcements

The display calls out new tokens with a chime followed by a pre-recorded voice
prompt that spells the token code one character at a time. Audio is assembled
**in the browser** using the Web Audio API from a flat folder of small WAV
fragments shipped with the plugin — no server-side TTS, no extra dependencies,
and no `SpeechSynthesis` (which is unreliable on signage hardware such as
Samsung Tizen / MagicINFO).

A typical announcement plays as:

> *(chime)* "Now serving token, G, zero, zero, one"

The "Now serving token" prefix can be played in multiple languages back to
back for the same token — see [Multi-language announcements](#multi-language-announcements).
Tokens are deduplicated client-side via `localStorage`, so a given token is
announced at most once per display across page refreshes.

### Query parameters

| Param     | Default                   | Description                                                                                                                                                                       |
| --------- | ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `va_lang` | `VA_DEFAULT_LANG` setting | Comma-separated language codes for the prefix announcement (e.g. `en_IN`, `ml_IN,en_IN`). Each code must have a matching `prefix-<code>.wav`. Pass `?va_lang=` (empty) to mute. |

### Muting the voice announcer

The voice announcer is muted by resolving to an empty list of languages. Two
ways to do this:

- Per-request: pass `?va_lang=` with no value (or only invalid codes).
- Globally: configure `VA_DEFAULT_LANG = []` in your plugin settings.

When muted, the page is rendered without the announcer payload or script —
no `localStorage` writes, no fragment fetches — and a plain
`<meta http-equiv="refresh">` drives the periodic reload.

### Multi-language announcements

The chime is language-neutral and reused as-is. Everything else — the
*"Now serving token"* prefix and the per-character utterances — is recorded
per language under a `<lang>/` subdirectory (for example `en_IN/prefix.wav`,
`en_IN/A.wav`, `ml_IN/prefix.wav`, `ml_IN/A.wav`).

The playback order is controlled by:

1. The `?va_lang=` query parameter, if present (comma-separated, e.g.
   `?va_lang=ml_IN,en_IN`).
2. Otherwise, the `VA_DEFAULT_LANG` plugin setting (default: `["en_IN"]`).

For each token, the announcer schedules every configured language pass
back-to-back with a 1-second pause between languages:

```
[chime] [ml_IN/prefix] [ml_IN/G] [ml_IN/0] [ml_IN/0] [ml_IN/1]
  ... 1 second pause ...
[chime] [en_IN/prefix] [en_IN/G] [en_IN/0] [en_IN/0] [en_IN/1]
```

See [Muting the voice announcer](#muting-the-voice-announcer) for how to
disable playback.

### Audio fragments

The fragments live under
`src/token_display/static/token_display/sounds/`:

| File                                | Contents                                                        |
| ----------------------------------- | --------------------------------------------------------------- |
| `chime.wav`                         | Two-tone leading chime (language-neutral).                      |
| `<lang>/prefix.wav`                 | "Now serving token" recorded in `<lang>` (e.g. `en_IN/prefix.wav`). |
| `<lang>/A.wav` … `<lang>/Z.wav`     | Each English letter pronounced in `<lang>`.                     |
| `<lang>/0.wav` … `<lang>/9.wav`     | Each digit pronounced in `<lang>`.                              |

So a configuration with `VA_DEFAULT_LANG = ["en_IN", "ml_IN"]` requires the
`en_IN/` and `ml_IN/` subdirectories to each contain `prefix.wav`, `A.wav` …
`Z.wav` and `0.wav` … `9.wav`. `chime.wav` is shared.

All files must share the same sample format (the bundled placeholders are
22.05 kHz mono 16-bit PCM, but the Web Audio API will resample anything it
can decode). Each fragment should bake in a short trailing pause (~120 ms) so
that consecutive characters do not slur together when concatenated.

### Replacing the placeholder voice

The shipped fragments are auto-generated placeholders using macOS's `say`
utility (or stdlib tones on other platforms). To swap in real recordings:

1. Record one WAV per fragment using the same filenames as above.
2. Use a single voice talent and a consistent peak level (~ -3 dBFS).
3. Trim leading silence aggressively; leave ~120 ms of trailing silence.
4. Drop the new files into
   `src/token_display/static/token_display/sounds/` — no code changes needed.

To regenerate the placeholders at any time, run:

```sh
python scripts/generate_placeholder_fragments.py
```

### Kiosk setup

Most browsers block autoplay until the user interacts with the page. For an
unattended kiosk, launch Chromium with:

```shell
chromium --kiosk \
  --autoplay-policy=no-user-gesture-required \
  "https://<your-care-host>/token_display/sub_queues/<sub_queue_external_ids>/?token=<api_token>"
```

If the display is opened in a normal browser tab, click anywhere on the page
once after loading to unlock audio.

### Graceful degradation

- If the Web Audio API is unavailable, the page renders silently and the
  currently shown tokens are recorded as "announced" so they do not loop on
  every refresh.
- If a fragment fails to load or decode, the announcement is aborted, the
  affected tokens are still marked as announced, and the page reloads on
  schedule.
- The `<meta http-equiv="refresh">` fallback still works with JavaScript
  disabled — the page refreshes on schedule but plays no audio.
