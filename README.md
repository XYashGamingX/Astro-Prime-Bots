> **PUBLIC SOURCE** — This repository is the public copy of the Astro Prime bot.
> It is under the **Astro Prime Public Source License 1.1** (see [LICENSE](LICENSE)).
> You may view, study, run and change it, and share it with credit. You may **not** sell it, host it for others, or remove the branding.
> Databases, real data, credentials, environment files and the private parts are not included.
> © 2026 Astro Prime Developments — [astroprime.xnetsite.xyz](https://astroprime.xnetsite.xyz)

<div align="center">

```
░█▀▀░█▀█░█▀▄░█▀▀░█░█   ░█▀▄░█▀▀░█░█░█▀▀
░█░░░█░█░█░█░█▀▀░▄▀▄   ░█░█░█▀▀░▀▄▀░▀▀█
░▀▀▀░▀▀▀░▀▀░░▀▀▀░▀░▀   ░▀▀░░▀▀▀░░▀░░▀▀▀
```

<h3>Astro Prime Bot — Python Discord Bot + FastAPI Backend</h3>

<p>
  <a href="https://python.org"><img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white"/></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white"/></a>
  <a href="https://discordpy.readthedocs.io"><img src="https://img.shields.io/badge/Discord.py-v2-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Astro_Prime-blueviolet?style=for-the-badge"/></a>
</p>
<p>
  <a href="https://discord.gg/jzuRrDhVXR"><img src="https://img.shields.io/badge/Discord-Join_Server-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
</p>

</div>

---

## ✦ Overview

This folder contains the Astro Prime Discord bot built on `discord.py v2` alongside a `FastAPI` backend that powers the web dashboard. Everything runs from a single `python astroprime.py` command.

```
bot/
├── api/                   FastAPI backend (routes, schemas, db manager)
│   └── routes/            /bot  /guilds  /admin
├── cogs/
│   ├── antinuke/          Antinuke protection event listeners
│   ├── automod/           Automod enforcement event listeners
│   ├── commands/          All slash & prefix command modules
│   ├── events/            General Discord event listeners
│   ├── moderation/        Moderation action modules
│   └── astroprime/             Core Astro Prime feature cogs
├── core/                  Bot client, context, cog base classes
├── games/                 Standalone game logic + button views
├── utils/                 Emoji, tools, sync, Cloudflare tunnel
├── assets/                Fonts, backgrounds, GIFs
└── astroprime.py               Entry point
```

---

## ✦ Features

<table>
<tr>
<td width="50%">

**🛡️ Antinuke**
- Mass ban, kick, channel & role flood detection
- Webhook abuse, bot add, prune protection
- Anti-member update
- Whitelist / unwhitelist system
- Emergency lockdown mode

</td>
<td width="50%">

**🤖 Automod**
- Anti-spam, anti-caps, anti-links
- Anti-invites, mass mention, emoji spam
- Fully configurable per server
- Works alongside Discord's native automod

</td>
</tr>
<tr>
<td>

**🎵 Music**
- Lavalink v4 powered playback
- YouTube, SoundCloud, JioSaavn support
- Queue, loop, shuffle, autoplay
- Seek, rewind, forward controls

</td>
<td>

**⚙️ Moderation**
- Ban, kick, mute, warn, lock, jail
- Snipe, message management
- Full logging system
- Reaction roles, vanity roles, invite tracker

</td>
</tr>
<tr>
<td>

**🎉 Engagement**
- Leveling & XP with leaderboard
- Birthday tracker
- Counting, AFK, autorole, autoresponder
- Sticky messages, booster perks, giveaways

</td>
<td>

**🎮 Games**
- Chess, Battleship, Connect Four
- Wordle, Typeracer, 2048, Memory
- Reaction test, RPS, Tic-tac-toe
- Country guess, Number slider, Lights out

</td>
</tr>
<tr>
<td>

**🌐 API Backend**
- FastAPI with API key auth
- SlowAPI rate limiting
- Structured JSON request logging
- CORS configured for your dashboard domain
- `CORS_ORIGINS` env var for extra domains

</td>
<td>

**🔧 Developer**
- Jishaku eval support
- Application emoji auto-sync
- Slash + prefix commands
- Single `OWNER_IDS` env var controls all permission checks

</td>
</tr>
</table>

---

## ✦ Repositories

| Repository | Access | Licence |
|---|---|---|
| [Astro-Prime-Bots](https://github.com/XYashGamingX/Astro-Prime-Bots) | Public | Astro Prime Public Source License 1.1 |
| [Astro-Prime-Bots-Private](https://github.com/XYashGamingX/Astro-Prime-Bots-Private) | Private | Not public |
| [Astro-Prime-Website-Private](https://github.com/XYashGamingX/Astro-Prime-Website-Private) | Private | Not public |

This public repository is under the Astro Prime Public Source License 1.1 (see [LICENSE](LICENSE)). You may view, study, copy, run, change and share this code with credit. You may not sell or paywall it, host it as a service for others, remove the Astro Prime branding, or claim that you made Astro Prime.

---

## ✦ Emoji Sync

When `EMOJI_SYNC=true`, the bot syncs application emojis on every startup:

| Event | Action |
|---|---|
| New emoji found | Uploaded to application, ID written to `emoji.py` |
| Stale ID detected | `emoji.py` patched automatically |
| No changes | Sync completes instantly, no restart |
| After any patch | Bot restarts so fresh IDs are live |

---

## ✦ Troubleshooting

| Problem | Fix |
|---|---|
| Bot fails to start | Check `TOKEN` and gateway intents in Developer Portal |
| Music not working | Verify `LAVALINK_HOST`, `LAVALINK_SECURE`, `LAVALINK_PORT` |
| Dashboard can't reach API | Check `API_ENABLED=true` and `BOT_API_URL` / `BOT_API_KEY` in the dashboard env |
| CORS errors | Add your Vercel URL to `CORS_ORIGINS` in `.env` |
| Emojis showing as plain text | Run once with `EMOJI_SYNC=true` to upload and patch IDs |
| Tunnel not starting | Check `CF_TUNNEL_TOKEN` is valid and `pycloudflared` is installed |
| Want to add an owner | Add their ID to `OWNER_IDS` in `.env` — no code changes needed |

---

<div align="center">

## ✦ Astro Prime

*Built for protection. Designed for style.*

<a href="https://discord.gg/jzuRrDhVXR"><img src="https://discord.com/api/guilds/1301573144817045524/widget.png?style=banner2" alt="Astro Prime Development Discord Server" width="480"/></a>

<p>
  <a href="https://discord.gg/jzuRrDhVXR"><img src="https://img.shields.io/badge/Discord-Join_Server-5865F2?style=for-the-badge&logo=discord&logoColor=white"/></a>
</p>

© 2026 Astro Prime — Astro Prime Public Source License 1.1

</div>
