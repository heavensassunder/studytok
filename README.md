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
2. **Home:** create a unit (e.g. *Chemistry II*).
3. **Unit:** upload text-based PDF(s), then tap **Generate TikTok Feed**. Swipe vertically through animated concept sketches; tap flashcards to reveal their answers and diagrams. Older saved cards display abstract animated art without needing regeneration; regenerate to request topic-specific scenes.
4. Tap **Generate Quiz** for MCQ and written questions. Written answers are marked by Gemini with feedback and a score. Previous quiz progress is saved.
5. **Feed experience:** optional synthesized *sound effects* (off by default; toggle 🔇 in the feed or in Settings). No speech or narration. Turn animations on/off in Settings; system reduced-motion is respected by default. Choices are saved per browser. Animations and sound are generated locally and don't need additional API calls or files.

The app rotates to another key when Gemini reports quota exhaustion or an invalid key. Exhausted keys are retried after active keys on the next request; reset keys in Settings to try them first. If every key fails, the action fails visibly rather than inventing unrelated study material. Manual model selection helps if Google retires a model.

## Limitations & privacy

- PDF only for v1, maximum 20 MB per file. Text-based PDFs work; scanned/image PDFs require OCR first.
- For long PDFs, excerpts distributed across the combined text are used (up to ~24,000 characters per generation). Review AI notes/grades against the PDF; AI can make mistakes. Animated diagrams are simplified concept sketches, **not** accurate simulations or generated video. Content changes require regenerating the feed/quiz.
- PDFs, extracted text, quizzes, and Gemini keys live in `data/` locally, **including keys in plaintext SQLite**. Keep your device and backups private. `data/` is gitignored; never commit it. The PDF files themselves are not uploaded to Google, but **selected extracted text, questions, and written answers are sent to Gemini** during AI operations. Network access is required for those operations.
- This is a single-user local app with no authentication; **do not expose it publicly** or paste keys into a public preview instance.

## Developer check

```sh
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q
# Optional visual-renderer tests for developers with Node installed:
node --test tests/visuals.test.js
```
