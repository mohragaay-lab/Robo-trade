"""Telegram messages and one-tap approvals, using the Telegram Bot API directly."""
from __future__ import annotations

import time

import httpx

API = "https://api.telegram.org/bot{token}/{method}"


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat = chat_id
        self.http = httpx.Client(timeout=40)

    def _call(self, method: str, **params):
        r = self.http.post(API.format(token=self.token, method=method), json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
        return data["result"]

    def send(self, text: str) -> None:
        try:
            self._call("sendMessage", chat_id=self.chat, text=text[:4000])
        except Exception as exc:
            print(f"(Telegram message not sent: {exc})")

    def ask(self, text: str, minutes: float) -> str | None:
        """Send a question with Approve / Skip buttons. Returns 'yes', 'no', or None if no answer in time."""
        updates = self._call("getUpdates", timeout=0)
        offset = updates[-1]["update_id"] + 1 if updates else None
        tag = str(int(time.time()))
        msg = self._call("sendMessage", chat_id=self.chat, text=text[:4000], reply_markup={"inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"yes:{tag}"}, {"text": "❌ Skip", "callback_data": f"no:{tag}"}]]})
        end = time.time() + minutes * 60
        while time.time() < end:
            wait = int(min(30, max(1, end - time.time())))
            params = {"timeout": wait, "allowed_updates": ["callback_query"]}
            if offset is not None:
                params["offset"] = offset
            try:
                ups = self._call("getUpdates", **params)
            except Exception:
                time.sleep(5)
                continue
            for u in ups:
                offset = u["update_id"] + 1
                cq = u.get("callback_query")
                if not cq or str(cq.get("message", {}).get("chat", {}).get("id")) != str(self.chat):
                    continue
                answer, _, got_tag = (cq.get("data") or "").partition(":")
                if got_tag != tag:
                    continue
                self._call("answerCallbackQuery", callback_query_id=cq["id"], text="Got it")
                done = "✅ Approved" if answer == "yes" else "❌ Skipped"
                try:
                    self._call("editMessageText", chat_id=self.chat, message_id=msg["message_id"], text=f"{text[:3900]}\n\n{done}")
                except Exception:
                    pass
                return "yes" if answer == "yes" else "no"
        try:
            self._call("editMessageText", chat_id=self.chat, message_id=msg["message_id"], text=f"{text[:3900]}\n\n⌛ No answer in time, nothing was sent.")
        except Exception:
            pass
        return None


def find_chat_id(token: str) -> list[tuple[str, str]]:
    """After you send any message to your bot, this returns (chat id, name) pairs it has seen."""
    r = httpx.get(API.format(token=token, method="getUpdates"), timeout=20).json()
    if not r.get("ok"):
        raise SystemExit(f"Telegram said: {r.get('description')}. Check TELEGRAM_BOT_TOKEN.")
    seen = {}
    for u in r["result"]:
        m = u.get("message") or u.get("edited_message") or {}
        c = m.get("chat") or {}
        if c.get("id"):
            seen[str(c["id"])] = c.get("first_name") or c.get("title") or ""
    return list(seen.items())
