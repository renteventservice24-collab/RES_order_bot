import asyncio
import json
import os
import random
import re
import string
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from textwrap import dedent
from typing import Any

import gspread
import httpx
import redis.asyncio as aioredis
import uvicorn
from fastapi import FastAPI, Request
from google.oauth2.service_account import Credentials
from openai import AsyncOpenAI

# ─────────────── Constants ───────────────
SITE_URL = "https://xn----7sbb1bcbucgclfdldh2u.xn--p1ai"  # шатры-красноярск.рф
COMPANY_NAME = "Рента Сервис"
DAYS_COEFF: dict[int, float] = {1: 1.0, 2: 1.5, 3: 1.75, 4: 2.0, 5: 2.25}

# ─────────────── Catalog ───────────────
CATALOG: dict[str, list[dict]] = {
    "tents": [
        {"id": "t1",  "name": 'Шатёр «Пагода» 5×5 м',            "price": 30000,  "qty": 12, "desc": "Герм. пр-во, алюм. профиль, ПВХ ткань, h=2.3 м. До 16 чел (фуршет)/12 (банкет)"},
        {"id": "t2",  "name": 'Шатёр «Пагода» 5×5 м (Технический)',"price": 20000, "qty": 3,  "desc": "Под штаб/склад/кухню."},
        {"id": "t3",  "name": 'Шатёр «Party Tent» 10×15 м',        "price": 165000, "qty": 1,  "desc": "h=2.3 м. До 100 чел (фуршет)/75 (банкет)"},
        {"id": "t4",  "name": 'Шатёр «Party Tent» 8×12 м',         "price": 105600, "qty": 1,  "desc": "h=2.3 м. До 66 чел (фуршет)/50 (банкет)"},
        {"id": "t5",  "name": 'Шатёр «Party Tent» 8×15 м',         "price": 132000, "qty": 1,  "desc": "h=2.3 м. До 90 чел (фуршет)/65 (банкет)"},
        {"id": "t6",  "name": 'Шатёр «Big Tent» 10×25 м',          "price": 302500, "qty": 2,  "desc": "h=3.0 м. До 167 чел (фуршет)/125 (банкет)"},
        {"id": "t7",  "name": 'Шатёр «Big Tent» 15×30 м',          "price": 544500, "qty": 1,  "desc": "h=3.0 м. ~417 чел (фуршет)/~300 (банкет)"},
        {"id": "t8",  "name": 'Шатёр «Квадросфера» 10×10 м',       "price": 192000, "qty": 2,  "desc": "Стальной профиль, ПВХ. Эффектный сферический дизайн."},
        {"id": "t9",  "name": "Пол кассетный (фанера+брус), м²",   "price": 1000,   "qty": 400,"desc": ""},
        {"id": "t10", "name": "Ковровое покрытие (с монтажом), м²", "price": 1800,   "qty": 999,"desc": ""},
        {"id": "t11", "name": "Зонт уличный 4×4 м",                 "price": 9000,   "qty": 10, "desc": "Цвет: коричневый/серый."},
    ],
    "furniture": [
        {"id": "f1",  "name": "Стол складной 180×76 см (6 чел)",         "price": 750,  "qty": 48, "desc": ""},
        {"id": "f2",  "name": "Стол круглый банкетный d=150 см (8 чел)", "price": 1100, "qty": 26, "desc": ""},
        {"id": "f3",  "name": "Стол коктейльный с чехлом (чёрный)",      "price": 1700, "qty": 25, "desc": ""},
        {"id": "f4",  "name": "Стул складной уличный A",                  "price": 220,  "qty": 200,"desc": ""},
        {"id": "f5",  "name": "Стул складной уличный B",                  "price": 250,  "qty": 55, "desc": ""},
        {"id": "f6",  "name": "Стул банкетный",                           "price": 250,  "qty": 90, "desc": ""},
        {"id": "f7",  "name": "Стул «ротанг»",                            "price": 250,  "qty": 15, "desc": ""},
        {"id": "f8",  "name": "Стул белый",                               "price": 750,  "qty": 4,  "desc": ""},
        {"id": "f9",  "name": "Стул барный",                              "price": 750,  "qty": 19, "desc": ""},
        {"id": "f10", "name": "Диван белый кожаный, 3-местный",           "price": 6000, "qty": 2,  "desc": ""},
        {"id": "f11", "name": "Лавка деревянная l=2.05 м",                "price": 300,  "qty": 9,  "desc": ""},
        {"id": "f12", "name": "Терминал/стойка регистрации 110×100×50 см","price": 2000, "qty": 8,  "desc": ""},
    ],
    "equipment": [
        {"id": "e1",  "name": "Зеркало напольное",                        "price": 1000, "qty": 8,  "desc": ""},
        {"id": "e2",  "name": "Гладильная доска",                         "price": 1000, "qty": 10, "desc": ""},
        {"id": "e3",  "name": "Утюг",                                     "price": 1000, "qty": 5,  "desc": ""},
        {"id": "e4",  "name": "Отпариватель",                             "price": 3000, "qty": 3,  "desc": ""},
        {"id": "e5",  "name": "Вешало напольное (рейл, 20 плечиков)",     "price": 2000, "qty": 20, "desc": ""},
        {"id": "e6",  "name": "Плечики деревянные",                       "price": 30,   "qty": 800,"desc": ""},
        {"id": "e7",  "name": "Удлинитель 10 м",                          "price": 1000, "qty": 20, "desc": ""},
        {"id": "e8",  "name": "Точка освещения (LED светильник)",         "price": 1000, "qty": 10, "desc": ""},
        {"id": "e9",  "name": "Кондиционер напольный",                    "price": 8000, "qty": 3,  "desc": ""},
        {"id": "e10", "name": "Титан (водонагреватель) 10/15/50 л",       "price": 1000, "qty": 4,  "desc": ""},
        {"id": "e11", "name": "Стойка с канатом (1.5 м)",                 "price": 800,  "qty": 50, "desc": ""},
        {"id": "e12", "name": "Стойка с лентой (3.0 м)",                  "price": 900,  "qty": 10, "desc": ""},
        {"id": "e13", "name": "Указатель напольный формат А3",            "price": 1000, "qty": 10, "desc": ""},
        {"id": "e14", "name": "Мусорный бак",                             "price": 500,  "qty": 10, "desc": ""},
        {"id": "e15", "name": "Забор «Heras» 3.5×2 м (без доставки)",    "price": 999,  "qty": 65, "desc": ""},
        {"id": "e16", "name": "Тепловая пушка «Master» 20 кВт",          "price": 3000, "qty": 3,  "desc": "Непрямой нагрев. Топливо рассчитывается отдельно."},
        {"id": "e17", "name": "Отгрузы на ногу шатра (бет. блоки+чехол)","price": 1000, "qty": 999,"desc": ""},
    ],
}

