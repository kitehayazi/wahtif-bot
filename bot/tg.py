"""Minimal Telegram Bot API helper. Only the owner's chat is ever served."""
import os
import requests

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
OWNER = int(os.environ.get("TELEGRAM_CHAT_ID", "0") or 0)
API = f"https://api.telegram.org/bot{TOKEN}"


def send(text):
    text = str(text)
    for i in range(0, len(text), 3900):
        try:
            requests.post(API + "/sendMessage",
                          json={"chat_id": OWNER, "text": text[i:i + 3900],
                                "disable_web_page_preview": True}, timeout=30)
        except Exception as e:
            print("telegram send failed:", e)


def updates(offset, wait=25):
    try:
        r = requests.get(API + "/getUpdates",
                         params={"offset": offset, "timeout": wait,
                                 "allowed_updates": '["message"]'},
                         timeout=wait + 15).json()
        return r.get("result", [])
    except Exception as e:
        print("getUpdates failed:", e)
        return []


def _upload(method, field, path, caption=None, **extra):
    try:
        with open(path, "rb") as f:
            data = {"chat_id": OWNER, **extra}
            if caption:
                data["caption"] = caption[:1000]
            r = requests.post(API + "/" + method, data=data,
                              files={field: f}, timeout=300)
        if not r.ok:
            print(method, "failed:", r.text[:300])
        return r.ok
    except Exception as e:
        print(method, "error:", e)
        return False


def send_video(path, caption=None):
    return _upload("sendVideo", "video", path, caption, supports_streaming="true")


def send_photo(path, caption=None):
    return _upload("sendPhoto", "photo", path, caption)


def send_document(path, caption=None):
    return _upload("sendDocument", "document", path, caption)
