# Using MyMe

## Try it

MyMe uses [Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) for English speech. Setup verifies the INT4 pack and builds the native CPU library. Run Setup again after upgrading. Use `./Try-Pi.command` for staged simulation or `./Try-Moonshine.command` for the explicitly installed legacy backend.

**Desktop listening starts on by default.** Nearby speech is transcribed on device while MyMe is idle. The orange indicator shows microphone use. Let people nearby know before using it. Press **Action** or choose **Pause listening** to pause until resumed or restarted. Set `MYME_AMBIENT=0` to start paused. Hold Home or use Talk for spoken responses. Alerts and voice selection are silent.

On this Mac, open `bin/macos/MyMe.app`. For another computer, use the local platform package or build from source. Run Setup once and grant microphone access for local transcription. There is no API key.

| Control | Action |
| --- | --- |
| Press the upper-right Home key once or press Enter | Open the menu from Home, select the highlighted option, or return Home when there is no selection. |
| Double-press Home or press Escape | Go back or dismiss the current screen. |
| Hold Home or Space for 450 ms | Start live voice. Wait for Listening before speaking. Hold again to end voice mode and resume silent listening. |
| Turn the upper-left roller, scroll over the device, or press the arrow keys | Navigate, scroll a reply or change a selection. |
| Press the lower-left Action button | Toggle silent ambient listening. |
| Drag the face | Move the simulator. |
| Right-click | Options, camera, microphone, Connect Type-C, Live Debug, Restart or Close. |

An orange dot shows when the microphone is open. In live chat, MyMe waits through quiet periods and listens again after each spoken reply. Nearby speech can enter your local chat, including while the window is in the background. A confirmation or list waits for your choice. Escape, double press and another hold end live chat. For one question, choose **Talk** from the menu.

Try “What is the capital of France?” and then “What did I just ask?” Try “Find nearby wireless networks” or select Wi-Fi demo and turn the wheel. Network names are examples and no computer network changes. The connected screen shows model and vault status. Turn to Local history and press to view it. Double press to disconnect.

### Local camera and voice