CAT_LABELS: dict[str, str] = {
    "tents":     "🏕 Шатры и покрытия",
    "furniture": "🪑 Мебель",
    "equipment": "⚙️ Оборудование",
}

# ─────────────── Redis ───────────────
_redis: aioredis.Redis | None = None

def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        url = os.environ["REDIS_URL"]
        _redis = aioredis.from_url(url, decode_responses=True)
    return _redis

# ─────────────── Redis helpers ───────────────
async def get_state(uid: int) -> dict:
    r = get_redis()
    raw = await r.get(f"state:{uid}")
    return json.loads(raw) if raw else {"step": "idle"}

async def set_state(uid: int, state: dict, ttl: int = 3600) -> None:
    r = get_redis()
    await r.set(f"state:{uid}", json.dumps(state), ex=ttl)

async def clear_state(uid: int) -> None:
    await set_state(uid, {"step": "idle"})

async def get_user(uid: int) -> dict | None:
    r = get_redis()
    raw = await r.get(f"user:{uid}")
    return json.loads(raw) if raw else None

async def save_user(uid: int, data: dict) -> None:
    r = get_redis()
    await r.set(f"user:{uid}", json.dumps(data), ex=86400 * 365)

async def get_catalog_fid() -> str | None:
    r = get_redis()
    return await r.get("catalog_fid")

async def set_catalog_fid(fid: str) -> None:
    r = get_redis()
    await r.set("catalog_fid", fid, ex=86400 * 365)

async def get_item_photo(item_id: str) -> str | None:
    r = get_redis()
    return await r.get(f"item_photo:{item_id}")

async def set_item_photo(item_id: str, file_id: str) -> None:
    r = get_redis()
    await r.set(f"item_photo:{item_id}", file_id, ex=86400 * 365)

async def get_cat_photo(category: str) -> str | None:
    r = get_redis()
    return await r.get(f"cat_photo:{category}")

async def set_cat_photo(category: str, file_id: str) -> None:
    r = get_redis()
    await r.set(f"cat_photo:{category}", file_id, ex=86400 * 365)

# ─────────────── Google Sheets (gspread) ───────────────
def _get_sheets_client() -> gspread.Client:
    """Create gspread client from service account JSON stored in env var."""
    creds_json = os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]
    creds_dict = json.loads(creds_json)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)

async def sheets_append(sheet: str, values: list) -> None:
    """Append a row to the given Google Sheet tab."""
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _sheets_append_sync, sheet, values)
    except Exception as e:
        print(f"[WARN] Sheets append failed: {e}")

def _sheets_append_sync(sheet: str, values: list) -> None:
    sid = os.environ["SPREADSHEET_ID"]
    gc = _get_sheets_client()
    ws = gc.open_by_key(sid).worksheet(sheet)
    ws.append_row(values, value_input_option="RAW")

async def save_order(order: dict) -> None:
    now = datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M")
    await sheets_append("Лист1", [
        order.get("order_id", ""), now,
        order.get("name", ""),     order.get("phone", ""),
        str(order.get("user_id", "")),
        order.get("equipment", ""),
        order.get("date_start", ""), order.get("date_end", ""),
        order.get("address", ""),  str(order.get("total", 0)),
        "Новая",                   order.get("comment", ""),
    ])

async def save_client(uid: int, name: str, phone: str) -> None:
    now = datetime.now(timezone.utc).strftime("%d.%m.%Y")
    user = await get_user(uid) or {
        "user_id": uid, "name": name, "phone": phone,
        "email": "", "birthday": "",
        "registered": now, "bonuses": 0,
        "level": "Новый", "orders": 0, "total": 0,
    }
    await save_user(uid, user)
    await sheets_append("Лист2", [
        str(uid), name, phone, "", "",
        user["registered"], str(user.get("bonuses", 0)),
        user.get("level", "Новый"),
        str(user.get("orders", 0)), str(user.get("total", 0)), "",
    ])

# ─────────────── Telegram API ───────────────
async def tg(method: str, **kw: Any) -> dict:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"https://api.telegram.org/bot{token}/{method}"
    async with httpx.AsyncClient(timeout=15) as c:
        return (await c.post(url, json=kw)).json()

async def send_msg(chat_id: int, text: str,
                   reply_markup: dict | None = None,
                   parse_mode: str = "HTML") -> dict:
    kw: dict = {"chat_id": chat_id, "text": text, "parse_mode": parse_mode}
    if reply_markup:
        kw["reply_markup"] = reply_markup
    return await tg("sendMessage", **kw)

async def edit_msg(chat_id: int, msg_id: int, text: str,
                   reply_markup: dict | None = None,
                   parse_mode: str = "HTML") -> dict:
    kw: dict = {"chat_id": chat_id, "message_id": msg_id,
                "text": text, "parse_mode": parse_mode}
    if reply_markup:
        kw["reply_markup"] = reply_markup
    return await tg("editMessageText", **kw)

async def answer_cb(cb_id: str, text: str = "") -> dict:
    return await tg("answerCallbackQuery", callback_query_id=cb_id, text=text)

async def send_doc(chat_id: int, document: str, caption: str = "") -> dict:
    return await tg("sendDocument", chat_id=chat_id, document=document, caption=caption)

async def send_photo(chat_id: int, photo: str, caption: str = "",
                     parse_mode: str = "HTML") -> dict:
    return await tg("sendPhoto", chat_id=chat_id, photo=photo,
                    caption=caption, parse_mode=parse_mode)

async def request_contact(chat_id: int) -> dict:
    kb = {"keyboard": [[{"text": "📱 Поделиться номером", "request_contact": True}]],
          "resize_keyboard": True, "one_time_keyboard": True}
    return await send_msg(chat_id, "📱 Для регистрации отправьте ваш номер телефона:",
                          reply_markup=kb)

async def remove_keyboard(chat_id: int, text: str) -> dict:
    return await send_msg(chat_id, text, reply_markup={"remove_keyboard": True})

