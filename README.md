# What-If Story Bot (GitHub + Telegram + YouTube Shorts, all free)

You message a Telegram bot. It walks you through the What-If Story Engine stages (duration -> idea -> story),
writes the story with a free LLM, draws the animation itself, records a narrator voice, and posts it to YouTube.
Nothing runs on your computer. Everything runs in GitHub Actions.

## What it is (and isn't)
- **No paid video/image site is used.** Free AI video generators don't exist at this quality, so the bot has its own
  renderer (`bot/render.py`): FLAT 2D characters (white circle faces, thick outlines, flat colour hair/shirts, thin black line limbs)
  in a perspective, shaded 3D-looking world. It is code-drawn animation, simpler than AI video.
- Free LLMs: Groq, Google Gemini, OpenRouter free models (it falls back from one to the next).
- Free voice: Microsoft Edge neural voices through `edge-tts` (espeak-ng as a backup).
- YouTube Data API v3 for posting (free quota; ~6 uploads/day on the default quota).

## One-time setup (all doable from a phone browser)
1. **Create a GitHub repo** (public = unlimited free Actions minutes; private = 2000 min/month) and upload this folder.
   Settings -> Actions -> General -> Workflow permissions -> **Read and write**.
2. **Telegram**: talk to @BotFather, `/newbot`, copy the token. Send your new bot any message, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}`. That is your chat id.
3. **Free LLM keys** (get at least one; two or three is more reliable):
   - Groq: console.groq.com -> API Keys
   - Gemini: aistudio.google.com -> Get API key
   - OpenRouter: openrouter.ai -> Keys (uses `:free` models)
   Free model names change. If a provider starts failing, set repo **Variables** or edit the defaults in `bot/llm.py`
   (`GROQ_MODEL`, `GEMINI_MODEL`, `OPENROUTER_MODEL`).
4. **YouTube** (needed only for auto-posting; without it the bot just sends the video to Telegram):
   - console.cloud.google.com -> new project -> enable **YouTube Data API v3**.
   - OAuth consent screen: External. Add your Google account as a test user, then **Publish app (In production)**.
     Apps left in "Testing" make refresh tokens expire after 7 days.
   - Credentials -> OAuth client ID -> **Web application**, authorized redirect URI `https://developers.google.com/oauthplayground`.
   - Open developers.google.com/oauthplayground -> gear icon -> "Use your own OAuth credentials" -> paste client id/secret.
     Authorize scope `https://www.googleapis.com/auth/youtube.upload`, exchange for tokens, copy the **refresh token**.
5. **Repo secrets** (Settings -> Secrets and variables -> Actions): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`,
   `GROQ_API_KEY` / `GEMINI_API_KEY` / `OPENROUTER_API_KEY` (whichever you have), `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
   Optional **Variables**: `YT_PRIVACY` (`public`, `unlisted`, `private`; default `public`), `TTS_VOICE`.
6. Actions tab -> enable workflows -> run **poll** once manually.

## Using it
- `/video` starts the flow (duration -> "do you have an idea?" -> 10 ideas or your own). Shortcut: `/video 60s <your idea>`.
- `/status` shows progress, `/cancel` stops a render, and any other text is answered by the LLM.
- The bot sends progress updates, then the finished video, thumbnail frame, titles, description and narration script.

## How it works
- `poll` workflow: cron every 5 minutes, long-polls Telegram for ~4.5 minutes, so replies usually take seconds.
  GitHub can delay cron runs, so occasionally replies take a few minutes. Telegram keeps your messages meanwhile.
- `render` workflow: started by the bot for each video (plan -> draw -> narrate -> upload). Output is also kept as a
  downloadable artifact for 7 days.
- State lives in `state.json` / `job.json`, committed by the bot.

## Honest limits
- **YouTube audit**: videos uploaded through the API by an unverified API project may be forced to private until you pass
  Google's API compliance audit (Google's rule for projects created after July 2020). Set `YT_PRIVACY=private` if you'd rather
  review first. Ask Google for the audit via the YouTube API "Audit and Quota Extension" form; personal channels often get through.
- Videos up to 3 minutes can be Shorts. Longer ones upload as normal videos. 10-minute videos need 60 LLM calls
  and a long render (still inside the 6-hour Actions limit).
- Free LLM tiers have rate limits and can change. The bot retries and rotates providers, but it can still fail; it will tell you.
- Quality depends on the free LLM's scripting. Check the first few videos and tweak prompts in `bot/story.py`.
- Test the renderer locally: `RENDER_SS=1 python -m bot.render tests/sample_story.json out.mp4` (needs ffmpeg + Pillow).
