import asyncio
import logging
import sqlite3
from datetime import datetime
from os import getenv
from typing import Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

DB_NAME = "bot_database.db"
ADMIN_IDS = {1712422091, 751804838, 919311218, 757729579, 928096047, 838533925, 580865856, 1675853826}
#  Я, Даня, Марина, Наташа, Соня, Ева, Кирилл, Полина

class RegistrationState(StatesGroup):
    waiting_for_full_name = State()


class AdminAddItemState(StatesGroup):
    waiting_for_name = State()
    waiting_for_description = State()
    waiting_for_price = State()


class AdminEditItemState(StatesGroup):
    waiting_for_name = State()
    waiting_for_description = State()
    waiting_for_price = State()


class AdminAddTaskState(StatesGroup):
    waiting_for_title = State()
    waiting_for_description = State()
    waiting_for_contact_tag = State()


class AdminGiveCoinsState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_amount = State()


def connect_db():
    return sqlite3.connect(DB_NAME)


def init_db() -> None:
    conn = connect_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            coins INTEGER NOT NULL DEFAULT 0
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS store_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price INTEGER NOT NULL CHECK(price >= 0),
            is_active INTEGER NOT NULL DEFAULT 1
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            purchased_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (telegram_id),
            FOREIGN KEY (item_id) REFERENCES store_items (id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            contact_tag TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            responded_at TEXT NOT NULL,
            UNIQUE(user_id, task_id),
            FOREIGN KEY (user_id) REFERENCES users (telegram_id),
            FOREIGN KEY (task_id) REFERENCES tasks (id)
        )
    """)

    conn.commit()
    conn.close()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def save_user(telegram_id: int, full_name: str) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO users (telegram_id, full_name)
        VALUES (?, ?)
        ON CONFLICT(telegram_id) DO UPDATE SET
            full_name = excluded.full_name
    """, (telegram_id, full_name))
    conn.commit()
    conn.close()


def get_user(telegram_id: int) -> Optional[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT telegram_id, full_name, coins
        FROM users
        WHERE telegram_id = ?
    """, (telegram_id,))
    result = cursor.fetchone()
    conn.close()
    return result


def user_exists(telegram_id: int) -> bool:
    return get_user(telegram_id) is not None


def update_user_coins(telegram_id: int, delta: int) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE users
        SET coins = coins + ?
        WHERE telegram_id = ?
    """, (delta, telegram_id))
    conn.commit()
    conn.close()


def add_store_item(name: str, description: str, price: int) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO store_items (name, description, price)
        VALUES (?, ?, ?)
    """, (name, description, price))
    conn.commit()
    conn.close()


def get_store_items(active_only: bool = True) -> list[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    if active_only:
        cursor.execute("""
            SELECT id, name, description, price
            FROM store_items
            WHERE is_active = 1
            ORDER BY id ASC
        """)
    else:
        cursor.execute("""
            SELECT id, name, description, price, is_active
            FROM store_items
            ORDER BY id ASC
        """)
    items = cursor.fetchall()
    conn.close()
    return items


def get_store_item(item_id: int) -> Optional[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, description, price, is_active
        FROM store_items
        WHERE id = ?
    """, (item_id,))
    item = cursor.fetchone()
    conn.close()
    return item


def update_store_item_name(item_id: int, name: str) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE store_items SET name = ? WHERE id = ?", (name, item_id))
    conn.commit()
    conn.close()


def update_store_item_description(item_id: int, description: str) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE store_items SET description = ? WHERE id = ?", (description, item_id))
    conn.commit()
    conn.close()


def update_store_item_price(item_id: int, price: int) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE store_items SET price = ? WHERE id = ?", (price, item_id))
    conn.commit()
    conn.close()


def delete_store_item(item_id: int) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM store_items WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()


