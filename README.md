# StudyTok 🎓

A lightweight, local-first study app for **Linux/proot on Android**. Organise PDFs into units, generate a vertical swipeable feed of AI notes, animated concept scenes and flashcards, and take mixed multiple-choice / written-answer quizzes marked by Gemini. No Node, desktop GUI, or cloud database required.

## Run in proot (e.g. Ubuntu/Debian)

```sh
apt update && apt install -y python3 python3-venv
# Clone or copy this repo, then:
cd studytok
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your Android browser (Termux/proot and browser share the phone's loopback interface). For other devices on your trusted LAN only, use `--host 0.0.0.0` instead; **the app has no login** and anyone with access to its port could read your PDFs and modify your Gemini keys.

To stop, press `Ctrl+C`. You can create a browser home-screen shortcut for app-like access.

## How to study

1. **Settings → Keys:** add one or more Gemini API keys from [Google AI Studio](https://aistudio.google.com/apikey). Pick an available model (default: `gemini-2.5-flash`) and test a key using ⚡. The free tier and available models are determined by Google and may change.
2. **Home:** try **Professor Stick (sample)** to see the chalkboard flow without a PDF or key (sample XP is temporary). Then create a unit (e.g. *Chemistry II*).
3. **Unit:** upload text-based PDF(s), then tap **Generate more cards**. Cards are **added** to a permanent per-unit history rather than replacing your old ones. StudyTok rotates through PDF pages (including later pages on long documents), asks Gemini for concepts not previously covered, and filters likely duplicates locally. If none are found, it says so rather than adding repeated cards. Each request still uses a Gemini key; adding another PDF can provide new topics.
4. **History:** open the History tab to pick a unit, or tap **Continue history** in a unit. Your position is saved per unit and resumes **after the last card you viewed**. At the end, you see an explicit *You're all caught up* screen. Use **Restart history** to revisit from card 1 without deleting anything; new cards appear after the old ones. Bookmarks are a separate shortlist and continue to work.
5. New scene cards play as a **Professor Stick chalkboard mini-lesson**: hook → optional two-choice prediction → roughly 7-second visual explanation → recap. Pick an answer or skip guessing to watch; tap **Again**, **Got it · Next** or **Skip card**, or swipe upward. Correct first guesses earn 5 XP; marking a concept as learned earns 10 XP once per concept. XP and correct-guess streak are kept in this browser, not synchronized across devices. Flashcards without a scene still flip as before. Scenes use original fixed SVG templates and safe labels, not arbitrary AI-generated code or video.
6. Tap **Generate Quiz** for MCQ and written questions. Written answers are marked by Gemini with feedback and a score. Previous quiz progress is saved.
7. Tap **🔖 Save** on a feed card to bookmark a concept. **Saved** in the bottom bar lets you revisit it across units. Bookmarks store a copy of the card locally, so generating more cards or deleting its original PDF won't remove them; deleting the unit removes its bookmarks.
8. **Ask the card:** tap **✦ Ask** next to any feed or saved concept. Choose 🌱 ELI5, 📖 Normal or 🎓 Exam level, then ask a follow-up or request an explanation. Each request uses Gemini and local per-page retrieval from PDFs currently in that unit; the response links to the original PDF and cites its page (browser PDF page jumping varies by device). Older PDFs are indexed by page when first asked. If no relevant page is found, the app declines rather than making up a source. The difficulty choice is saved in your browser. Revisit the cited page: retrieval and AI can miss information or make mistakes.
9. **Feed experience:** optional synthesized *sound effects* (off by default; toggle 🔇 in feed or Settings), including little pops and reveals. Optional quiet, locally synthesized **ambient music** (off by default; toggle ♪ in feed or Settings); choose Calm or Focus pulse and adjust volume. Music pauses outside the feed, while asking, and when the browser is hidden. No speech or narration. Turn animations on/off in Settings; system reduced-motion is respected by default. Audio and motion preferences are saved per browser. No extra API calls or audio files for playback.

The app rotates to another key when Gemini reports quota exhaustion or an invalid key. Exhausted keys are retried after active keys on the next request; reset keys in Settings to try them first. If every key fails, the action fails visibly rather than inventing unrelated study material. Manual model selection helps if Google retires a model.

## Limitations & privacy

- PDF only for v1, maximum 20 MB per file. Text-based PDFs work; scanned/image PDFs require OCR first. Deleting a source PDF means Ask can no longer use its pages, even if a bookmarked card remains.
- Generation uses a rotating window of approximately 18,000 characters from the unit's indexed PDF pages per request; it does not cover every page in one pass. Similarity checks are approximate: related concepts can still overlap, and a genuinely distinct card may occasionally be filtered. When StudyTok finds no new cards it does **not** prove the whole PDF has been covered; try generating again (the page window advances) or add more material. Review AI notes/grades against the PDF; AI can make mistakes. Animated diagrams are simplified concept sketches, **not** accurate simulations or generated video. Gemini may omit a valid prediction or scene. Changes to PDF content do not automatically rewrite existing cards; adding material can create new cards, and quizzes need regenerating.
- PDFs, extracted text, quizzes, and Gemini keys live in `data/` locally, **including keys in plaintext SQLite**. Keep your device and backups private. `data/` is gitignored; never commit it. The PDF files themselves are not uploaded to Google, but **selected extracted text, questions, difficulty choices, and written answers are sent to Gemini** during AI operations. Network access is required for those operations.
- This is a single-user local app with no authentication; **do not expose it publicly** or paste keys into a public preview instance.

## Developer check

```sh
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q
# Optional visual-renderer tests for developers with Node installed:
node --test tests/visuals.test.js
```