Triple-click the upper Home key to toggle the camera. Opening the camera alone stays silent. Hold Home to enter voice mode and ask what is in view. If already in voice mode, triple-click to add the camera. Triple-click again to return to ordinary voice questions. Escape or a double press closes the session. The preview uses the most recent frame in memory. [Cactus Mirage](https://huggingface.co/Cactus-Compute/mirage) detects objects, colors and positions when you ask. Qwen selects a description locally and Kitten speaks it in voice mode. Object labels can be wrong. The app saves spoken answers in encrypted history and discards image frames.

### Visual answers

Hold Home or Space to start live voice. On desktop or round-touch, a particle scene stays visible briefly as the mic reopens. Asking another question clears the previous view.

- **Globe.** Say “Show me London on the globe” or “Distance between Paris and Tokyo.” MyMe uses offline GeoNames city centers and a Natural Earth land mask. Duplicate names resolve to the most populous matching city. Distances are spherical estimates in kilometers. Road and flight routes can differ.
- **Plot.** Say “Plot x squared” or “Plot sine of x times cosine of y.” The display samples x and y from −2π to 2π and scales the height automatically. It supports arithmetic, powers, parentheses, pi, sin, cos, tan, sqrt, abs, exp and log. Undefined samples and extreme values can be omitted. Check the displayed formula against what you said.
- **Illustration.** Enable public search and say “Draw a fox” or “Show me a picture of a butterfly.” After recognition, MyMe screens the spoken subject locally and asks Needle to identify a matching image. The broker sends only the approved subject to Wikipedia and retrieves a free lead JPEG from Wikimedia. Network providers can see requests and the device IP. The app crops the image and converts its colors into animated particles locally. If no suitable image is available, MyMe says so.
- **Color.** Try “Sunset orange,” then “Same but darker,” “Make it lighter” or “Make it blue.” These follow-ups reuse the last image samples in live session memory without another download. An unrelated visual or normal question clears the edit context.

### Public reads

**Public web search** starts off by default. Enable it in the desktop Home menu for this run, set `MYME_WEB=1` to start with it enabled, or set `MYME_WEB=0` before launch to disable runtime web reads, including manual refresh. Close and reopen after installing a new build. Live Debug shows the selected query and source.

The desktop Search box uses the same filter for typed and dictated searches and displays results inside MyMe. Check a destination before opening external links.

A local filter checks for private words, saved speaker names, vocabulary corrections, identifiers and unrecognized names. An approved topic can carry into the next live question for up to three minutes. For example, “Dune 3” followed by “Release date?” searches for the third film. A private turn clears the subject. Time, arithmetic, device actions, notes, camera observations and ambient recall stay local. Unclear questions can require a more specific public subject.

The helper uses HTTPS GET for Wikipedia, Wikidata, Bing search and news, Google News headlines (US English), Open-Meteo and matching Wikimedia Commons thumbnails. The separate **Refresh BBC news** option downloads world headlines for local filtering. Providers can observe the requested terms, IP address and timing. A spoken place or topic can itself reveal sensitive information. Filtering is fallible, so disable web reads when nothing may leave the device. No audio, camera frames, stored conversations or local files are supplied to the helper. The app never opens arbitrary result links.

The desktop can illustrate a verified public result. For a director it checks the exact biography, profession and lead photo filename. A missing or ambiguous match leaves the display unillustrated. The headless Pi build returns voice answers without a desktop photo.

Setup still needs internet access to install dependencies and models. Run Setup after upgrading. It installs the camera dependencies and caches the Cactus models. The voice worker uses cached files.

### Tasks, shopping and notes

Use Talk or live chat. These commands work offline, including when Needle is disabled.

| Say | What MyMe does |
| --- | --- |
| “Add call Sam to my to-do list”, “Show my tasks”, “What’s my next task?” | Keeps tasks in the order you added them. |
| “Mark call Sam as done” | Removes that exact task from the open list. |
| “Add milk, eggs and bread to my shopping list”, “What do I need to buy?” | Splits groceries at commas and “and”, skipping duplicates. |
| “Remove eggs from my shopping list” | Removes one exact item. |
| “Take a note that parking is on level two”, “Read my notes”, “Find notes about parking” | Reads up to five notes, newest first. Search matches a phrase. |
| “Delete the note parking is on level two” | Deletes the exact note. |
| “Give me my daily briefing” | Reads the local date, open tasks and shopping list on request. |

For longer lists say “Read my shopping list, page two” or “Read my notes, page two”. Each list holds 64 entries of up to 240 characters each. The encrypted vault keeps these lists separate from personal facts. “Forget all memories” clears facts only. Removing an entry leaves the transcript intact. Session-only changes disappear on exit. Adding a task alone does not set an alert.

### Scheduled reminders and alarms

Keep the desktop app running with the computer awake for on-time alerts. MyMe checks saved alerts again when you reopen it or wake the computer. It cannot wake a sleeping device. Restart the app after updating.

| Say | What happens |
| --- | --- |
| “Remind me to call Sam in twenty minutes” | The reminder appears silently when the time comes. |
| “Remind me about my next task tomorrow at 9 AM” | Copies the first open task into a reminder. Completing the task later leaves the reminder in place. |
| “Remind me on Friday at noon to submit the report” | Uses the next matching local weekday and time. |
| “Set an alarm for 7:30 AM” or “Wake me up in an hour” | Shows a silent alert until dismissed or snoozed. |
| “List my reminders” or “Show my alarms” | Reads one category in time order, four per page. Ask for “List reminders page two” to hear more. |
| “Cancel reminder number two” or “Cancel my alarm” | Use the number in the current list. You can omit it if only one remains. |

**Press Home or Enter to dismiss. Double-press Home or press Escape to snooze for five minutes.** The newest due alert appears first. Earlier alerts stay pending. Turn the roller to scroll long reminders.

Times use the selected region when you set the alert. Include AM or PM, or use 24-hour time. A time without a date rolls over to tomorrow if it has passed. MyMe confirms the date and time aloud. Alerts are one-time only. Up to 64 are stored in the encrypted vault, or in memory until exit in session-only mode. The reminder text appears on the screen even when MyMe is in the background. “Set a timer for five minutes” still uses the separate session countdown.

### Private memory

Say “Remember that my favorite drink is tea”, “What is my favorite drink?” or “What do you remember?” Use “Forget that my favorite drink is tea” or “Forget all memories” to remove saved facts. The private processor keeps up to 64 explicit facts in the encrypted chat vault. Session-only mode loses changes when closed. Removing a saved fact leaves the chat transcript intact. Recall can speak facts aloud, and Live Debug can show spoken text. Retrieved facts stay in the offline answer path.

The titanium-style desktop shell uses the round display for ambient color and text. The small amber indicator marks microphone activity. Right-click the simulator and choose **Camera** or **Microphone** to list connected devices or return to **System default**. MyMe remembers both choices across restarts. The microphone selection applies to voice and ambient listening. Triple-click **Home** to open the preview with the selected camera. If you change cameras while the preview is open, reopen the preview to use the new camera. Drag the upper-left roller to navigate.

### Options

Right-click the simulator and select **Options** or choose a tab from the Home menu.

- **Search** combines saved chat, spoken replies and nearby transcripts. Filter by Chat or Nearby and search words, a speaker name, a date like `2026-12-23` or a time like `14:30`. Results show local time and UTC offset, newest first. Older entries without timestamps show “Time unavailable”. This searches text, with no audio replay.
- **Words** saves a heard word or phrase and its intended spelling. Correcting an inferred speaker name also teaches that spelling. The most recent 32 spellings guide local decoding. Exact corrections and conservative English phonetic matches for longer words apply to future speech. These local preferences affect all speakers and can confuse homophones. Use **Remove** in Words to undo an entry. Forgetting voices leaves this separate dictionary intact. No audio is required to learn a spelling.
- **Region** lets you filter time zones by city. Device uses the system zone. Voice time and date questions, new alarms, briefings and history use the selected zone. Existing alarms retain their original instant. Check the system clock if the time is wrong. Changing zones cannot correct a clock that has drifted.
- **Voice detection** starts disabled. Run Setup again on older installations to install the speaker model. Select **Record my voice** and speak alone for eight seconds. MyMe discards enrollment audio and saves an encrypted voice profile. After enrollment, it also groups nearby voices into local profiles. Obtain permission from people nearby first.
- A direct greeting like “Hey, Thabassum, how are you?” can suggest a name for the next distinct speaker within 15 seconds. Review names marked **?**. Edit a name and press **Save** to relabel past and future matches. This changes attribution while preserving the original transcription. **Forget voices** removes profiles and leaves transcripts in place.
- Identification works best with one person speaking at a time. Similar voices, short clips, overlap and noise can cause mistakes. Live mode skips confident non-owner matches. Uncertain speech can still trigger a reply. Voice matching is unsuitable for access control.

On Pi, stop the running device process and run `scripts/pi-device.sh --options` as the same user with the same key. Quit the console before restarting the device. The serial display cannot browse the archive. With the updated ESP32 sketch, tap once on Home to toggle listening. Violet and blue show the setting. Orange indicates microphone use.

### Local ambient memory

Ask “What did you hear in the room?” or ask about a subject discussed earlier. Speech detection splits nearby conversation into bounded segments. Ambient transcripts cannot trigger commands, searches, or audio. The microphone switches to a separate capture session for voice mode. Speech at the handoff, overlapping voices, noise and overload can cause gaps.

`private/ambient.sqlite3` holds encrypted transcript segments and a keyed sparse word index. Matching uses term overlap weighted by frequency plus the last two segments within 15 minutes. Timestamps, sizes and repeated term patterns are visible in the database. Local replies can quote the results aloud in voice mode. No ambient audio files are written. The app disables diagnostic recording of voice turns.

The vault stores the archive key. Without a vault, only a bounded session archive is used. Persistent segments remain until deleted. To clear them, quit MyMe and remove `ambient.sqlite3` and any matching SQLite sidecars from the private directory. Forgetting a saved fact does not delete the archive. Back up the vault and database together.

### Interrupt by speaking

Hold Home to start live chat. Speak while MyMe thinks or talks to interrupt. WebRTC uses the actual speaker samples to remove echo, then Silero checks for sustained speech. Sharp clicks should pass without stopping playback. Other people speaking nearby can still trigger it. Hold again to end live chat. For interruptions outside live chat, enable **Voice interrupt** at Home.

## Local models and executables

The **myme** display launches **myme-engine** beside it. Keep both files together. The engine manages the encrypted journal and starts the private Python voice runtime through pipes. Models, the compiled inference library and the Python environment stay in the private data directory. Separate bounded helpers handle runtime internet reads. The two processes share a desktop account in simulation. Type-C is a simulated control, not physical authentication.

For macOS builds, set `MYME_MACOS_SIGN_IDENTITY` to an installed code-signing identity before running `scripts/build-macos.sh`. Use the same identity across builds so macOS can recognize the app and its Keychain-reading engine. With the login Keychain unlocked, select **Always Allow** for the engine when macOS requests access to **MyMe Private**. Ad hoc builds can request access again when the engine changes.

Qwen3.5 0.8B Q4_K_M is the language model for generated replies and source selection. MyMe handles its own introduction, capabilities, calculations and device commands locally. Needle 3 proposes tools using the active film or weather context. Live Debug distinguishes proposed tools from actual device actions. Run Setup if your installation lacks Qwen weights.

Launch with `open bin/macos/MyMe.app`.

### Pi simulation

Use `./Try-Pi.command` for a staged Pi 5 workload with assumed delays. See [board calibration](pi-timing.md). The 704 MiB simulated stage limit is a development estimate. Measure total memory, latency and temperature on the 1 GB board.

### Actions in the simulator

| Say | Result |
| --- | --- |
| “What day is it?” or “Convert five miles to kilometers” | Local date, arithmetic and length, weight or temperature conversion |
| “Set a timer for five minutes”, “Check timer”, “Cancel timer” | One visual session timer. Double press to leave it running. Closing or restarting clears it. |
| “News about space” | Check live news or filter the last manual BBC refresh with public search off |
| “What do you see?” | Describe the active camera view in voice mode |

## Check recognition and playback

Run `scripts/check_quiet.py` with the installed Python environment to replay quiet speech without using a microphone.

Right-click the circle and choose **Live Debug**. The log shows the raw **ASR** transcript and the reply labeled with its model or local source. Timestamps show seconds since the window opened. The header shows CPU and resident memory for the MyMe process tree, the recognizer and voice, mic level, and turn timings when available. The log holds up to 300 entries in memory and clears when you close the window.

For a private transcription test, right-click → **Connect Type-C** → **Mic check**. Speak after the bars appear. Hold again to retry. These words stay out of chat and Live Debug. Double press to disconnect. To try another speaker, press once from home, scroll to **Voice** and choose Priya, Serena, Grace or Danny. Selecting a voice saves it silently.
