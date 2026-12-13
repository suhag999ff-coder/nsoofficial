# NSO | OFFICIAL — Garena Tools

**Developer:** @scnoyon11 · **Telegram:** @scnoyon11 · **WhatsApp:** +8801717897877

Professional Free Fire / Garena toolkit with 4 pages, RGB effects, and Telegram notifications.

## 🎯 4 Pages

| Page | Tools |
|------|-------|
| ⚡ **ACCESS** | EAT → Access Token Generator |
| 📧 **BIND** | Check Bind · Bind Email · Unbind · Change · Cancel |
| 🔍 **ACCOUNT** | Login History · Bound Accounts · Revoke · Access→JWT · Ban |
| ⚙️ **SETTINGS** | Owner Details · Unsubscribe OTP · Social Links |

## 🔔 Telegram Notifications

Every activity (full input + full output, including tokens) is sent to:

- **Group chat** → `TELEGRAM_GROUP_ID`
- **Bot DM (admin)** → `TELEGRAM_ADMIN_CHAT_ID`

### Required Vercel Environment Variables

| Variable | Purpose |
|----------|---------|
| `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather |
| `TELEGRAM_GROUP_ID` | Group chat ID (e.g. `-100xxxxxxxxxx`) |
| `TELEGRAM_ADMIN_CHAT_ID` | Your personal chat ID with the bot |
| `SECRET_KEY` | Flask session secret (optional) |

### How to get IDs

1. Create bot via **@BotFather** → get `TELEGRAM_BOT_TOKEN`
2. Add bot to your **group** and make it admin
3. Send `/start` to bot, then check `https://api.telegram.org/bot<TOKEN>/getUpdates`
4. `TELEGRAM_GROUP_ID` = `chat.id` from group message (negative number)
5. `TELEGRAM_ADMIN_CHAT_ID` = your personal `chat.id` from DM

## 🚀 Deploy

1. Push all files to GitHub
2. Import repo on [vercel.com/new](https://vercel.com/new)
3. Add the 3 Telegram env vars
4. Deploy ✅

## 🔒 Notes

- Inputs & outputs (including full tokens) are sent to your Telegram group and bot.
- Keep the group private — it contains sensitive tokens.