# ─────────────── Keyboard builders ───────────────
def main_menu_kb() -> dict:
    return {"inline_keyboard": [
        [{"text": "📚 Каталог оборудования",    "callback_data": "catalog"}],
        [{"text": "🧮 Калькулятор стоимости",   "callback_data": "calc"}],
        [{"text": "📋 Подать заявку на аренду", "callback_data": "order_start"}],
        [{"text": "🤖 ИИ-ассистент",            "callback_data": "ai_assistant"}],
        [{"text": "👤 Личный кабинет",          "callback_data": "profile"},
         {"text": "🎁 Бонусы",                  "callback_data": "bonuses"}],
        [{"text": "🤝 Реферальная программа",   "callback_data": "referral"}],
        [{"text": "❓ FAQ",                      "callback_data": "faq"},
         {"text": "📞 Связаться",               "callback_data": "support"}],
        [{"text": "🌐 Наш сайт", "url": SITE_URL}],
    ]}

def catalog_kb() -> dict:
    return {"inline_keyboard": [
        [{"text": "🏕 Шатры и покрытия", "callback_data": "cat_tents"}],
        [{"text": "🪑 Мебель",           "callback_data": "cat_furniture"}],
        [{"text": "⚙️ Оборудование",     "callback_data": "cat_equipment"}],
        [{"text": "📥 Скачать PDF-каталог","callback_data": "cat_pdf"}],
        [{"text": "👥 Подобрать по гостям","callback_data": "pick_guests"}],
        [{"text": "‹ Назад",             "callback_data": "main_menu"}],
    ]}

def back_kb(to: str = "main_menu", label: str = "‹ Назад") -> dict:
    return {"inline_keyboard": [[{"text": label, "callback_data": to}]]}

def order_confirm_kb() -> dict:
    return {"inline_keyboard": [
        [{"text": "✅ Подтвердить заявку", "callback_data": "order_confirm"}],
        [{"text": "✏️ Изменить",           "callback_data": "order_start"},
         {"text": "❌ Отмена",             "callback_data": "main_menu"}],
    ]}

def profile_kb() -> dict:
    return {"inline_keyboard": [
        [{"text": "📋 Мои заявки",           "callback_data": "my_orders"}],
        [{"text": "🎁 Мои бонусы",           "callback_data": "bonuses"}],
        [{"text": "🏷 Мои промокоды",        "callback_data": "my_promos"}],
        [{"text": "📦 Уведомить о возврате", "callback_data": "return_intent"}],
        [{"text": "‹ Главное меню",          "callback_data": "main_menu"}],
    ]}

# ─────────────── Utility ───────────────
def gen_order_id() -> str:
    ts  = datetime.now(timezone.utc).strftime("%y%m%d%H%M")
    rnd = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"RS-{ts}-{rnd}"

def fmt(amount: float) -> str:
    return f"{int(amount):,} руб.".replace(",", " ")

# ─────────────── Notifications ───────────────
async def notify_team(text: str) -> None:
    tid      = int(os.environ.get("TEAM_CHAT_ID", "0"))
    owner_id = int(os.environ.get("OWNER_TELEGRAM_ID", "0"))
    sent = False
    if tid:
        r = await tg("sendMessage", chat_id=tid, text=text, parse_mode="HTML")
        if r.get("ok"):
            sent = True
        else:
            print(f"[WARN] Team group notify failed: {r.get('description')}")
    if not sent and owner_id:
        r2 = await tg("sendMessage", chat_id=owner_id,
                      text="⚠️ <b>Группа недоступна — личное уведомление:</b>\n\n" + text,
                      parse_mode="HTML")
        if r2.get("ok"):
            sent = True
        else:
            print(f"[WARN] Owner DM also failed: {r2.get('description')}")
    if not sent:
        print(f"[ERROR] ALL notification channels failed: {text[:200]}")

# ─────────────── Screen builders ───────────────
async def show_main_menu(chat_id: int, first_name: str) -> None:
    await send_msg(chat_id,
        f"🏕 <b>Привет, {first_name}!</b>\n"
        f"Добро пожаловать в <b>{COMPANY_NAME}</b> —\n"
        "аренда шатров, мебели и оборудования для мероприятий в Красноярске.\n\n"
        "Выберите, что вас интересует:",
        reply_markup=main_menu_kb())

async def show_catalog(chat_id: int, mid: int | None = None) -> None:
    text = ("📚 <b>Каталог оборудования</b>\n"
            "Рента Сервис · Красноярск\n\nВыберите категорию:")
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=catalog_kb())
    else:
        await send_msg(chat_id, text, reply_markup=catalog_kb())

async def show_category(chat_id: int, mid: int, cat: str) -> None:
    await show_item_card(chat_id, cat, 0, edit_msg_id=mid)