def purchase_item(user_id: int, item_id: int) -> tuple[bool, str]:
    conn = connect_db()
    cursor = conn.cursor()

    cursor.execute("SELECT coins FROM users WHERE telegram_id = ?", (user_id,))
    user = cursor.fetchone()
    if user is None:
        conn.close()
        return False, "Пользователь не найден."

    cursor.execute("""
        SELECT id, name, price, is_active
        FROM store_items
        WHERE id = ?
    """, (item_id,))
    item = cursor.fetchone()

    if item is None:
        conn.close()
        return False, "Товар не найден."

    _, item_name, price, is_active = item
    if is_active != 1:
        conn.close()
        return False, "Товар сейчас недоступен."

    current_coins = user[0]
    if current_coins < price:
        conn.close()
        return False, f"Недостаточно монеток для покупки товара «{item_name}»."

    cursor.execute("""
        UPDATE users
        SET coins = coins - ?
        WHERE telegram_id = ?
    """, (price, user_id))

    cursor.execute("""
        INSERT INTO purchases (user_id, item_id, purchased_at)
        VALUES (?, ?, ?)
    """, (user_id, item_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    conn.commit()
    conn.close()
    return True, f"Покупка успешно оформлена: {item_name}."


def get_user_purchases(user_id: int) -> list[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.name, s.price, p.purchased_at
        FROM purchases p
        JOIN store_items s ON s.id = p.item_id
        WHERE p.user_id = ?
        ORDER BY p.id DESC
    """, (user_id,))
    purchases = cursor.fetchall()
    conn.close()
    return purchases


def add_task(category: str, title: str, description: str, contact_tag: str) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO tasks (category, title, description, contact_tag)
        VALUES (?, ?, ?, ?)
    """, (category, title, description, contact_tag))
    conn.commit()
    conn.close()


def get_tasks_by_category(category: str) -> list[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, title, description, contact_tag
        FROM tasks
        WHERE category = ? AND is_active = 1
        ORDER BY id ASC
    """, (category,))
    tasks = cursor.fetchall()
    conn.close()
    return tasks


def get_task(task_id: int) -> Optional[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, category, title, description, contact_tag, is_active
        FROM tasks
        WHERE id = ?
    """, (task_id,))
    task = cursor.fetchone()
    conn.close()
    return task


def delete_task(task_id: int) -> None:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()


def register_task_response(user_id: int, task_id: int) -> tuple[bool, str]:
    conn = connect_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, title, contact_tag, is_active
        FROM tasks
        WHERE id = ?
    """, (task_id,))
    task = cursor.fetchone()
    if task is None:
        conn.close()
        return False, "Задание не найдено."

    _, title, contact_tag, is_active = task
    if is_active != 1:
        conn.close()
        return False, "Задание недоступно."

    try:
        cursor.execute("""
            INSERT INTO task_responses (user_id, task_id, responded_at)
            VALUES (?, ?, ?)
        """, (user_id, task_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return False, "Вы уже откликались на это задание."

    conn.close()
    return True, f"Вы откликнулись на задание «{title}».\nКонтакт: {contact_tag}"


def get_top_users(limit: int = 20) -> list[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT full_name, coins, telegram_id
        FROM users
        ORDER BY coins DESC, full_name ASC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_all_users(limit: int = 50) -> list[tuple]:
    conn = connect_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT telegram_id, full_name, coins
        FROM users
        ORDER BY telegram_id ASC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def main_menu_markup(user_id: int) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="🛒 Магазин", callback_data="menu:shop")],
        [InlineKeyboardButton(text="👤 Аккаунт", callback_data="menu:account")],
        [InlineKeyboardButton(text="📋 Задания", callback_data="menu:tasks")],
        [InlineKeyboardButton(text="🏆 Рейтинг", callback_data="menu:rating")],
    ]

    if is_admin(user_id):
        buttons.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:panel")])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def back_to_menu_markup(user_id: int) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:main")]]
    if is_admin(user_id):
        buttons.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def shop_markup(user_id: int) -> InlineKeyboardMarkup:
    items = get_store_items()
    rows = []

    for item_id, name, description, price in items:
        rows.append([
            InlineKeyboardButton(
                text=f"{name} — {price} 🪙",
                callback_data=f"shop:view:{item_id}"
            )
        ])

    if is_admin(user_id):
        rows.append([InlineKeyboardButton(text="🛠 Управление товарами", callback_data="admin:shop:list")])

    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def shop_item_markup(item_id: int, user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="💰 Купить", callback_data=f"shop:buy:{item_id}")],
        [InlineKeyboardButton(text="⬅️ Назад в магазин", callback_data="menu:shop")],
    ]

    if is_admin(user_id):
        rows.insert(1, [InlineKeyboardButton(text="🛠 Изменить товар", callback_data=f"admin:shop:editmenu:{item_id}")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_panel_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🪙 Выдать/списать монетки", callback_data="admin:coins:start")],
            [InlineKeyboardButton(text="🛒 Управление магазином", callback_data="admin:shop:list")],
            [InlineKeyboardButton(text="📋 Управление заданиями", callback_data="admin:tasks:menu")],
            [InlineKeyboardButton(text="👥 Список пользователей", callback_data="admin:users")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:main")],
        ]
    )


def admin_shop_list_markup() -> InlineKeyboardMarkup:
    items = get_store_items()
    rows = [
        [InlineKeyboardButton(text=f"#{item_id} {name}", callback_data=f"admin:shop:editmenu:{item_id}")]
        for item_id, name, description, price in items
    ]
    rows.append([InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin:shop:add")])
    rows.append([InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin:panel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_shop_item_markup(item_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить название", callback_data=f"admin:shop:editname:{item_id}")],
            [InlineKeyboardButton(text="📝 Изменить описание", callback_data=f"admin:shop:editdesc:{item_id}")],
            [InlineKeyboardButton(text="💲 Изменить цену", callback_data=f"admin:shop:editprice:{item_id}")],
            [InlineKeyboardButton(text="🗑 Удалить товар", callback_data=f"admin:shop:delete:{item_id}")],
            [InlineKeyboardButton(text="⬅️ К товарам", callback_data="admin:shop:list")],
        ]
    )


def tasks_categories_markup(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🔹 Поточки", callback_data="tasks:category:Поточки")],
        [InlineKeyboardButton(text="🔸 Проекты", callback_data="tasks:category:Проекты")],
        [InlineKeyboardButton(text="🎉 Неформалки", callback_data="tasks:category:Неформалки")],
    ]

    if is_admin(user_id):
        rows.append([InlineKeyboardButton(text="🛠 Управление заданиями", callback_data="admin:tasks:menu")])

    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def tasks_list_markup(category: str, user_id: int) -> InlineKeyboardMarkup:
    tasks = get_tasks_by_category(category)
    rows = []

    for task_id, title, description, contact_tag in tasks:
        rows.append([
            InlineKeyboardButton(text=f"#{task_id} {title}", callback_data=f"tasks:view:{task_id}")
        ])

    if is_admin(user_id):
        rows.append([InlineKeyboardButton(text="➕ Добавить задание", callback_data=f"admin:tasks:add:{category}")])

    rows.append([InlineKeyboardButton(text="⬅️ К категориям", callback_data="menu:tasks")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def task_view_markup(task_id: int, user_id: int, category: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="✅ Откликнуться", callback_data=f"tasks:respond:{task_id}")],
        [InlineKeyboardButton(text="⬅️ Назад к списку", callback_data=f"tasks:category:{category}")],
    ]

    if is_admin(user_id):
        rows.insert(1, [InlineKeyboardButton(text="🗑 Удалить задание", callback_data=f"admin:tasks:delete:{task_id}")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_tasks_menu_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить в Поточки", callback_data="admin:tasks:add:Поточки")],
            [InlineKeyboardButton(text="➕ Добавить в Проекты", callback_data="admin:tasks:add:Проекты")],
            [InlineKeyboardButton(text="➕ Добавить в Неформалки", callback_data="admin:tasks:add:Неформалки")],
            [InlineKeyboardButton(text="🗑 Удалить задание", callback_data="admin:tasks:choose_delete_category")],
            [InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin:panel")],
        ]
    )


def admin_task_delete_categories_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Поточки", callback_data="admin:tasks:deletecat:Поточки")],
            [InlineKeyboardButton(text="Проекты", callback_data="admin:tasks:deletecat:Проекты")],
            [InlineKeyboardButton(text="Неформалки", callback_data="admin:tasks:deletecat:Неформалки")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:tasks:menu")],
        ]
    )


def admin_tasks_delete_list_markup(category: str) -> InlineKeyboardMarkup:
    tasks = get_tasks_by_category(category)
    rows = [
        [InlineKeyboardButton(text=f"🗑 #{task_id} {title}", callback_data=f"admin:tasks:delete:{task_id}")]
        for task_id, title, description, contact_tag in tasks
    ]
    rows.append([InlineKeyboardButton(text="⬅️ К категориям", callback_data="admin:tasks:choose_delete_category")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


router = Router()


async def send_main_menu(message: Message, user_id: int) -> None:
    await message.answer("Главное меню:", reply_markup=main_menu_markup(user_id))


async def edit_main_menu(callback: CallbackQuery, user_id: int) -> None:
    await callback.message.edit_text("Главное меню:", reply_markup=main_menu_markup(user_id))


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    user = get_user(message.from_user.id)

    if user is None:
        await state.set_state(RegistrationState.waiting_for_full_name)
        await message.answer("Здравствуйте! Введите ваше ФИО:")
        return

    await send_main_menu(message, message.from_user.id)


@router.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    if not user_exists(message.from_user.id):
        await message.answer("Сначала зарегистрируйтесь через /start")
        return
    await send_main_menu(message, message.from_user.id)


@router.message(RegistrationState.waiting_for_full_name)
async def process_full_name(message: Message, state: FSMContext) -> None:
    full_name = (message.text or "").strip()

    if len(full_name) < 5:
        await message.answer("ФИО выглядит слишком коротким. Введите корректное ФИО.")
        return

    save_user(message.from_user.id, full_name)
    await state.clear()

    await message.answer(
        f"✅ Регистрация завершена!\n\nФИО: {full_name}\nID: {message.from_user.id}"
    )
    await send_main_menu(message, message.from_user.id)


@router.callback_query(F.data == "menu:main")
async def menu_main(callback: CallbackQuery) -> None:
    await callback.answer()
    await edit_main_menu(callback, callback.from_user.id)


@router.callback_query(F.data == "menu:shop")
async def menu_shop(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.edit_text(
        "🛒 Магазин\nВыберите товар:",
        reply_markup=shop_markup(callback.from_user.id)
    )


@router.callback_query(F.data.startswith("shop:view:"))
async def shop_view_item(callback: CallbackQuery) -> None:
    await callback.answer()
    item_id = int(callback.data.split(":")[2])
    item = get_store_item(item_id)

    if item is None:
        await callback.message.edit_text("Товар не найден.", reply_markup=shop_markup(callback.from_user.id))
        return

    _, name, description, price, is_active = item
    status = "Активен" if is_active == 1 else "Отключён"

    await callback.message.edit_text(
        f"🛒 Товар #{item_id}\n\n"
        f"Название: {name}\n"
        f"Описание: {description}\n"
        f"Цена: {price} 🪙\n"
        f"Статус: {status}",
        reply_markup=shop_item_markup(item_id, callback.from_user.id)
    )


@router.callback_query(F.data.startswith("shop:buy:"))
async def shop_buy_item(callback: CallbackQuery) -> None:
    await callback.answer()
    if not user_exists(callback.from_user.id):
        await callback.message.answer("Сначала зарегистрируйтесь через /start")
        return

    item_id = int(callback.data.split(":")[2])
    ok, text = purchase_item(callback.from_user.id, item_id)

    await callback.message.edit_text(
        text,
        reply_markup=shop_markup(callback.from_user.id)
    )


@router.callback_query(F.data == "menu:account")
async def menu_account(callback: CallbackQuery) -> None:
    await callback.answer()
    user = get_user(callback.from_user.id)

    if user is None:
        await callback.message.edit_text("Сначала зарегистрируйтесь через /start")
        return

    telegram_id, full_name, coins = user
    purchases = get_user_purchases(callback.from_user.id)

    if purchases:
        purchases_text = "\n".join(
            f"{idx + 1}. {name} — {price} 🪙 ({purchased_at})"
            for idx, (name, price, purchased_at) in enumerate(purchases[:20])
        )
    else:
        purchases_text = "Покупок пока нет."

    await callback.message.edit_text(
        f"👤 Аккаунт\n\n"
        f"ФИО: {full_name}\n"
        f"Telegram ID: {telegram_id}\n"
        f"Монетки: {coins} 🪙\n\n"
        f"Покупки:\n{purchases_text}",
        reply_markup=back_to_menu_markup(callback.from_user.id)
    )


@router.callback_query(F.data == "menu:tasks")
async def menu_tasks(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.edit_text(
        "📋 Задания\nВыберите категорию:",
        reply_markup=tasks_categories_markup(callback.from_user.id)
    )


@router.callback_query(F.data.startswith("tasks:category:"))
async def tasks_by_category(callback: CallbackQuery) -> None:
    await callback.answer()
    category = callback.data.split(":", 2)[2]
    tasks = get_tasks_by_category(category)

    if tasks:
        text = f"📋 Категория: {category}\nВыберите задание:"
    else:
        text = f"📋 Категория: {category}\n\nПока заданий нет."

    await callback.message.edit_text(
        text,
        reply_markup=tasks_list_markup(category, callback.from_user.id)
    )


@router.callback_query(F.data.startswith("tasks:view:"))
async def tasks_view(callback: CallbackQuery) -> None:
    await callback.answer()
    task_id = int(callback.data.split(":")[2])
    task = get_task(task_id)

    if task is None:
        await callback.message.edit_text("Задание не найдено.", reply_markup=tasks_categories_markup(callback.from_user.id))
        return

    _, category, title, description, contact_tag, is_active = task

    await callback.message.edit_text(
        f"📌 Задание #{task_id}\n\n"
        f"Категория: {category}\n"
        f"Название: {title}\n"
        f"Описание: {description}\n\n",
        reply_markup=task_view_markup(task_id, callback.from_user.id, category)
    )


@router.callback_query(F.data.startswith("tasks:respond:"))
async def tasks_respond(callback: CallbackQuery) -> None:
    await callback.answer()
    if not user_exists(callback.from_user.id):
        await callback.message.answer("Сначала зарегистрируйтесь через /start")
        return

    task_id = int(callback.data.split(":")[2])
    task = get_task(task_id)

    if task is None:
        await callback.message.edit_text("Задание не найдено.", reply_markup=tasks_categories_markup(callback.from_user.id))
        return

    _, category, title, description, contact_tag, is_active = task
    ok, text = register_task_response(callback.from_user.id, task_id)

    await callback.message.edit_text(
        text,
        reply_markup=task_view_markup(task_id, callback.from_user.id, category)
    )


@router.callback_query(F.data == "menu:rating")
async def menu_rating(callback: CallbackQuery) -> None:
    await callback.answer()
    top = get_top_users()

    if top:
        lines = [
            f"{idx + 1}. {full_name} — {coins} 🪙"
            for idx, (full_name, coins, telegram_id) in enumerate(top)
        ]
        text = "🏆 Рейтинг по монеткам\n\n" + "\n".join(lines)
    else:
        text = "🏆 Рейтинг пока пуст."

    await callback.message.edit_text(
        text,
        reply_markup=back_to_menu_markup(callback.from_user.id)
    )


@router.callback_query(F.data == "admin:panel")
async def admin_panel(callback: CallbackQuery) -> None:
    await callback.answer()

    if not is_admin(callback.from_user.id):
        await callback.message.answer("У вас нет доступа к админ-панели.")
        return

    await callback.message.edit_text(
        "⚙️ Админ-панель\nВыберите действие:",
        reply_markup=admin_panel_markup()
    )


@router.callback_query(F.data == "admin:users")
async def admin_users(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    users = get_all_users()
    if users:
        text = "👥 Пользователи:\n\n" + "\n".join(
            f"ID: {telegram_id} | {full_name} | {coins} 🪙"
            for telegram_id, full_name, coins in users
        )
    else:
        text = "Пользователей пока нет."

    await callback.message.edit_text(
        text,
        reply_markup=admin_panel_markup()
    )


@router.callback_query(F.data == "admin:coins:start")
async def admin_give_coins_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    await state.set_state(AdminGiveCoinsState.waiting_for_user_id)
    await callback.message.answer(
        "Введите Telegram ID пользователя, которому нужно изменить баланс.\n"
        "Потом я попрошу ввести число монеток.\n"
        "Можно отрицательное число, например: -50"
    )


@router.message(AdminGiveCoinsState.waiting_for_user_id)
async def admin_give_coins_user_id(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Введите корректный Telegram ID числом.")
        return

    user_id = int(text)
    if not user_exists(user_id):
        await message.answer("Пользователь с таким ID не найден.")
        return

    await state.update_data(target_user_id=user_id)
    await state.set_state(AdminGiveCoinsState.waiting_for_amount)
    await message.answer("Теперь введите количество монеток. Можно отрицательное число.")


@router.message(AdminGiveCoinsState.waiting_for_amount)
async def admin_give_coins_amount(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    text = (message.text or "").strip()
    try:
        amount = int(text)
    except ValueError:
        await message.answer("Введите целое число, например 100 или -20.")
        return

    data = await state.get_data()
    target_user_id = data["target_user_id"]

    update_user_coins(target_user_id, amount)
    user = get_user(target_user_id)

    await state.clear()
    await message.answer(
        f"Баланс изменён.\n"
        f"Пользователь: {user[1]}\n"
        f"ID: {target_user_id}\n"
        f"Новый баланс: {user[2]} 🪙"
    )
    await message.answer("Возвращаю в админ-панель.", reply_markup=admin_panel_markup())


@router.callback_query(F.data == "admin:shop:list")
async def admin_shop_list(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    items = get_store_items()
    text = "🛒 Управление товарами\n\nВыберите товар для редактирования."
    if not items:
        text += "\n\nПока товаров нет."

    await callback.message.edit_text(
        text,
        reply_markup=admin_shop_list_markup()
    )


@router.callback_query(F.data == "admin:shop:add")
async def admin_shop_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    await state.set_state(AdminAddItemState.waiting_for_name)
    await callback.message.answer("Введите название нового товара:")


@router.message(AdminAddItemState.waiting_for_name)
async def admin_shop_add_name(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Название слишком короткое. Введите нормальное название.")
        return

    await state.update_data(name=name)
    await state.set_state(AdminAddItemState.waiting_for_description)
    await message.answer("Введите описание товара:")


@router.message(AdminAddItemState.waiting_for_description)
async def admin_shop_add_description(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    description = (message.text or "").strip()
    if len(description) < 2:
        await message.answer("Описание слишком короткое. Введите описание товара.")
        return

    await state.update_data(description=description)
    await state.set_state(AdminAddItemState.waiting_for_price)
    await message.answer("Введите цену товара в монетках:")


@router.message(AdminAddItemState.waiting_for_price)
async def admin_shop_add_price(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Цена должна быть целым положительным числом.")
        return

    price = int(text)
    data = await state.get_data()
    add_store_item(data["name"], data["description"], price)

    await state.clear()
    await message.answer("✅ Товар добавлен.")
    await message.answer(
        "Вернуться к управлению товарами:",
        reply_markup=admin_shop_list_markup()
    )


@router.callback_query(F.data.startswith("admin:shop:editmenu:"))
async def admin_shop_edit_menu(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    item_id = int(callback.data.split(":")[3])
    item = get_store_item(item_id)

    if item is None:
        await callback.message.edit_text("Товар не найден.", reply_markup=admin_shop_list_markup())
        return

    _, name, description, price, is_active = item
    await callback.message.edit_text(
        f"🛠 Товар #{item_id}\n\n"
        f"Название: {name}\n"
        f"Описание: {description}\n"
        f"Цена: {price} 🪙",
        reply_markup=admin_shop_item_markup(item_id)
    )


@router.callback_query(F.data.startswith("admin:shop:delete:"))
async def admin_shop_delete(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    item_id = int(callback.data.split(":")[3])
    delete_store_item(item_id)

    await callback.message.edit_text(
        "🗑 Товар удалён.",
        reply_markup=admin_shop_list_markup()
    )


@router.callback_query(F.data.startswith("admin:shop:editname:"))
async def admin_shop_edit_name_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    item_id = int(callback.data.split(":")[3])
    await state.update_data(edit_item_id=item_id)
    await state.set_state(AdminEditItemState.waiting_for_name)
    await callback.message.answer("Введите новое название товара:")


@router.message(AdminEditItemState.waiting_for_name)
async def admin_shop_edit_name_finish(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    item_id = data["edit_item_id"]
    name = (message.text or "").strip()

    if len(name) < 2:
        await message.answer("Название слишком короткое.")
        return

    update_store_item_name(item_id, name)
    await state.clear()
    await message.answer("Название товара обновлено.")
    await message.answer("Дальше:", reply_markup=admin_shop_list_markup())


@router.callback_query(F.data.startswith("admin:shop:editdesc:"))
async def admin_shop_edit_desc_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    item_id = int(callback.data.split(":")[3])
    await state.update_data(edit_item_id=item_id)
    await state.set_state(AdminEditItemState.waiting_for_description)
    await callback.message.answer("Введите новое описание товара:")


@router.message(AdminEditItemState.waiting_for_description)
async def admin_shop_edit_desc_finish(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    item_id = data["edit_item_id"]
    description = (message.text or "").strip()

    if len(description) < 2:
        await message.answer("Описание слишком короткое.")
        return

    update_store_item_description(item_id, description)
    await state.clear()
    await message.answer("Описание товара обновлено.")
    await message.answer("Дальше:", reply_markup=admin_shop_list_markup())


@router.callback_query(F.data.startswith("admin:shop:editprice:"))
async def admin_shop_edit_price_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    item_id = int(callback.data.split(":")[3])
    await state.update_data(edit_item_id=item_id)
    await state.set_state(AdminEditItemState.waiting_for_price)
    await callback.message.answer("Введите новую цену товара:")


@router.message(AdminEditItemState.waiting_for_price)
async def admin_shop_edit_price_finish(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Цена должна быть положительным целым числом.")
        return

    data = await state.get_data()
    item_id = data["edit_item_id"]
    update_store_item_price(item_id, int(text))

    await state.clear()
    await message.answer("Цена товара обновлена.")
    await message.answer("Дальше:", reply_markup=admin_shop_list_markup())


@router.callback_query(F.data == "admin:tasks:menu")
async def admin_tasks_menu(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    await callback.message.edit_text(
        "📋 Управление заданиями",
        reply_markup=admin_tasks_menu_markup()
    )


@router.callback_query(F.data.startswith("admin:tasks:add"))
async def admin_tasks_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    parts = callback.data.split(":", 3)

    if len(parts) == 4:
        category = parts[3]
        await state.update_data(task_category=category)
        await state.set_state(AdminAddTaskState.waiting_for_title)
        await callback.message.answer(
            f"Добавление задания в категорию: {category}\nВведите название задания:"
        )
    else:
        await callback.message.answer("Не удалось определить категорию.")


@router.message(AdminAddTaskState.waiting_for_title)
async def admin_tasks_add_title(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    title = (message.text or "").strip()
    if len(title) < 2:
        await message.answer("Название слишком короткое.")
        return

    await state.update_data(task_title=title)
    await state.set_state(AdminAddTaskState.waiting_for_description)
    await message.answer("Введите описание задания:")


@router.message(AdminAddTaskState.waiting_for_description)
async def admin_tasks_add_description(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    description = (message.text or "").strip()
    if len(description) < 2:
        await message.answer("Описание слишком короткое.")
        return

    await state.update_data(task_description=description)
    await state.set_state(AdminAddTaskState.waiting_for_contact_tag)
    await message.answer("Введите тег/контакт, который получит пользователь при отклике. Например: @username")


@router.message(AdminAddTaskState.waiting_for_contact_tag)
async def admin_tasks_add_contact(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return

    contact_tag = (message.text or "").strip()
    if len(contact_tag) < 2:
        await message.answer("Введите корректный тег или контакт.")
        return

    data = await state.get_data()
    add_task(
        category=data["task_category"],
        title=data["task_title"],
        description=data["task_description"],
        contact_tag=contact_tag,
    )

    await state.clear()
    await message.answer("✅ Задание добавлено.")
    await message.answer("Возврат к управлению заданиями:", reply_markup=admin_tasks_menu_markup())


@router.callback_query(F.data == "admin:tasks:choose_delete_category")
async def admin_tasks_choose_delete_category(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    await callback.message.edit_text(
        "Выберите категорию, из которой хотите удалить задание:",
        reply_markup=admin_task_delete_categories_markup()
    )


@router.callback_query(F.data.startswith("admin:tasks:deletecat:"))
async def admin_tasks_delete_category_list(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    category = callback.data.split(":", 3)[3]
    tasks = get_tasks_by_category(category)

    text = f"Категория: {category}\nВыберите задание для удаления."
    if not tasks:
        text += "\n\nЗдесь пока нет заданий."

    await callback.message.edit_text(
        text,
        reply_markup=admin_tasks_delete_list_markup(category)
    )


@router.callback_query(F.data.startswith("admin:tasks:delete:"))
async def admin_tasks_delete(callback: CallbackQuery) -> None:
    await callback.answer()
    if not is_admin(callback.from_user.id):
        return

    task_id = int(callback.data.split(":")[3])
    delete_task(task_id)

    await callback.message.edit_text(
        "🗑 Задание удалено.",
        reply_markup=admin_tasks_menu_markup()
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if not is_admin(message.from_user.id):
        await message.answer("У вас нет прав администратора.")
        return

    await message.answer(
        "⚙️ Админ-панель",
        reply_markup=admin_panel_markup()
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Текущее действие отменено.")
    if user_exists(message.from_user.id):
        await send_main_menu(message, message.from_user.id)


@router.message()
async def fallback_handler(message: Message) -> None:
    if not user_exists(message.from_user.id):
        await message.answer("Используйте /start для регистрации.")
        return

    await message.answer("Используйте /menu, чтобы открыть меню.")


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    init_db()

    token = getenv("BOT_TOKEN")
    if not token:
        raise ValueError("Не найден BOT_TOKEN. Добавьте токен в переменные окружения.")

    bot = Bot(token=token)
    dp = Dispatcher()
    dp.include_router(router)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
