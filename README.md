# All In One Bot

Telegram bot built with python-telegram-bot v21 (async).

## Railway variables
| Name | Required | Description |
|------|----------|-------------|
| BOT_TOKEN | yes | Token from @BotFather |
| OWNER_ID | yes | Your numeric Telegram user ID |
| MONGO_URI | no | MongoDB connection string. If empty, data is stored in memory (lost on restart) |
| DB_NAME | no | MongoDB database name (default: allinonebot) |
| BOT_NAME | no | Name shown in the welcome message |
| CONTACT_URL | no | Link used by the "Contact Owner" button |

Start command: `python -m bot.main` (already set in `Procfile`).

## Structure
```
bot/
  main.py            entry point
  config.py          env variables
  commands.py        auto command menu
  database/          memory + MongoDB backends
  utils/             helpers, caption swap engine
  modules/           gate, start, channels, caption_swap, panel, router
```