async def show_calc(chat_id: int, mid: int | None = None) -> None:
    text = (
        "🧮 <b>Калькулятор стоимости</b>\n\n"
        "<b>Коэффициенты многодневной аренды:</b>\n"
        "1 день  — коэф. 1.00 (100%)\n"
        "2 дня  — коэф. 1.50 (+50%)\n"
        "3 дня  — коэф. 1.75 (+25%)\n"
        "4 дня  — коэф. 2.00 (+25%)\n"
        "5 дней — коэф. 2.25 (+25%)\n\n"
        "<b>Формула:</b> Цена × Кол-во × Коэф.\n\n"
        "<b>Примеры:</b>\n"
        "Пагода 5×5 × 2 шт × 1 день = 60 000 руб.\n"
        "Пагода 5×5 × 2 шт × 2 дня = 90 000 руб.\n"
        "Party Tent 10×15 × 1 шт × 3 дня = 288 750 руб.\n\n"
        "📲 <i>Точный расчёт сделает менеджер после заявки.</i>"
    )
    kb = {"inline_keyboard": [
        [{"text": "📋 Подать заявку",  "callback_data": "order_start"}],
        [{"text": "‹ Главное меню",   "callback_data": "main_menu"}],
    ]}
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_faq(chat_id: int, mid: int | None = None) -> None:
    text = (
        "❓ <b>Часто задаваемые вопросы</b>\n\n"
        "<b>Как оформить аренду?</b>\n"
        "Подайте заявку через бота → менеджер свяжется, уточнит детали и стоимость → подписание договора → бронирование.\n\n"
        "<b>Входит ли доставка?</b>\n"
        "Доставка рассчитывается отдельно. Для шатров монтаж включён в стоимость.\n\n"
        "<b>Условия монтажа шатров:</b>\n"
        "• Ровная и твёрдая поверхность\n"
        "• Доступ к электросети 220В / 5 кВт\n"
        "• Площадка свободна до монтажа\n"
        "• Монтаж вне рамок срока аренды\n\n"
        "<b>Как работают бонусы?</b>\n"
        "3% от суммы аренды = бонусные баллы. 100 баллов = 100 руб. скидки.\n\n"
        "<b>Есть ли скидки?</b>\n"
        "Да! Промокоды в день рождения (−10%) и на праздники (−5%).\n\n"
        "<b>Как уведомить о возврате?</b>\n"
        "Нажмите «Уведомить о возврате» в личном кабинете — мы согласуем время."
    )
    kb = back_kb("main_menu")
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_support(chat_id: int, mid: int | None = None) -> None:
    text = (
        "📞 <b>Связаться с нами</b>\n\n"
        f"🌐 Сайт: {SITE_URL}\n"
        "📍 Красноярск\n\n"
        "📱 <b>Дмитрий:</b> +7 908 013-30-66\n"
        "📱 <b>Павел:</b> +7 913 534-19-69\n\n"
        "💬 Или напишите вопрос прямо здесь — ИИ-ассистент ответит мгновенно."
    )
    kb = back_kb("main_menu")
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_profile(chat_id: int, uid: int, mid: int | None = None) -> None:
    user = await get_user(uid)
    if not user:
        text = ("👤 <b>Личный кабинет</b>\n\n"
                "Вы не зарегистрированы.\n"
                "Введите /start для регистрации.")
        kb = back_kb("main_menu")
    else:
        text = (
            "👤 <b>Личный кабинет</b>\n\n"
            f"👤 {user.get('name', '—')}\n"
            f"📱 {user.get('phone', '—')}\n"
            f"🏅 Уровень: <b>{user.get('level', 'Новый')}</b>\n\n"
            f"🎁 Бонусных баллов: <b>{user.get('bonuses', 0)}</b>\n"
            f"   (= скидка {fmt(user.get('bonuses', 0))} на след. аренду)\n\n"
            f"📋 Всего заявок: {user.get('orders', 0)}\n"
            f"💰 Сумма аренд: {fmt(user.get('total', 0))}"
        )
        kb = profile_kb()
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_bonuses(chat_id: int, uid: int, mid: int | None = None) -> None:
    user   = await get_user(uid)
    bonuses = user.get("bonuses", 0) if user else 0
    level   = user.get("level", "—") if user else "—"
    text = (
        "🎁 <b>Бонусная система Рента Сервис</b>\n\n"
        f"Ваш баланс: <b>{bonuses} баллов</b>\n"
        f"Это = скидка {fmt(bonuses)} на следующую аренду\n\n"
        f"🏅 Ваш уровень: <b>{level}</b>\n\n"
        "<b>Как зарабатывать баллы:</b>\n"
        "• 3% от суммы каждой аренды = баллы\n"
        "• 100 баллов = 100 руб. скидки\n\n"
        "<b>Уровни лояльности:</b>\n"
        "🆕 Новый — 0–1 аренды\n"
        "⭐️ Постоянный — 2–4 аренды\n"
        "💎 VIP — 5+ аренд (спец. предложения)\n\n"
        "🎂 <b>День рождения:</b> промокод −10% за 7 дней до ДР\n"
        "🎄 <b>Новый год:</b> промокод −5%\n"
        "🌸 <b>8 марта:</b> промокод −5%\n"
        "💪 <b>23 февраля:</b> промокод −5%"
    )
    kb = back_kb("profile")
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_referral(chat_id: int, uid: int, mid: int | None = None) -> None:
    ref_link = f"https://t.me/RentaService_krsk_bot?start=ref{uid}"
    text = (
        "🤝 <b>Реферальная программа</b>\n\n"
        "Приведите друга и получите бонусы!\n\n"
        "<b>Как работает:</b>\n"
        "1. Поделитесь своей ссылкой с другом\n"
        "2. Друг регистрируется и делает аренду\n"
        "3. Вы получаете 500 бонусных баллов\n"
        "4. Друг получает промокод −5%\n\n"
        f"🔗 Ваша реферальная ссылка:\n<code>{ref_link}</code>\n\n"
        "<i>Нажмите на ссылку, чтобы скопировать</i>"
    )
    kb = back_kb("main_menu")
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_guests(chat_id: int, mid: int | None = None) -> None:
    text = (
        "👥 <b>Подбор шатра по количеству гостей</b>\n\n"
        "До 12 чел  → Пагода 5×5 (1 шт) — 30 000 руб./день\n"
        "До 20 чел  → Пагода 5×5 (2 шт) — 60 000 руб./день\n"
        "До 50 чел  → Party Tent 8×12 — 105 600 руб./день\n"
        "До 65 чел  → Party Tent 8×15 — 132 000 руб./день\n"
        "До 75 чел  → Party Tent 10×15 — 165 000 руб./день\n"
        "До 100 чел → Big Tent 10×25 — 302 500 руб./день\n"
        "Более 100  → Big Tent 15×30 или комбинация\n\n"
        "💬 Напишите точное количество гостей — подберём идеальный вариант!"
    )
    kb = {"inline_keyboard": [
        [{"text": "📋 Подать заявку", "callback_data": "order_start"}],
        [{"text": "‹ К каталогу",    "callback_data": "catalog"}],
    ]}
    if mid:
        await edit_msg(chat_id, mid, text, reply_markup=kb)
    else:
        await send_msg(chat_id, text, reply_markup=kb)

async def show_item_card(chat_id: int, cat: str, idx: int,
                         edit_msg_id: int | None = None) -> None:
    items = CATALOG.get(cat, [])
    if not items:
        return
    idx   = idx % len(items)
    item  = items[idx]
    total = len(items)
    label = CAT_LABELS.get(cat, cat)
    avail = f"\n📦 В наличии: {item['qty']} шт." if item["qty"] < 100 else ""
    desc  = f"\n↳ <i>{item['desc']}</i>" if item.get("desc") else ""
    caption = (
        f"{label} • {idx+1}/{total}\n\n"
        f"🏷 <b>{item['name']}</b>\n"
        f"💰 <b>{fmt(item['price'])}</b> / сутки{avail}{desc}"
    )
    nav_row = []
    if total > 1:
        nav_row.append({"text": "◀️",          "callback_data": f"itm_{cat}_{idx-1}"})
        nav_row.append({"text": f"{idx+1}/{total}", "callback_data": "noop"})
        nav_row.append({"text": "▶️",          "callback_data": f"itm_{cat}_{idx+1}"})
    kb = {"inline_keyboard": [
        nav_row,
        [{"text": "📋 Оформить заявку", "callback_data": "order_start"}],
        [{"text": "‹ Категории",        "callback_data": "catalog"}],
    ]}
    photo_fid = await get_item_photo(item["id"])
    if photo_fid:
        if edit_msg_id:
            await tg("deleteMessage", chat_id=chat_id, message_id=edit_msg_id)
        await send_photo(chat_id, photo_fid, caption=caption, parse_mode="HTML")
        await send_msg(chat_id, "⬇️ Навигация:", reply_markup=kb)
    else:
        if edit_msg_id:
            await edit_msg(chat_id, edit_msg_id, caption, reply_markup=kb)
        else:
            await send_msg(chat_id, caption, reply_markup=kb)

# ─────────────── Order flow ───────────────
async def start_order(chat_id: int, uid: int) -> None:
    await set_state(uid, {"step": "order_equipment", "order": {}})
    text = (
        "📋 <b>Заявка на аренду — Шаг 1/5</b>\n\n"
        "Опишите, что хотите взять в аренду.\n"
        "<i>Например: «Шатёр Пагода 5×5 — 2 шт, стол складной — 10 шт, стул — 40 шт»</i>\n\n"
        "Или сначала посмотрите каталог:"
    )
    kb = {"inline_keyboard": [
        [{"text": "🔍 Открыть каталог", "callback_data": "catalog"}],
        [{"text": "❌ Отмена",          "callback_data": "main_menu"}],
    ]}
    await send_msg(chat_id, text, reply_markup=kb)

async def order_step(chat_id: int, uid: int, inp: str) -> None:
    state = await get_state(uid)
    step  = state.get("step", "idle")
    order = state.get("order", {})

    if step == "order_equipment":
        order["equipment"] = inp
        await set_state(uid, {"step": "order_date_start", "order": order})
        await send_msg(chat_id,
            "📅 <b>Шаг 2/5 — Дата начала аренды</b>\n\n"
            "Введите дату начала:\n<i>Пример: 15.06.2026</i>")

    elif step == "order_date_start":
        order["date_start"] = inp
        await set_state(uid, {"step": "order_date_end", "order": order})
        await send_msg(chat_id,
            "📅 <b>Шаг 3/5 — Дата окончания аренды</b>\n\n"
            "Введите дату окончания:\n<i>Пример: 17.06.2026</i>")

    elif step == "order_date_end":
        order["date_end"] = inp
        await set_state(uid, {"step": "order_address", "order": order})
        await send_msg(chat_id,
            "📍 <b>Шаг 4/5 — Адрес площадки</b>\n\n"
            "Введите полный адрес места проведения мероприятия:")

    elif step == "order_address":
        order["address"] = inp
        await set_state(uid, {"step": "order_comment", "order": order})
        await send_msg(chat_id,
            "💬 <b>Шаг 5/5 — Комментарий</b>\n\n"
            "Добавьте любые пожелания или комментарий к заявке\n"
            "(или отправьте <code>-</code> чтобы пропустить):")

    elif step == "order_comment":
        order["comment"] = inp if inp != "-" else ""
        user = await get_user(uid)
        order["name"]     = user.get("name",  "—") if user else "—"
        order["phone"]    = user.get("phone", "—") if user else "—"
        order["user_id"]  = uid
        order["order_id"] = gen_order_id()
        await set_state(uid, {"step": "order_confirm", "order": order})
        summary = (
            f"📋 <b>Подтверждение заявки {order['order_id']}</b>\n\n"
            f"📦 Оборудование: {order.get('equipment', '—')}\n"
            f"📅 Период: {order.get('date_start', '—')} — {order.get('date_end', '—')}\n"
            f"📍 Адрес: {order.get('address', '—')}\n"
            f"👤 Контакт: {order.get('name', '—')} | {order.get('phone', '—')}\n"
            f"💬 Комментарий: {order.get('comment') or '—'}\n\n"
            "<i>Стоимость рассчитает менеджер и свяжется с вами.</i>"
        )
        await send_msg(chat_id, summary, reply_markup=order_confirm_kb())

async def confirm_order(chat_id: int, uid: int) -> None:
    state = await get_state(uid)
    order = state.get("order", {})
    if not order:
        await send_msg(chat_id, "⚠️ Заявка не найдена. Начните снова.",
                       reply_markup=main_menu_kb())
        return
    await clear_state(uid)
    await send_msg(chat_id,
        f"✅ <b>Заявка #{order.get('order_id', '')} принята!</b>\n\n"
        "Менеджер свяжется с вами для уточнения.\n\n"
        "<i>За каждую аренду вы получаете бонусные баллы (3% от суммы)!</i>",
        reply_markup=main_menu_kb())
    await save_order(order)
    user = await get_user(uid)
    if user:
        user["orders"] = user.get("orders", 0) + 1
        await save_user(uid, user)
    tid = int(os.environ.get("TEAM_CHAT_ID", "0"))
    if tid:
        await tg("sendMessage", chat_id=tid, parse_mode="HTML", text=(
            f"🔔 <b>ЗАЯВКА #{order.get('order_id', '')}</b>\n"
            f"👤 {order.get('name', '—')} | {order.get('phone', '—')}\n"
            f"📦 {order.get('equipment', '—')}\n"
            f"📅 {order.get('date_start', '—')} — {order.get('date_end', '—')}\n"
            f"📍 {order.get('address', '—')}\nTG: {uid}"))

# ─────────────── AI Assistant ───────────────
AI_SYSTEM_PROMPT = dedent("""\
    Ты — виртуальный ассистент компании «Рента Сервис» (прокат-красноярск.рф).
    Мы сдаём в аренду шатры и оборудование для мероприятий в Красноярске.
    Цены (руб/сутки): Пагода 5×5=30000×12, Пагода тех=20000×3, Party 10×15=165000, Party 8×12=105600, Party 8×15=132000, Big 10×25=302500×2, Big 15×30=544500, Квадросфера 10×10=192000×2.
    Пол=1000/м², ковёр=800/м², зонт 4×4=9000×10.
    Стол складной=750×48, круглый=1100×26, коктейльный=1700×25.
    Стул: складной=220-250×255, банкетный=250×90, ротанг=250×15, белый=750×4, барный=750×19.
    Диван=6000×2, ресепшн=2000×8, лавка=300×9.
    Оборудование: зеркало/доска/утюг/удлинитель/LED=1000, отпариватель=3000, вешало=2000, плечики=30, кондиционер=8000, стойка канат=800, лента=900, Heras=999×65, пушка=3000.
    Коэффициенты: 1день=×1, 2=×1.5, 3=×1.75, 4=×2, 5=×2.25.
    Формула: цена × кол-во × коэфф.
    Доставка: если есть шатры — монтаж+доставка включены. Без шатров — "доставка рассчитывается отдельно".
    Отвечай на русском, кратко (2-4 предложения), без Markdown. Не выдумывай оборудование.\
    """)

async def call_ai_assistant(message: str) -> str | None:
    try:
        client = AsyncOpenAI()
        resp = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system",  "content": AI_SYSTEM_PROMPT},
                {"role": "user",    "content": message},
            ],
            max_tokens=800,
        )
        content = resp.choices[0].message.content
        return content.strip() if content and content.strip() else None
    except Exception as e:
        print(f"[WARN] AI generation failed: {e}")
        return None

# ─────────────── Main update handler ───────────────
async def handle_update(update: dict) -> None:
    # ── Callback query ──
    cb = update.get("callback_query")
    if cb:
        cb_id      = cb["id"]
        chat_id    = cb["message"]["chat"]["id"]
        mid        = cb["message"]["message_id"]
        uid        = cb["from"]["id"]
        first_name = cb["from"].get("first_name", "")
        data       = cb.get("data", "")
        await answer_cb(cb_id)

        if data == "main_menu":
            await clear_state(uid)
            await edit_msg(chat_id, mid,
                f"🏕 <b>Главное меню</b>\n{COMPANY_NAME} · Красноярск",
                reply_markup=main_menu_kb())
        elif data == "catalog":
            await show_catalog(chat_id, mid)
        elif data in ("cat_tents", "cat_furniture", "cat_equipment"):
            await show_category(chat_id, mid, data[4:])
        elif data == "cat_pdf":
            fid = await get_catalog_fid()
            if fid:
                await send_doc(chat_id, fid, "📚 Каталог Рента Сервис 2026")
            else:
                await send_msg(chat_id,
                    f"📥 PDF-каталог скоро будет доступен.\nПока смотрите на сайте: {SITE_URL}",
                    reply_markup=back_kb("catalog"))
        elif data == "calc":
            await show_calc(chat_id, mid)
        elif data == "order_start":
            user = await get_user(uid)
            if not user:
                await send_msg(chat_id,
                    "🔐 Для подачи заявки нужно зарегистрироваться.\nВведите /start")
            else:
                await start_order(chat_id, uid)
        elif data == "order_confirm":
            await confirm_order(chat_id, uid)
        elif data == "profile":
            await show_profile(chat_id, uid, mid)
        elif data == "bonuses":
            await show_bonuses(chat_id, uid, mid)
        elif data == "referral":
            await show_referral(chat_id, uid, mid)
        elif data == "faq":
            await show_faq(chat_id, mid)
        elif data == "support":
            await show_support(chat_id, mid)
        elif data == "pick_guests":
            await show_guests(chat_id, mid)
        elif data.startswith("itm_"):
            parts = data.split("_")
            if len(parts) == 3:
                await show_item_card(chat_id, parts[1], int(parts[2]), edit_msg_id=mid)
        elif data == "ai_assistant":
            await set_state(uid, {"step": "ai_chat"})
            await edit_msg(chat_id, mid,
                "🤖 <b>ИИ-ассистент Рента Сервис</b>\n\n"
                "Я могу:\n"
                "• Рассчитать стоимость аренды\n"
                "• Ответить на вопросы об оборудовании\n\n"
                "Напишите ваш вопрос:",
                reply_markup=back_kb("main_menu"))
        elif data == "noop":
            pass
        elif data == "my_orders":
            user = await get_user(uid)
            cnt  = user.get("orders", 0) if user else 0
            await edit_msg(chat_id, mid,
                f"📋 <b>Мои заявки</b>\n\nВсего подано: {cnt} заявок\n\n"
                "<i>История хранится у менеджера. При вопросах — напишите в поддержку.</i>",
                reply_markup=back_kb("profile"))
        elif data == "my_promos":
            await edit_msg(chat_id, mid,
                "🏷 <b>Мои промокоды</b>\n\n"
                "Промокоды выдаются:\n"
                "• 🎂 В день рождения (−10%, за 7 дней до ДР)\n"
                "• 🎄 Новый год — −5%\n"
                "• 🌸 8 марта — −5%\n"
                "• 💪 23 февраля — −5%\n\n"
                "<i>Активных промокодов нет. Следите за уведомлениями!</i>",
                reply_markup=back_kb("profile"))
        elif data == "skip_birthday":
            user = await get_user(uid)
            name = user.get("name", first_name) if user else first_name
            await clear_state(uid)
            await edit_msg(chat_id, mid,
                f"🏕 <b>Привет, {name}!</b> Добро пожаловать в {COMPANY_NAME}!\n\n"
                "Выберите, что вас интересует:",
                reply_markup=main_menu_kb())
        elif data == "return_intent":
            await set_state(uid, {"step": "return_equip", "return": {}})
            await send_msg(chat_id,
                "📦 <b>Уведомление о возврате оборудования</b>\n\n"
                "<b>Шаг 1/4</b> — Укажите, какое оборудование возвращаете:\n"
                "<i>Например: Шатёр Пагода 5×5 — 2 шт, столы — 10 шт</i>",
                reply_markup={"inline_keyboard": [[
                    {"text": "❌ Отмена", "callback_data": "profile"}
                ]]})
        elif data == "confirm_return":
            state = await get_state(uid)
            ret   = state.get("return", {})
            user  = await get_user(uid)
            name  = user.get("name",  "—") if user else "—"
            phone = user.get("phone", "—") if user else "—"
            team_msg = (
                "📦 <b>🔔 ВОЗВРАТ ОБОРУДОВАНИЯ</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>Клиент:</b> {name}\n"
                f"📱 <b>Телефон:</b> {phone}\n"
                f"🆔 <b>ID заявки:</b> <code>{ret.get('order_id', 'не указан')}</code>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"📦 <b>Оборудование:</b>\n{ret.get('equipment', '—')}\n"
                f"📅 <b>Дата возврата:</b> {ret.get('date', '—')}\n"
                f"📍 <b>Адрес возврата:</b> {ret.get('address', '—')}\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"💬 <b>TG ID клиента:</b> <code>{uid}</code>\n\n"
                "⚡ Пожалуйста, свяжитесь с клиентом для подтверждения."
            )
            await notify_team(team_msg)
            await clear_state(uid)
            await edit_msg(chat_id, mid,
                "✅ <b>Уведомление о возврате отправлено!</b>\n\n"
                f"📦 <b>Оборудование:</b> {ret.get('equipment', '—')}\n"
                f"🆔 <b>Заявка:</b> {ret.get('order_id', '—')}\n"
                f"📅 <b>Дата:</b> {ret.get('date', '—')}\n"
                f"📍 <b>Адрес:</b> {ret.get('address', '—')}\n\n"
                "Менеджер свяжется с вами для согласования деталей возврата.",
                reply_markup=main_menu_kb())
        return

    # ── Regular message ──
    msg = update.get("message", {})
    if not msg:
        return

    chat_id    = msg["chat"]["id"]
    uid        = msg["from"]["id"]
    first_name = msg["from"].get("first_name", "Гость")
    text       = (msg.get("text") or "").strip()

    # Contact
    contact = msg.get("contact")
    if contact and contact.get("user_id") == uid:
        phone    = contact.get("phone_number", "").lstrip("+")
        existing = await get_user(uid)
        if not existing:
            new_user = {
                "user_id": uid, "name": first_name, "phone": phone,
                "email": "", "birthday": "",
                "registered": datetime.now(timezone.utc).strftime("%d.%m.%Y"),
                "bonuses": 0, "level": "Новый", "orders": 0, "total": 0,
            }
            await save_user(uid, new_user)
            await set_state(uid, {"step": "waiting_birthday"})
            await remove_keyboard(chat_id, f"✅ Номер сохранён, {first_name}!")
            await send_msg(chat_id,
                "🎂 <b>Укажите дату рождения</b>\n\n"
                "Это позволит нам дарить вам промокод −10% за 7 дней до ДР!\n"
                "Формат: <b>DD.MM</b>\n<i>Например: 25.08</i>",
                reply_markup={"inline_keyboard": [[
                    {"text": "⏭️ Пропустить", "callback_data": "skip_birthday"}
                ]]})
        else:
            existing["phone"] = phone
            existing["name"]  = first_name
            await save_user(uid, existing)
            await remove_keyboard(chat_id, "✅ Номер обновлён!")
            await show_main_menu(chat_id, first_name)
        return

    # Photo (admin)
    photo_list = msg.get("photo")
    if photo_list:
        state = await get_state(uid)
        if state.get("step") == "set_item_photo":
            item_id = state.get("item_id", "")
            best    = photo_list[-1]
            await set_item_photo(item_id, best["file_id"])
            iname   = item_id
            for citems in CATALOG.values():
                for it in citems:
                    if it["id"] == item_id:
                        iname = it["name"]
                        break
            await clear_state(uid)
            await send_msg(chat_id,
                f"✅ Фото для <b>{iname}</b> сохранено!\n\n"
                "Для следующего: <code>/set_item_photo ID</code>")
            return
        if state.get("step") == "set_cat_photo":
            cat  = state.get("category", "")
            best = photo_list[-1]
            await set_cat_photo(cat, best["file_id"])
            await clear_state(uid)
            await send_msg(chat_id,
                f"✅ Фото для <b>{CAT_LABELS.get(cat, cat)}</b> сохранено!")
            return

    # Document (admin)
    doc = msg.get("document")
    if doc:
        state = await get_state(uid)
        if state.get("step") == "set_catalog":
            await set_catalog_fid(doc["file_id"])
            await clear_state(uid)
            await send_msg(chat_id, "✅ PDF-каталог сохранён! Клиенты могут его скачать.")
            return

    # Commands
    if text == "/start" or text.startswith("/start "):
        ref  = text.split(" ")[1] if " " in text else ""
        if ref.startswith("ref"):
            print(f"[INFO] Referral: {ref}, uid={uid}")
        user = await get_user(uid)
        if not user:
            await request_contact(chat_id)
        else:
            await show_main_menu(chat_id, first_name)
        return

    cmd_map = {
        "/catalog":  lambda: show_catalog(chat_id),
        "/order":    lambda: start_order(chat_id, uid),
        "/profile":  lambda: show_profile(chat_id, uid),
        "/support":  lambda: show_support(chat_id),
        "/referral": lambda: show_referral(chat_id, uid),
    }
    if text in cmd_map:
        await cmd_map[text]()
        return

    # Admin commands
    if text == "/set_catalog":
        await set_state(uid, {"step": "set_catalog"})
        await send_msg(chat_id, "📁 Отправьте PDF-файл каталога:")
        return

    if text.startswith("/set_item_photo"):
        parts = text.split(" ", 1)
        if len(parts) == 2:
            item_id = parts[1].strip()
            found   = False
            for cat_items in CATALOG.values():
                for it in cat_items:
                    if it["id"] == item_id:
                        found = True
                        await set_state(uid, {"step": "set_item_photo", "item_id": item_id})
                        await send_msg(chat_id,
                            f"📸 Отправьте фото для <b>{it['name']}</b> (ID: {item_id}):")
                        break
                if found:
                    break
            if not found:
                ids = []
                for cname, citems in CATALOG.items():
                    ids.append(f"<b>{CAT_LABELS.get(cname, cname)}:</b>")
                    for it in citems:
                        ids.append(f"  <code>{it['id']}</code> — {it['name']}")
                await send_msg(chat_id, "❌ ID не найден. Доступные ID:\n\n" + "\n".join(ids))
        else:
            await send_msg(chat_id,
                "Используйте: <code>/set_item_photo t1</code>\nГде t1 — ID позиции из каталога.")
        return

    if text.startswith("/set_photo_"):
        cat = text.replace("/set_photo_", "").strip()
        if cat in ("tents", "furniture", "equipment"):
            await set_state(uid, {"step": "set_cat_photo", "category": cat})
            await send_msg(chat_id,
                f"📸 Отправьте фото для категории <b>{CAT_LABELS.get(cat, cat)}</b>.")
        else:
            await send_msg(chat_id,
                "❌ Используйте:\n/set_photo_tents\n/set_photo_furniture\n/set_photo_equipment")
        return

    if text.startswith("/notify_ready "):
        parts = text.split(" ", 2)
        if len(parts) == 3:
            try:
                target = int(parts[1])
                note   = parts[2]
                await send_msg(target,
                    f"✅ <b>Ваше оборудование готово к выдаче!</b>\n\n{note}\n\n"
                    "Пожалуйста, согласуйте время получения с менеджером.",
                    reply_markup=main_menu_kb())
                await send_msg(chat_id, f"✅ Уведомление отправлено клиенту {target}")
            except ValueError:
                await send_msg(chat_id,
                    "❌ Неверный формат. Используйте: /notify_ready <user_id> <сообщение>")
        return

    # State-based input
    state = await get_state(uid)
    step  = state.get("step", "idle")

    if step == "waiting_birthday":
        birthday = text.strip()
        if re.match(r"^\d{2}\.\d{2}$", birthday):
            user = await get_user(uid)
            if user:
                user["birthday"] = birthday
                await save_user(uid, user)
            await clear_state(uid)
            await send_msg(chat_id,
                f"🎉 <b>Регистрация завершена!</b>\n\n"
                f"🎂 Дата рождения: <b>{birthday}</b> — запомнено!\n"
                "За 7 дней до ДР вы получите промокод −10%.\n\n"
                f"🏕 <b>Привет, {first_name}!</b> Добро пожаловать в {COMPANY_NAME}!\n\n"
                "Выберите, что вас интересует:",
                reply_markup=main_menu_kb())
        else:
            await send_msg(chat_id,
                "❌ Неверный формат. Введите день и месяц через точку:\n"
                "<b>DD.MM</b> (например: <code>25.08</code>)",
                reply_markup={"inline_keyboard": [[
                    {"text": "⏭️ Пропустить", "callback_data": "skip_birthday"}
                ]]})
        return

    if step.startswith("order_") and step != "order_confirm":
        user = await get_user(uid)
        if not user:
            await request_contact(chat_id)
            return
        await order_step(chat_id, uid, text)
        return

    if step == "return_equip":
        ret = state.get("return", {})
        ret["equipment"] = text
        await set_state(uid, {"step": "return_order_id", "return": ret})
        await send_msg(chat_id,
            "📦 <b>Шаг 2/4 — Номер заявки</b>\n\n"
            "Укажите ID заявки (например: <code>RS-2605141023-AB3C</code>)\n"
            "Если не помните — отправьте <code>-</code>")
        return

    if step == "return_order_id":
        ret = state.get("return", {})
        ret["order_id"] = text if text != "-" else "не указан"
        await set_state(uid, {"step": "return_date", "return": ret})
        await send_msg(chat_id,
            "📅 <b>Шаг 3/4 — Дата и время возврата</b>\n\n"
            "Введите предполагаемую дату и время:\n<i>Пример: 20.06.2026 в 14:00</i>")
        return

    if step == "return_date":
        ret = state.get("return", {})
        ret["date"] = text
        await set_state(uid, {"step": "return_address", "return": ret})
        await send_msg(chat_id,
            "📍 <b>Шаг 4/4 — Адрес возврата</b>\n\n"
            "Откуда забрать оборудование?\n"
            "<i>Пример: ул. Мира 1, территория ТЦ Планета</i>\n"
            "(или отправьте <code>-</code> если самовывоз на наш склад)")
        return

    if step == "return_address":
        ret = state.get("return", {})
        ret["address"] = text if text != "-" else "самовывоз на склад"
        await set_state(uid, {"step": "return_confirm", "return": ret})
        summary = (
            "📦 <b>Проверьте данные возврата:</b>\n\n"
            f"📦 Оборудование: {ret.get('equipment', '—')}\n"
            f"🆔 Заявка: {ret.get('order_id', '—')}\n"
            f"📅 Дата: {ret.get('date', '—')}\n"
            f"📍 Адрес: {ret.get('address', '—')}\n\n"
            "<i>После подтверждения мы уведомим команду и свяжемся с вами.</i>"
        )
        kb = {"inline_keyboard": [
            [{"text": "✅ Подтвердить возврат", "callback_data": "confirm_return"}],
            [{"text": "✏️ Изменить", "callback_data": "return_intent"},
             {"text": "❌ Отмена",   "callback_data": "profile"}],
        ]}
        await send_msg(chat_id, summary, reply_markup=kb)
        return

    if step == "ai_chat":
        ai_reply = await call_ai_assistant(text)
        if ai_reply:
            await send_msg(chat_id, ai_reply, parse_mode="",
                           reply_markup=back_kb("main_menu", "‹ Главное меню"))
        else:
            await send_msg(chat_id, "Попробуйте переформулировать вопрос.",
                           reply_markup=back_kb("main_menu"))
        return

    if step == "set_catalog":
        await send_msg(chat_id, "📁 Пожалуйста, отправьте PDF-файл, а не текст.")
        return

    # Default: AI fallback
    user = await get_user(uid)
    if user and text:
        ai_reply = await call_ai_assistant(text)
        if ai_reply:
            await send_msg(chat_id, ai_reply, parse_mode="",
                           reply_markup=back_kb("main_menu", "‹ Главное меню"))
        else:
            await show_main_menu(chat_id, first_name)
    elif user:
        await show_main_menu(chat_id, first_name)
    else:
        await request_contact(chat_id)


# ─────────────── FastAPI ───────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # warm-up Redis connection on startup
    try:
        await get_redis().ping()
        print("[INFO] Redis connected OK")
    except Exception as e:
        print(f"[WARN] Redis ping failed: {e}")
    yield
    # cleanup on shutdown
    if _redis:
        await _redis.aclose()

app = FastAPI(
    title="Рента Сервис — Telegram Bot",
    description="Telegram bot для аренды шатров, мебели и оборудования.",
    version="2.0.0",
    lifespan=lifespan,
)

async def _set_webhook(url: str) -> dict:
    return await tg("setWebhook", url=url,
                    allowed_updates=["message", "callback_query"])

async def _set_commands() -> dict:
    return await tg("setMyCommands", commands=[
        {"command": "start",    "description": "🏠 Главное меню"},
        {"command": "catalog",  "description": "📚 Каталог оборудования"},
        {"command": "order",    "description": "📋 Подать заявку на аренду"},
        {"command": "profile",  "description": "👤 Личный кабинет"},
        {"command": "support",  "description": "📞 Связаться с нами"},
        {"command": "referral", "description": "🤝 Реферальная программа"},
    ])

@app.post("/setup")
async def setup(action: str = "setup") -> dict:
    """Регистрация webhook и команд бота."""
    webhook_url = os.environ.get("WEBHOOK_URL", "")
    if action == "status":
        token = os.environ["TELEGRAM_BOT_TOKEN"]
        async with httpx.AsyncClient(timeout=10) as c:
            info = (await c.get(
                f"https://api.telegram.org/bot{token}/getWebhookInfo")).json()
        cur = info.get("result", {}).get("url", "")
        return {"success": bool(cur), "webhook_url": cur or None}
    if action == "set_commands":
        r = await _set_commands()
        return {"success": r.get("ok", False)}
    # setup
    r = await _set_webhook(webhook_url)
    ok = r.get("ok", False)
    if ok:
        await _set_commands()
    return {"success": ok, "webhook_url": webhook_url if ok else None, "detail": r}

@app.post("/webhook")
async def webhook(request: Request) -> dict:
    """Telegram webhook — принимает все обновления."""
    update = await request.json()
    print(f"[INFO] TG update: {update.get('update_id')}")
    await handle_update(update)
    return {"ok": True}

@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
