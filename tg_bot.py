import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from telebot.handler_backends import StatesGroup, State
from telebot.storage import StateMemoryStorage
from datetime import datetime
import logging
from flask import Flask, request
import os
import sys
import pytz
import json
import time
from functools import wraps
# Налаштування логування
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Створюємо Flask додаток
app = Flask(__name__)
bot_status = {"running": False}

# Конфігурація
ukraine_tz = pytz.timezone('Europe/Kiev')
TOKEN = '7849515057:AAHEM4Q84tyPEdIJvi6jNXK3bFfU_3MS4hA'
WEBHOOK_HOST = 'https://spiner.pythonanywhere.com'
WEBHOOK_PATH = f'/webhook/{TOKEN}'
WEBHOOK_URL = f'{WEBHOOK_HOST}{WEBHOOK_PATH}'
ADMIN_IDS = [621400959, 685613482]
def is_admin(user_id):
    return (user_id) in ADMIN_IDS

# Налаштування бота
state_storage = StateMemoryStorage()
bot = telebot.TeleBot(TOKEN, state_storage=state_storage, threaded=False)
user_context={}

class UserState(StatesGroup):
    waiting_for_class_number = State()
    waiting_for_class_letter = State()
    waiting_for_complaint = State()
def create_main_menu():
    """Створює головне меню бота"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("📚 Розклад уроків на сьогодні"),
        KeyboardButton('🔔 Розклад дзвінків'),
        KeyboardButton("📢 Події"),
        KeyboardButton("📝 Скарга")
    )
    return keyboard

USERS_FILE = 'users.json'

def load_users():
    """Завантаження користувачів із файлу."""
    try:
        with open(USERS_FILE, 'r') as file:
            return json.load(file)
    except FileNotFoundError:
        return {}

def save_users(users):
    """Збереження користувачів у файл."""
    with open(USERS_FILE, 'w') as file:
        json.dump(users, file, ensure_ascii=False, indent=4)

def add_user(user_id, username, first_name):
    """Додати нового користувача."""
    users = load_users()
    if str(user_id) not in users:
        users[str(user_id)] = {
            'username': username or 'None',
            'first_name': first_name or 'None'
        }
        save_users(users)

def set_admin_commands(user_id):
    if is_admin(user_id):
        admin_commands = [
            telebot.types.BotCommand('start', 'Панель адміністратора'),
            telebot.types.BotCommand('users', 'Взаємодія з користувачами'),
            telebot.types.BotCommand('edit_schedule', 'Редагування розкладу'),
            telebot.types.BotCommand('edit_events', 'Редагування подій'),
            telebot.types.BotCommand('edit_bells', 'Редагування розкладу дзвінків'),
            telebot.types.BotCommand('userlist', 'Список користувачів'),
            telebot.types.BotCommand('broadcast', 'Надсилання повідомлення усім користувачам')
        ]
        bot.set_my_commands(admin_commands, scope=telebot.types.BotCommandScopeChat(user_id))



def check_ban(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        # Пропускаємо адміністраторів
        if is_admin(message.from_user.id):
            return func(message, *args, **kwargs)

        banned_users = load_banned_users()
        user_id = str(message.from_user.id)

        if user_id in banned_users:
            bot.reply_to(
                message,
                "❌ Ви не можете використовувати функції бота, оскільки ви забанені. "
                "Зверніться до адміністратора для розблокування."
            )
            return
        return func(message, *args, **kwargs)
    return wrapper

# Декоратор для перевірки бану в callback_query
def check_ban_callback(func):
    @wraps(func)
    def wrapper(call, *args, **kwargs):
        # Пропускаємо адміністраторів
        if is_admin(call.from_user.id):
            return func(call, *args, **kwargs)

        banned_users = load_banned_users()
        user_id = str(call.from_user.id)

        if user_id in banned_users:
            bot.answer_callback_query(
                call.id,
                "❌ Ви не можете використовувати функції бота, оскільки ви забанені.",
                show_alert=True
            )
            return
        return func(call, *args, **kwargs)
    return wrapper



# Встановлення стандартного меню для звичайних користувачів
def set_default_commands(user_id):
    default_commands = [
        telebot.types.BotCommand('start', 'Розпочати')
    ]
    bot.set_my_commands(default_commands, scope=telebot.types.BotCommandScopeChat(user_id))

@bot.message_handler(commands=['start'])
def start(message):
    """Обробник команди /start."""
    add_user(message.chat.id, message.from_user.username, message.from_user.first_name)
    user_id = message.from_user.id

    # Встановлюємо меню залежно від статусу користувача
    if is_admin(user_id):
        set_admin_commands(user_id)
    else:
        set_default_commands(user_id)
    welcome_text = (
        "👋 Вітаю! Я бот-помічник школи.\n\n"
        "Я можу:\n"
        "📚 Показати розклад уроків на сьогодні\n"
        "📢 Повідомити про найближчі події\n"
        "📝 Прийняти вашу скаргу\n\n"
        "Оберіть потрібну опцію в меню нижче:"
    )
    bot.send_message(
        message.chat.id,
        welcome_text,
        reply_markup=create_main_menu()
    )









@bot.message_handler(commands=['userlist'])
def userlist(message):
    if not is_admin(message.chat.id):
        bot.reply_to(message, "❌ У вас немає прав доступу до цієї команди.")
        return

    users = load_users()
    total_users = len(users)

    if not users:
        bot.send_message(message.chat.id, "Поки що немає зареєстрованих користувачів.")
        return

    # Розбиваємо список на частини по 50 користувачів
    user_chunks = [list(users.items())[i:i+50] for i in range(0, total_users, 50)]

    for chunk in user_chunks:
        user_list = f"📋 Список користувачів:\n\n"
        for user_id, info in chunk:
            user_list += f"🔹 ID: {user_id}\n"
            user_list += f"   Ім'я: {info.get('first_name', 'None')}\n"
            user_list += f"   Username: @{info.get('username', 'None')}\n\n"

        # Додаємо загальну кількість користувачів лише до останньої частини
        if chunk == user_chunks[-1]:
            user_list += f"Загальна кількість користувачів: {total_users}"

        bot.send_message(message.chat.id, user_list)
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime, time, timedelta
import pytz
import json

# Load schedule from JSON file
def load_bells():
    with open('bells.json', 'r', encoding='utf-8') as file:
        schedule_data = json.load(file)
        # Convert string time to time objects
        for shift in schedule_data:
            for lesson in schedule_data[shift]:
                start_h, start_m = map(int, schedule_data[shift][lesson]["start"].split(":"))
                end_h, end_m = map(int, schedule_data[shift][lesson]["end"].split(":"))
                schedule_data[shift][lesson]["start"] = time(start_h, start_m)
                schedule_data[shift][lesson]["end"] = time(end_h, end_m)
        return schedule_data

# Initialize schedule
BELLS= load_bells()
TIMEZONE = pytz.timezone('Europe/Kiev')

# Rest of your existing functions remain the same, just remove the SCHEDULE dictionary
# Previous functions: get_current_status, calculate_day_progress, generate_progress_bar,
# get_schedule_message, get_shift_keyboard, get_update_keyboard remain unchanged



def get_current_status(shift):
    """Отримання поточного статусу уроків"""
    shift_str = str(shift)
    current_time = datetime.now(TIMEZONE)
    bells = BELLS[shift_str]

    # Перевірка чи зараз урок
    for lesson_num, times in bells.items():
        lesson_start = TIMEZONE.localize(
            datetime.combine(current_time.date(), times["start"])
        )
        lesson_end = TIMEZONE.localize(
            datetime.combine(current_time.date(), times["end"])
        )

        if lesson_start <= current_time <= lesson_end:
            minutes_left = int((lesson_end - current_time).total_seconds() / 60)
            progress = ((current_time - lesson_start).total_seconds() /
                       (lesson_end - lesson_start).total_seconds() * 100)
            return {
                "status": "lesson",
                "lesson": int(lesson_num),
                "minutes_left": minutes_left,
                "progress": progress
            }

    # Перевірка перерви
    for lesson_num in range(1, len(bells)):
        lesson_str = str(lesson_num)
        next_lesson = str(lesson_num + 1)

        if lesson_str in bells and next_lesson in bells:
            current_lesson_end = TIMEZONE.localize(
                datetime.combine(current_time.date(), bells[lesson_str]["end"])
            )
            next_lesson_start = TIMEZONE.localize(
                datetime.combine(current_time.date(), bells[next_lesson]["start"])
            )

            if current_lesson_end <= current_time <= next_lesson_start:
                minutes_to_next = int((next_lesson_start - current_time).total_seconds() / 60)
                return {
                    "status": "break",
                    "next_lesson": int(next_lesson),
                    "minutes_to_next": minutes_to_next
                }

    return {"status": "no_lessons"}

def calculate_day_progress(shift):
    """Розрахунок прогресу навчального дня"""
    shift_str = str(shift)
    current_time = datetime.now(TIMEZONE)
    bells = BELLS[shift_str]

    first_lesson = "1"
    last_lesson = str(len(bells))

    day_start = TIMEZONE.localize(
        datetime.combine(current_time.date(), bells[first_lesson]["start"])
    )
    day_end = TIMEZONE.localize(
        datetime.combine(current_time.date(), bells[last_lesson]["end"])
    )

    if current_time < day_start:
        return 0
    elif current_time > day_end:
        return 100

    total_day = (day_end - day_start).total_seconds()
    elapsed = (current_time - day_start).total_seconds()
    return (elapsed / total_day) * 100

def generate_progress_bar(progress, length=20):
    """Створення прогрес-бару"""
    filled = int(length * progress / 100)
    return f"[{'■' * filled}{'□' * (length-filled)}] {progress:.1f}%"

def get_schedule_message(shift):
    """Формування повідомлення з розкладом"""
    # Конвертуємо shift в str для роботи з JSON
    shift_str = str(shift)

    current_status = get_current_status(shift)
    day_progress = calculate_day_progress(shift)

    message = f"🔔 Розклад дзвінків ({shift} зміна)\n\n"

    for lesson_num, times in BELLS[shift_str].items():
        start = times["start"].strftime("%H:%M")
        end = times["end"].strftime("%H:%M")

        if current_status["status"] == "lesson" and current_status["lesson"] == int(lesson_num):
            message += f"📚 {lesson_num} урок: {start}-{end} (Зараз)\n"
        elif current_status["status"] == "break" and current_status["next_lesson"] == int(lesson_num):
            message += f"⏳ {lesson_num} урок: {start}-{end} (Наступний)\n"
        else:
            message += f"   {lesson_num} урок: {start}-{end}\n"

    message += f"\n📊 Прогрес навчального дня:\n"
    message += generate_progress_bar(day_progress)

    if current_status["status"] == "lesson":
        message += f"\n\n⏱ До кінця уроку: {current_status['minutes_left']} хв"
        message += f"\n📈 Прогрес уроку:\n"
        message += generate_progress_bar(current_status['progress'])
    elif current_status["status"] == "break":
        message += f"\n\n🕒 До наступного уроку: {current_status['minutes_to_next']} хв"
    else:
        message += "\n\n✨ Зараз уроки не проводяться"

    return message
def get_shift_keyboard():
    """Створення клавіатури вибору зміни"""
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("1️⃣ Перша зміна", callback_data="shift_1"),
        InlineKeyboardButton("2️⃣ Друга зміна", callback_data="shift_2")
    )
    return keyboard

def get_update_keyboard():
    """Створення клавіатури з кнопкою оновлення"""
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("🔄 Оновити", callback_data="refresh")
    )
    return keyboard



@bot.message_handler(func=lambda message: message.text == '🔔 Розклад дзвінків')
@check_ban
def bells_command(message):
    bot.send_message(message.chat.id,
                    "Обери зміну:",
                    reply_markup=get_shift_keyboard())


@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    try:
        if call.data.startswith("page_"):
            # Обробка переключення сторінок
            page = int(call.data.split("_")[1])
            keyboard = get_users_keyboard(page)
            bot.edit_message_reply_markup(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=keyboard
            )

        elif call.data.startswith("user_"):
            # Обробка вибору користувача
            user_id = call.data.split("_")[1]  # Тепер user_id - це строка
            users = load_users()
            if user_id in users:
                user = users[user_id]
                bot.answer_callback_query(call.id)
                # Видаляємо клавіатуру з користувачами
                bot.edit_message_text(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    text=f"Введіть повідомлення для користувача {user['first_name']} (@{user['username']}):"
                )
                # Зберігаємо ID користувача для відправки повідомлення
                bot.register_next_step_handler(call.message, send_message_to_user, user_id)

        elif call.data == "ignore":
            # Ігноруємо натискання на поточну сторінку
            bot.answer_callback_query(call.id)
            if call.data.startswith('class_'):
                process_class_number(call)
            elif call.data.startswith('letter_'):
                show_schedule(call)
            elif call.data.startswith('send_message_to_'):
                user_id = int(call.data.split("_")[-1])
                user_data = load_users().get(str(user_id))

                if user_data:
                    # Зберігаємо ID користувача в контексті
                    user_context[call.from_user.id] = {'selected_user_id': user_id}

                    # Оновлюємо повідомлення
                    bot.edit_message_text(
                        f"Введіть повідомлення для користувача {user_data['first_name']}:",
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id
                    )

                    # Реєструємо наступний крок
                    bot.register_next_step_handler(call.message, send_message_to_user)
                else:
                    bot.answer_callback_query(call.id, "Користувача не знайдено")

        elif call.data.startswith('page_'):
            page = int(call.data.split("_")[1])
            bot.edit_message_text(
                "Оберіть користувача для відправки повідомлення:",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=create_user_list_markup(page)
            )
        elif call.data.startswith('start_dialog_'):
            admin_id = call.from_user.id
            user_id = int(call.data.split('_')[2])
            str_user_id = str(user_id)

            # Перевіряємо чи користувач вже не в діалозі
            if str_user_id in active_dialogs:
                bot.answer_callback_query(call.id, "Цей користувач вже в діалозі з іншим адміністратором!")
                return

            # Логування початку діалогу
            log_message = (
                f"💬 Початок діалогу з користувачем\n"
                f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
                f"Користувач ID: {user_id}"
            )

            # Надсилання логу іншим адмінам
            for admin_id_log in ADMIN_IDS:
                try:
                    if str(admin_id_log) != str(call.from_user.id):
                        bot.send_message(admin_id_log, log_message)
                except Exception as e:
                    logger.error(f"Не вдалося відправити лог адміну {admin_id_log}: {e}")

            # Починаємо діалог
            active_dialogs[str_user_id] = admin_id
            if str_user_id in pending_requests:
                del pending_requests[str_user_id]

            # Створюємо клавіатуру для завершення діалогу
            keyboard = InlineKeyboardMarkup()
            keyboard.add(InlineKeyboardButton("Завершити діалог", callback_data=f"end_dialog_{user_id}"))

            # Повідомляємо обом учасникам про початок діалогу
            bot.send_message(
                admin_id,
                f"Ви почали діалог з користувачем ID: {user_id}",
                reply_markup=keyboard
            )
            bot.send_message(
                user_id,
                "Адміністратор прийняв вашу скаргу та розпочав діалог. Можете писати ваші повідомлення.",
                reply_markup=keyboard
            )
            bot.answer_callback_query(call.id)


        # Обробка завершення діалогу
        elif call.data.startswith('end_dialog_'):
            user_id = str(int(call.data.split('_')[2]))
            admin_id = active_dialogs.get(user_id)

            if admin_id and (call.from_user.id in [admin_id, int(user_id)]):
                # Завершення діалогу
                del active_dialogs[user_id]

                # Повідомлення учасникам
                main_menu = create_main_menu()  # Переконайтесь що ця функція існує
                bot.send_message(int(user_id), "Діалог завершено", reply_markup=main_menu)
                bot.send_message(admin_id, "Діалог завершено", reply_markup=main_menu)

                # Видалення кнопки завершення діалогу
                bot.edit_message_reply_markup(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    reply_markup=None
                )

            bot.answer_callback_query(call.id)
        if call.data.startswith('bells_'):
            shift = call.data.split('_')[1]
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=f"Введіть розклад дзвінків для {shift} зміни у форматі:\n"
                "1. 8:00-8:45\n"
                "2. 8:55-9:40\n"
                "і так далі для всіх уроків"
            )
            user_context[call.from_user.id] = {'action': 'editing_bells', 'shift': shift}
            bot.register_next_step_handler(call.message, process_bells_input)
            return
        # Обробка вибору зміни та оновлення дзвінків
        if call.data.startswith("shift_"):
            shift = call.data.split("_")[1]
            message = get_schedule_message(shift)
            bot.edit_message_text(
                message,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=get_update_keyboard()
            )

        elif call.data == "refresh":
            try:
                current_text = call.message.text
                shift = "1" if "1 зміна" in current_text else "2"
                message = get_schedule_message(shift)

                # Спробуємо оновити повідомлення
                try:
                    bot.edit_message_text(
                        message,
                        call.message.chat.id,
                        call.message.message_id,
                        reply_markup=get_update_keyboard()
                    )
                except telebot.apihelper.ApiTelegramException as e:
                    if "message is not modified" in str(e):
                        # Якщо повідомлення не змінилося, просто відповідаємо на callback
                        bot.answer_callback_query(
                            call.id,
                            "Розклад актуальний ✓",
                            show_alert=False
                        )
                    else:
                        # Якщо інша помилка - пробросимо її далі
                        raise e
            except Exception as e:
                logger.error(f"Error in refresh handler: {e}")
                bot.answer_callback_query(
                    call.id,
                    "Помилка при оновленні розкладу",
                    show_alert=True
                )
        # Обробка вибору класу
        elif call.data.startswith('class_'):
            process_class_number(call)
        elif call.data.startswith('letter_'):
            show_schedule(call)
        elif call.data.startswith('edit_'):
            class_name = call.data.split('_')[1]
            user_context[call.from_user.id] = {'class': class_name}
            keyboard = InlineKeyboardMarkup(row_width=2)
            days = ["понеділок", "вівторок", "середа", "четвер", "п'ятниця"]
            buttons = [InlineKeyboardButton(text=day.capitalize(), callback_data=f'day_{day}')
                      for day in days]
            for i in range(0, len(buttons), 2):
                keyboard.add(*buttons[i:i+2])
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=f"Обраний клас: {class_name}\nОберіть день тижня для редагування:",
                reply_markup=keyboard
            )

        elif call.data.startswith('day_'):
            choose_lesson_for_edit(call)

        elif call.data == 'edit_alternative':
            start_alternative_schedule_edit(call)

        elif call.data == 'add_lesson':
            ask_new_lesson(call)

        elif call.data.startswith('delete_lesson_'):
            confirm_delete_lesson(call)

        elif call.data.startswith('confirm_delete_'):
            process_delete_lesson(call)

        elif call.data == 'cancel_delete':
            cancel_delete(call)

        elif call.data.startswith('lesson_'):
            ask_new_lesson_name(call)

        elif call.data == 'cancel_edit':
            cancel_schedule_edit(call)
        elif call.data == 'add_new_event':
            user_context[call.from_user.id] = {'action': 'adding_event'}
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="Введіть назву нової події:",
                reply_markup=None
            )
            bot.register_next_step_handler(call.message, process_new_event_name)

        elif call.data.startswith('event_'):
            event_index = int(call.data.split('_')[1])
            events = load_events()
            event = events[event_index]

            user_context[call.from_user.id] = {'event_index': event_index}

            keyboard = InlineKeyboardMarkup(row_width=1)
            keyboard.add(
                InlineKeyboardButton("✏️ Змінити назву", callback_data=f'change_name_{event_index}'),
                InlineKeyboardButton("📅 Змінити дату", callback_data=f'change_date_{event_index}'),
                InlineKeyboardButton("⏰ Змінити час", callback_data=f'change_time_{event_index}'),
                InlineKeyboardButton("🗑️ Видалити подію", callback_data=f'delete_event_{event_index}'),
                InlineKeyboardButton("↩️ Назад", callback_data='back_to_events')
            )

            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=f"Редагування події:\n\n"
                     f"Назва: {event['name']}\n"
                     f"Дата: {event['date']}\n"
                     f"Час: {event['time']}\n\n"
                     f"Оберіть дію:",
                reply_markup=keyboard
            )

        elif call.data.startswith(('change_name_', 'change_date_', 'change_time_')):
            action, event_index = call.data.split('_')[1:3]
            event_index = int(event_index)
            events = load_events()
            event = events[event_index]

            user_context[call.from_user.id].update({
                'action': f'changing_{action}',
                'event_index': event_index
            })

            prompts = {
                'name': "Введіть нову назву події:",
                'date': "Введіть нову дату події (ДД.ММ.РР або ДД.ММ.РР-ДД.ММ.РР):",
                'time': "Введіть новий час події (або '-' якщо час не вказується):"
            }

            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=prompts[action],
                reply_markup=None
            )
            bot.register_next_step_handler(call.message, process_event_change)

        elif call.data.startswith('delete_event_'):
            event_index = int(call.data.split('_')[2])
            events = load_events()
            deleted_event = events.pop(event_index)
            save_events(events)

            # Log for admins...
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="✅ Подію успішно видалено!",
                reply_markup=None
            )

        elif call.data == 'back_to_events':
            user_context.pop(call.from_user.id, None)
            events = load_events()
            keyboard = InlineKeyboardMarkup(row_width=1)

            for idx, event in enumerate(events):
                keyboard.add(InlineKeyboardButton(
                    text=f"{event['name']} ({event['date']})",
                    callback_data=f'event_{idx}'
                ))

            keyboard.add(InlineKeyboardButton("➕ Додати нову подію", callback_data='add_new_event'))
            keyboard.add(InlineKeyboardButton("❌ Скасувати", callback_data='cancel_event_edit'))

            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="Меню редагування подій:\nОберіть дію або подію для редагування:",
                reply_markup=keyboard
            )

        elif call.data == 'cancel_event_edit':
            user_context.pop(call.from_user.id, None)
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="❌ Редагування події скасовано.",
                reply_markup=None
            )
        elif call.data.startswith("page_"):
            page = int(call.data.split("_")[1])
            keyboard = get_users_keyboard(page)
            bot.edit_message_reply_markup(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                reply_markup=keyboard
            )

        elif call.data.startswith("select_user_"):
            user_id = call.data.split("_")[2]
            users = load_users()
            if user_id in users:
                user = users[user_id]
                show_user_actions(
                    call.message.chat.id,
                    call.message.message_id,
                    user_id,
                    user['username'],
                    user['first_name']
                )

        elif call.data.startswith("ban_"):
            user_id = call.data.split("_")[1]
            ban_user(call, user_id)

        elif call.data.startswith("unban_"):
            user_id = call.data.split("_")[1]
            unban_user(call, user_id)

        elif call.data.startswith("send_"):
            user_id = call.data.split("_")[1]
            start_send_message(call, user_id)

        elif call.data == "back_to_users":
            keyboard = get_users_keyboard(page=1)
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="👥 Оберіть користувача:",
                reply_markup=keyboard
            )

    except Exception as e:
        logger.error(f"Error in callback_handler: {e}")
        bot.answer_callback_query(call.id, "⚠️ Сталася помилка. Спробуйте ще раз.")

import telebot
import json


# Завантаження даних розкладу з файлу
def load_bells():
    try:
        with open("bells.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}

# Збереження змін в файл
def save_bells(bells_data):
    with open("bells.json", "w", encoding="utf-8") as f:
        json.dump(bells_data, f, indent=4, ensure_ascii=False)

# Окремий словник для контексту дзвінків
bells_context = {}

@bot.message_handler(commands=['edit_bells'])
def start_bells_edit(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "У вас немає прав для редагування розкладу дзвінків.")
        return
    try:
        keyboard = InlineKeyboardMarkup(row_width=2)
        keyboard.add(
            InlineKeyboardButton("1 зміна", callback_data='bells_1'),
            InlineKeyboardButton("2 зміна", callback_data='bells_2'),
            InlineKeyboardButton(text="❌ Скасувати", callback_data='cancel_edit')
        )
        bot.send_message(
            message.chat.id,
            "Оберіть зміну для редагування розкладу дзвінків:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції start_bells_edit: {e}")
        bot.reply_to(message, "Виникла помилка. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('bells_'))
def handle_bells_edit(call):
    try:
        shift = call.data.split('_')[1]
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"Введіть розклад дзвінків для {shift} зміни у форматі:\n"
                 "1. 8:00-8:45\n"
                 "2. 8:55-9:40\n"
                 "і так далі для всіх уроків"
        )
        user_context[call.from_user.id] = {'action': 'editing_bells', 'shift': shift}
        bot.register_next_step_handler(call.message, process_bells_input)
    except Exception as e:
        logger.error(f"Помилка у функції handle_bells_edit: {e}")
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")

def format_full_schedule(schedule):
   """Форматування повного розкладу дзвінків"""
   return "\n".join([
       f"{lesson}. {times['start']}-{times['end']}"
       for lesson, times in sorted(schedule.items(), key=lambda x: int(x[0]))
   ])

def process_bells_input(message):
   try:
       user_data = user_context.get(message.from_user.id, {})
       shift = user_data.get('shift')
       if not shift:
           bot.reply_to(message, "Помилка: зміна не вибрана. Спробуйте ще раз.")
           return

       lines = message.text.strip().split('\n')
       bells_data = {}
       for line in lines:
           if not line.strip():
               continue
           try:
               lesson, times = line.split('.', 1)
               lesson = lesson.strip()
               start_time, end_time = times.strip().split('-')
               bells_data[lesson] = {
                   "start": start_time.strip(),
                   "end": end_time.strip()
               }
           except ValueError:
               bot.reply_to(message, "Неправильний формат. Використовуйте формат:\n1. 8:00-8:45")
               return

       # Load existing data
       with open('bells.json', 'r', encoding='utf-8') as file:
           all_bells_data = json.load(file)

       # Prepare log message with full schedules
       old_schedule = all_bells_data.get(shift, {})
       old_schedule_formatted = format_full_schedule(old_schedule)
       new_schedule_formatted = format_full_schedule(bells_data)

       log_message = (
           f"Зміна розкладу дзвінків\n"
           f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
           f"Зміна: {shift}\n"
           f"Старий розклад: \n{old_schedule_formatted}\n"
           f"Новий розклад:\n{new_schedule_formatted}"
       )

       # Update the specified shift
       all_bells_data[shift] = bells_data

       # Save updated data
       with open('bells.json', 'w', encoding='utf-8') as file:
           json.dump(all_bells_data, file, indent=4, ensure_ascii=False)

       # Log to other admins
       for admin_id in ADMIN_IDS:
           try:
               if str(admin_id) != str(message.from_user.id):
                   bot.send_message(admin_id, log_message)
           except Exception as e:
               logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

       bot.reply_to(message, f"Розклад дзвінків для {shift} зміни успішно оновлено!")

   except Exception as e:
       logger.error(f"Помилка у функції process_bells_input: {e}")
       bot.reply_to(message, "Виникла помилка при збереженні розкладу. Спробуйте ще раз.")

   finally:
       if message.from_user.id in user_context:
           del user_context[message.from_user.id]



# Словник для перекладу днів тижня
days_translation = {
    "Monday": "понеділок",
    "Tuesday": "вівторок",
    "Wednesday": "середа",
    "Thursday": "четвер",
    "Friday": "п'ятниця",
    "Saturday": "субота",
    "Sunday": "неділя"
}



def load_events():
    try:
        with open('events.json', 'r', encoding='utf-8') as file:
            return json.load(file)
    except FileNotFoundError:
        return []
    except json.JSONDecodeError:
        return []

# Function to save events to JSON file
def save_events(events):
    with open('events.json', 'w', encoding='utf-8') as file:
        json.dump(events, file, ensure_ascii=False, indent=4)

SCHEDULE_FILE = 'schedule.json'
def load_schedule_from_file():
    try:
        with open('schedule.json', 'r') as file:
            schedule_data = json.load(file)
        logger.info("Розклад успішно завантажено з файлу.")
        return schedule_data
    except FileNotFoundError:
        logger.info("Файл розкладу не знайдено, створюємо новий.")
        return {}
    except Exception as e:
        logger.error(f"Помилка при завантаженні розкладу з файлу: {e}")
        return {}
schedule_data = load_schedule_from_file()
def save_schedule_to_file(schedule_data):
    try:
        with open('schedule.json', 'w') as file:
            json.dump(schedule_data, file, indent=4)
        logger.info("Розклад успішно збережено у файл.")
    except Exception as e:
        logger.error(f"Помилка при збереженні розкладу у файл: {e}")
@bot.message_handler(func=lambda message: message.text == "📚 Розклад уроків на сьогодні")
@check_ban
def ask_class_number(message):
    try:
        add_user(message.chat.id, message.from_user.username, message.from_user.first_name)
        logger.info(f"Користувач {message.from_user.id} запитав розклад")
        keyboard = InlineKeyboardMarkup(row_width=1)

        # Отримуємо унікальні номери класів
        class_numbers = set()
        for class_name in schedule_data.keys():
            # Витягуємо номер класу
            if class_name.startswith('10-') or class_name.startswith('11-'):
                number = '10' if class_name.startswith('10') else '11'
            else:
                number = class_name[:-1]
            class_numbers.add(number)

        # Сортуємо номери класів
        class_numbers = sorted(list(class_numbers), key=lambda x: int(x))

        # Створюємо кнопки по 3 в ряд
        buttons = []
        for number in class_numbers:
            buttons.append(InlineKeyboardButton(text=str(number), callback_data=f'class_{number}'))

        # Додаємо кнопки до клавіатури по 3 в ряд
        for i in range(0, len(buttons), 3):
            keyboard.add(*buttons[i:i+3])

        bot.send_message(
            message.chat.id,
            "Оберіть номер вашого класу:",
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"Помилка у функції ask_class_number: {str(e)}")  # Додаємо логування самої помилки
        bot.send_message(
            message.chat.id,
            "Виникла помилка при завантаженні списку класів. Спробуйте ще раз.",
            reply_markup=create_main_menu()
        )
@bot.callback_query_handler(func=lambda call: call.data.startswith('class_'))
def process_class_number(call):
    try:
        class_number = call.data.split('_')[1]
        keyboard = InlineKeyboardMarkup(row_width=1)

        # Отримуємо доступні літери для вибраного класу
        class_letters = sorted([
            class_name[-1]
            for class_name in schedule_data.keys()
            if class_name.startswith(str(class_number))
        ])

        # Створюємо кнопки з літерами класу
        buttons = []
        for letter in class_letters:
            buttons.append(
                InlineKeyboardButton(
                    text=f"{class_number}-{letter}",
                    callback_data=f'letter_{class_number}{letter}'
                )
            )

        # Додаємо кнопки до клавіатури по 3 в ряд
        for i in range(0, len(buttons), 3):
            keyboard.add(*buttons[i:i+3])

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Оберіть букву вашого класу:",
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"Помилка у функції process_class_number: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "Виникла помилка при виборі класу. Спробуйте ще раз.",
            reply_markup=create_main_menu()
        )

@bot.callback_query_handler(func=lambda call: call.data.startswith('letter_'))
def show_schedule(call):
    try:
        # Отримуємо повний клас (наприклад, "8А")
        full_class = call.data.replace('letter_', '')

        # Отримуємо поточний день тижня
        current_day = datetime.now(ukraine_tz).strftime('%A')
        ukr_day = days_translation.get(current_day, current_day)

        # Визначаємо, який день показувати
        current_time = datetime.now(ukraine_tz).time()
        if current_time >= datetime.strptime('16:30', '%H:%M').time():
            # Список днів тижня
            weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
            try:
                current_index = weekdays.index(current_day)
                # Якщо сьогодні п'ятниця, показуємо розклад на понеділок
                if current_index == 4:  # П'ятниця
                    next_day = 'Monday'
                else:
                    next_day = weekdays[current_index + 1]
                ukr_day = days_translation.get(next_day, next_day)
                message_prefix = f"🗓 Оскільки зараз після 16:30, показую розклад на {ukr_day}:\n\n"
            except ValueError:
                ukr_day = days_translation.get('Monday', 'Monday')
                message_prefix = "🗓 Показую розклад на понеділок:\n\n"
        elif current_day in ['Saturday', 'Sunday']:
            ukr_day = 'понеділок'
            message_prefix = "🗓 Оскільки сьогодні вихідний, показую розклад на понеділок:\n\n"
        else:
            message_prefix = f"📚 Розклад для {full_class} на {ukr_day}:\n\n"

        # Завантажуємо розклад з файлу
        schedule_data = load_schedule_from_file()

        # Отримуємо розклад для цього класу
        if full_class in schedule_data and ukr_day.lower() in {k.lower() for k in schedule_data[full_class]}:
            day_schedule = schedule_data[full_class][ukr_day.lower()]

            # Визначаємо активний розклад
            if isinstance(day_schedule, dict):
                active_type = day_schedule.get('active_schedule', 'основний')
                schedule = day_schedule[active_type]
                # Додаємо позначку про змінний розклад
                if active_type == 'альтернативний':
                    message_prefix = message_prefix.replace('\n\n', ' (змінний):\n\n')
            else:
                schedule = day_schedule

            # Формуємо повідомлення з розкладом
            message_text = message_prefix
            for i, lesson in enumerate(schedule, 1):
                message_text += f"{i}. {lesson}\n"
        else:
            message_text = f"На жаль, розклад для {full_class} на {ukr_day} не знайдено."

        # Надсилаємо розклад
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=message_text,
            reply_markup=None
        )
    except Exception as e:
        logger.error(f"Помилка у функції show_schedule: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "Виникла помилка при показі розкладу. Спробуйте ще раз.",
            reply_markup=create_main_menu()
        )
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime
import logging

# Словники для зберігання діалогів та запитів
active_dialogs = {}  # {user_id: admin_id}
pending_requests = {}  # {user_id: username}

@bot.message_handler(func=lambda message: message.text == "📝 Скарга")
def complaint(message):
    bot.send_message(
        message.chat.id,
        "Будь ласка, надішліть вашу скаргу або натисніть '❌ Відмінити'.",
        reply_markup=create_cancel_complaint_menu()
    )
    bot.register_next_step_handler(message, handle_complaint)

def handle_complaint(message):
    try:
        if not message.text:
            bot.send_message(
                message.chat.id,
                "Будь ласка, надішліть текстове повідомлення.",
                reply_markup=create_main_menu()
            )
            return

        if message.text == "❌ Відмінити":
            cancel_complaint(message)
            return

        user_id = str(message.chat.id)

        # Перевіряємо чи користувач вже не в діалозі
        if user_id in active_dialogs:
            bot.send_message(message.chat.id, "У вас вже є активний діалог з адміністратором.")
            return

        if user_id in pending_requests:
            bot.send_message(message.chat.id, "Ви вже надіслали скаргу. Очікуйте відповіді адміністратора.")
            return

        complaint_text = (
            f"📝 Нова скарга!\n\n"
            f"Від користувача: {message.from_user.first_name or 'Невідомий'} "
            f"(@{message.from_user.username or 'Без username'})\n"
            f"ID користувача: {message.from_user.id}\n"
            f"Час: {datetime.now(ukraine_tz).strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"Текст скарги:\n{message.text}"
        )

        # Створюємо інлайн клавіатуру для відповіді
        keyboard = InlineKeyboardMarkup()
        keyboard.add(InlineKeyboardButton(
            "Вступити в діалог",
            callback_data=f"start_dialog_{message.from_user.id}"
        ))

        # Зберігаємо запит користувача
        pending_requests[user_id] = message.from_user.username

        # Відправляємо скаргу всім адмінам
        success = False
        for admin_id in ADMIN_IDS:
            try:
                bot.send_message(admin_id, complaint_text, reply_markup=keyboard)
                success = True
            except Exception as e:
                logger.error(f"Не вдалося відправити скаргу адміну {admin_id}: {e}")

        if success:
            logger.info(f"Скарга успішно надіслана адмінам від користувача {message.from_user.id}")
            bot.send_message(
                message.chat.id,
                "Вашу скаргу успішно надіслано адміністраторам. Очікуйте на відповідь.",
                reply_markup=create_main_menu()
            )
        else:
            raise Exception("Не вдалося відправити скаргу жодному адміну")

    except Exception as e:
        logger.error(f"Помилка в обробці скарги: {e}")
        bot.send_message(
            message.chat.id,
            "Виникла помилка при надсиланні скарги. Будь ласка, спробуйте пізніше.",
            reply_markup=create_main_menu()
        )

@bot.callback_query_handler(func=lambda call: call.data.startswith('start_dialog_'))
def handle_start_dialog(call):
    admin_id = call.from_user.id
    user_id = int(call.data.split('_')[2])
    str_user_id = str(user_id)

    # Перевіряємо чи користувач вже не в діалозі
    if str_user_id in active_dialogs:
        bot.answer_callback_query(call.id, "Цей користувач вже в діалозі з іншим адміністратором!")
        return

    # Логування початку діалогу
    log_message = (
        f"💬 Початок діалогу з користувачем\n"
        f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
        f"Користувач ID: {user_id}"
    )

    # Надсилання логу іншим адмінам
    for admin_id_log in ADMIN_IDS:
        try:
            if str(admin_id_log) != str(call.from_user.id):
                bot.send_message(admin_id_log, log_message)
        except Exception as e:
            logger.error(f"Не вдалося відправити лог адміну {admin_id_log}: {e}")

    # Починаємо діалог
    active_dialogs[str_user_id] = admin_id
    if str_user_id in pending_requests:
        del pending_requests[str_user_id]

    # Створюємо клавіатуру для завершення діалогу
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton("Завершити діалог", callback_data=f"end_dialog_{user_id}"))

    # Повідомляємо обом учасникам про початок діалогу
    bot.send_message(
        admin_id,
        f"Ви почали діалог з користувачем ID: {user_id}",
        reply_markup=keyboard
    )
    bot.send_message(
        user_id,
        "Адміністратор прийняв вашу скаргу та розпочав діалог. Можете писати ваші повідомлення.",
        reply_markup=keyboard
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith('end_dialog_'))
def handle_end_dialog(call):
    user_id = str(int(call.data.split('_')[2]))
    admin_id = active_dialogs.get(user_id)

    if admin_id and (call.from_user.id in [admin_id, int(user_id)]):
        # Завершуємо діалог
        del active_dialogs[user_id]

        # Повідомляємо обох учасників
        bot.send_message(int(user_id), "Діалог завершено", reply_markup=create_main_menu())
        bot.send_message(admin_id, "Діалог завершено", reply_markup=create_main_menu())

    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda message:
    str(message.chat.id) in active_dialogs.keys() or
    message.chat.id in active_dialogs.values()
)
def handle_dialog_message(message):
    user_id = str(message.chat.id)

    # Визначаємо, хто відправник (адмін чи користувач)
    if user_id in active_dialogs:
        # Повідомлення від користувача - передаємо адміну
        admin_id = active_dialogs[user_id]
        forwarded_text = f"Повідомлення від користувача:\n{message.text}"
        try:
            bot.send_message(admin_id, forwarded_text)
            logger.info(f"Повідомлення переслано адміну {admin_id} від користувача {user_id}")
        except Exception as e:
            logger.error(f"Помилка при пересиланні повідомлення адміну: {e}")
    else:
        # Повідомлення від адміна - знаходимо користувача
        for user_id, admin in active_dialogs.items():
            if admin == message.chat.id:
                forwarded_text = f"Повідомлення від адміністратора:\n{message.text}"
                try:
                    bot.send_message(int(user_id), forwarded_text)
                    logger.info(f"Повідомлення переслано користувачу {user_id} від адміна {admin}")
                except Exception as e:
                    logger.error(f"Помилка при пересиланні повідомлення користувачу: {e}")
                break
def create_cancel_complaint_menu():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add(KeyboardButton("❌ Відмінити"))
    return keyboard

def cancel_complaint(message):
    # Just return the user to the main menu without sending any message to the admin
    bot.send_message(message.chat.id, "Скаргу скасовано. Ви можете надіслати нову скаргу, натиснувши '📝 Скарга'.", reply_markup=create_main_menu())
# Функція для завантаження подій з файлу
def load_events():
    try:
        with open('events.json', 'r', encoding='utf-8') as file:
            return json.load(file)  # Завантажуємо список подій
    except FileNotFoundError:
        return []  # Повертаємо порожній список, якщо файл не знайдено
    except json.JSONDecodeError:
        return []  # Повертаємо порожній список, якщо файл пошкоджено

# Функція для збереження подій у файл
def save_events(events):
    with open('events.json', 'w', encoding='utf-8') as file:
        json.dump(events, file, ensure_ascii=False, indent=4)

# Обробник для кнопки "📢 Події"
@bot.message_handler(func=lambda message: message.text == "📢 Події")
@check_ban
def show_events(message):
    try:
        events = load_events()  # Завантажуємо події з файлу
        if not events:  # Якщо список порожній
            bot.send_message(
                message.chat.id,
                "На даний момент немає запланованих подій.",
                reply_markup=create_main_menu()
            )
            return

        events_text = "📅 Найближчі події:\n\n"
        for event in events:  # Ітеруємося по списку подій
            event_name = event['name']
            event_date = event['date']
            event_time = event['time']
            if event_time == '-':
                events_text += f"• {event_name}: {event_date}\n"
            else:
                events_text += f"• {event_name}: {event_date} о {event_time}\n"

        bot.send_message(message.chat.id, events_text, reply_markup=create_main_menu())
    except Exception as e:
        logger.error(f"Помилка при показі подій: {e}")
        bot.send_message(
            message.chat.id,
            "Виникла помилка при завантаженні подій. Спробуйте ще раз."
        )




# Додаткові обробники для редагування та видалення подій будуть подібні до попередніх функцій
@bot.message_handler(commands=['edit_schedule'])
def start_schedule_edit(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "У вас немає прав для редагування розкладу.")
        return
    try:
        keyboard = InlineKeyboardMarkup(row_width=3)
        classes = list(schedule_data.keys())
        buttons = [InlineKeyboardButton(text=class_name, callback_data=f'edit_{class_name}')
                  for class_name in classes]
        for i in range(0, len(buttons), 3):
            keyboard.add(*buttons[i:i+3])
        bot.send_message(
            message.chat.id,
            "Оберіть клас для редагування розкладу:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції start_schedule_edit: {e}")
        bot.reply_to(message, "Виникла помилка при завантаженні списку класів. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('edit_'))
def choose_day_for_edit(call):
    try:
        class_name = call.data.split('_')[1]
        user_context[call.from_user.id] = {'class': class_name}
        keyboard = InlineKeyboardMarkup(row_width=2)
        days = ["понеділок", "вівторок", "середа", "четвер", "п'ятниця"]
        buttons = [InlineKeyboardButton(text=day.capitalize(), callback_data=f'day_{day}')
                  for day in days]
        for i in range(0, len(buttons), 2):
            keyboard.add(*buttons[i:i+2])
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"Обраний клас: {class_name}\nОберіть день тижня для редагування:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції choose_day_for_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при виборі дня. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('day_'))
def choose_lesson_for_edit(call):
    try:
        day = call.data.split('_')[1]
        user_data = user_context.get(call.from_user.id, {})
        class_name = user_data.get('class')

        if not class_name or class_name not in schedule_data:
            raise ValueError("Клас не знайдено")

        user_context[call.from_user.id]['day'] = day

        # Перевіряємо наявність розкладу для вказаного дня
        if day not in schedule_data[class_name]:
            schedule_data[class_name][day] = {
                'основний': [],
                'альтернативний': [],
                'active_schedule': 'основний'
            }

        current_day_schedule = schedule_data[class_name][day]

        # Визначаємо, чи має день альтернативний розклад
        has_alternative = (
            isinstance(current_day_schedule, dict) and
            'альтернативний' in current_day_schedule and
            'основний' in current_day_schedule
        )

        # Якщо розклад у старому форматі (список), не показуємо кнопку перемикання
        if isinstance(current_day_schedule, list):
            current_schedule = current_day_schedule
            schedule_type = 'основний'
        else:
            schedule_type = current_day_schedule.get('active_schedule', 'основний')
            current_schedule = current_day_schedule[schedule_type]

        keyboard = InlineKeyboardMarkup(row_width=1)

        # Додаємо кнопку перемикання розкладу тільки якщо є альтернативний розклад
        if has_alternative:
            switch_text = "🔄 Перемкнути на змінний розклад" if schedule_type == 'основний' else "🔄 Перемкнути на звичайний розклад"
            keyboard.row(InlineKeyboardButton(text=switch_text, callback_data='switch_schedule'))

        # Додаємо кнопку для додавання нового уроку
        keyboard.add(InlineKeyboardButton(text="➕ Додати урок", callback_data='add_lesson'))

        # Додаємо кнопки для кожного уроку
        for i, lesson in enumerate(current_schedule, 1):
            lesson_button = InlineKeyboardButton(
                text=f"{i}. {lesson}",
                callback_data=f'lesson_{i-1}'
            )
            delete_button = InlineKeyboardButton(
                text="🗑️",
                callback_data=f'delete_lesson_{i-1}'
            )
            keyboard.row(lesson_button, delete_button)

        keyboard.add(InlineKeyboardButton(text="❌ Скасувати", callback_data='cancel_edit'))

        schedule_type_text = 'змінний' if schedule_type == 'альтернативний' else 'звичайний'
        message_text = (
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Поточний розклад: {schedule_type_text}\n\n"
            "Оберіть дію:"
        )

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=message_text,
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"Помилка у функції choose_lesson_for_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при виборі уроку. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data == 'edit_alternative')
def start_alternative_schedule_edit(call):
    try:
        user_data = user_context.get(call.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        if not all([class_name, day]):
            raise ValueError("Відсутні необхідні дані")

        # Встановлюємо режим редагування альтернативного розкладу
        user_context[call.from_user.id]['editing_alternative'] = True

        # Отримуємо поточний альтернативний розклад
        current_schedule = schedule_data[class_name][day]['альтернативний']
        schedule_text = "\n".join(current_schedule) if current_schedule else "Розклад порожній"

        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(InlineKeyboardButton(text="❌ Скасувати", callback_data='cancel_edit'))

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"Поточний змінний розклад:\n\n{schedule_text}\n\nБудь ласка, відправте новий змінний розклад.\n"
                 "Кожен урок має бути на новому рядку.",
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"Помилка у функції start_alternative_schedule_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при редагуванні змінного розкладу. Спробуйте ще раз.")

@bot.message_handler(func=lambda message:
    message.from_user.id in user_context and
    user_context.get(message.from_user.id, {}).get('editing_alternative'))
def handle_alternative_schedule(message):
    try:
        user_data = user_context.get(message.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        if not all([class_name, day]):
            raise ValueError("Відсутні необхідні дані")

        # Розбиваємо повідомлення на рядки і видаляємо порожні рядки
        new_schedule = [lesson.strip() for lesson in message.text.split('\n') if lesson.strip()]

        # Оновлюємо альтернативний розклад
        schedule_data[class_name][day]['альтернативний'] = new_schedule

        # Зберігаємо зміни
        save_schedule()

        # Очищаємо стан редагування
        user_context[message.from_user.id]['editing_alternative'] = False

        bot.reply_to(
            message,
            f"Змінний розклад для {class_name} на {day} успішно оновлено!"
        )

        # Показуємо оновлений розклад
        keyboard = InlineKeyboardMarkup()
        keyboard.add(InlineKeyboardButton(
            text="Повернутися до редагування",
            callback_data=f'day_{day}'
        ))

        bot.send_message(
            message.chat.id,
            "Натисніть кнопку, щоб повернутися до редагування розкладу:",
            reply_markup=keyboard
        )

    except Exception as e:
        logger.error(f"Помилка у функції handle_alternative_schedule: {e}")
        bot.reply_to(message, "Виникла помилка при збереженні змінного розкладу. Спробуйте ще раз.")

def process_new_lesson_name(message):
    try:
        user_data = user_context.get(message.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')
        lesson_index = user_data.get('lesson_index')

        if not all([class_name, day, lesson_index is not None]):
            raise ValueError("Не вистачає даних для зміни розкладу")

        # Зберігаємо старий урок для логу
        old_lesson = schedule_data[class_name][day][lesson_index]

        # Змінюємо урок в розкладі
        schedule_data[class_name][day][lesson_index] = message.text

        # Зберігаємо зміни у файл
        save_schedule_to_file(schedule_data)

        # Логуємо зміну для всіх адмінів
        log_message = (
            f"🔄 Зміна в розкладі!\n"
            f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Урок #{lesson_index + 1}\n"
            f"Стара назва: {old_lesson}\n"
            f"Нова назва: {message.text}"
        )

        for admin_id in ADMIN_IDS:
            try:
                if str(admin_id) != str(message.from_user.id):
                    bot.send_message(admin_id, log_message)
            except Exception as e:
                logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.reply_to(
            message,
            f"✅ Розклад успішно оновлено!\n\n"
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Урок #{lesson_index + 1}: {message.text}"
        )

        # Очищаємо контекст користувача
        user_context.pop(message.from_user.id, None)

    except Exception as e:
        logger.error(f"Помилка у функції process_new_lesson_name: {e}")
        bot.reply_to(message, "Виникла помилка при зміні уроку. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data == 'add_lesson')
def ask_new_lesson(call):
    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Введіть назву нового уроку:",
            reply_markup=None
        )
        bot.register_next_step_handler(call.message, process_add_lesson)
    except Exception as e:
        logger.error(f"Помилка у функції ask_new_lesson: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")

def process_add_lesson(message):
    try:
        user_data = user_context.get(message.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        if not all([class_name, day]):
            raise ValueError("Не вистачає даних для додавання уроку")

          # Додаємо новий урок
        schedule_data[class_name][day].append(message.text)

        # Зберігаємо зміни у файл
        save_schedule_to_file(schedule_data)

        # Логуємо зміну для всіх адмінів
        log_message = (
            f"➕ Додано новий урок!\n"
            f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Новий урок: {message.text}"
        )

        for admin_id in ADMIN_IDS:
            try:
                if str(admin_id) != str(message.from_user.id):
                    bot.send_message(admin_id, log_message)
            except Exception as e:
                logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.reply_to(
            message,
            f"✅ Урок успішно додано!\n\n"
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Новий урок: {message.text}"
        )

        user_context.pop(message.from_user.id, None)

    except Exception as e:
        logger.error(f"Помилка у функції process_add_lesson: {e}")
        bot.reply_to(message, "Виникла помилка при додаванні уроку. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('delete_lesson_'))
def confirm_delete_lesson(call):
    try:
        lesson_index = int(call.data.replace('delete_lesson_', ''))
        user_data = user_context.get(call.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        if not all([class_name, day]):
            raise ValueError("Не вистачає даних для видалення уроку")

        lesson_name = schedule_data[class_name][day][lesson_index]
        user_context[call.from_user.id]['lesson_index'] = lesson_index

        keyboard = InlineKeyboardMarkup(row_width=2)
        keyboard.add(
            InlineKeyboardButton("✅ Так", callback_data=f'confirm_delete_{lesson_index}'),
            InlineKeyboardButton("❌ Ні", callback_data='cancel_delete')
        )

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"Ви впевнені, що хочете видалити урок?\n\n"
                 f"Клас: {class_name}\n"
                 f"День: {day}\n"
                 f"Урок: {lesson_name}",
            reply_markup=keyboard
        )
    except Exception as e:
        print(logger.error(f"Помилка у функції confirm_delete_lesson: {e}"))
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при видаленні уроку. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('confirm_delete_'))
def process_delete_lesson(call):
    try:
        lesson_index = int(call.data.split('_')[2])
        user_data = user_context.get(call.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        if not all([class_name, day]):
            raise ValueError("Не вистачає даних для видалення уроку")

         # Зберігаємо назву уроку перед видаленням
        deleted_lesson = schedule_data[class_name][day][lesson_index]

        # Видаляємо урок
        schedule_data[class_name][day].pop(lesson_index)

        # Зберігаємо зміни у файл
        save_schedule_to_file(schedule_data)

        # Логуємо видалення для всіх адмінів
        log_message = (
            f"🗑️ Видалено урок!\n"
            f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
            f"Клас: {class_name}\n"
            f"День: {day}\n"
            f"Видалений урок: {deleted_lesson}"
        )

        for admin_id in ADMIN_IDS:
            try:
                if str(admin_id) != str(call.from_user.id):
                    bot.send_message(admin_id, log_message)
            except Exception as e:
                logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"✅ Урок успішно видалено!\n\n"
                 f"Клас: {class_name}\n"
                 f"День: {day}\n"
                 f"Видалений урок: {deleted_lesson}",
            reply_markup=None
        )

        user_context.pop(call.from_user.id, None)

    except Exception as e:
        logger.error(f"Помилка у функції process_delete_lesson: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при видаленні уроку. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data == 'cancel_delete')
def cancel_delete(call):
    try:
        user_data = user_context.get(call.from_user.id, {})
        class_name = user_data.get('class')
        day = user_data.get('day')

        # Повертаємось до списку уроків
        choose_lesson_for_edit(call)
    except Exception as e:
        logger.error(f"Помилка у функції cancel_delete: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при скасуванні видалення. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('lesson_'))
def ask_new_lesson_name(call):
    try:
        lesson_index = int(call.data.split('_')[1])
        user_data = user_context.get(call.from_user.id, {})
        user_data['lesson_index'] = lesson_index

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Введіть нову назву уроку:",
            reply_markup=None
        )

        bot.register_next_step_handler(call.message, process_new_lesson_name)
    except Exception as e:
        logger.error(f"Помилка у функції ask_new_lesson_name: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")


@bot.callback_query_handler(func=lambda call: call.data == 'cancel_edit')
def cancel_schedule_edit(call):
    try:
        # Очищаємо контекст користувача
        user_context.pop(call.from_user.id, None)

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="❌ Редагування розкладу скасовано.",
            reply_markup=None
        )
    except Exception as e:
        logger.error(f"Помилка у функції cancel_schedule_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при скасуванні. Спробуйте ще раз.")



@bot.message_handler(commands=['edit_events'])
def start_events_edit(message):
    if not is_admin(message.from_user.id):  # Перевірка прав тільки тут
        bot.reply_to(message, "У вас немає прав для редагування подій.")
        return

    try:
        events = load_events()
        keyboard = InlineKeyboardMarkup(row_width=1)

        # Add button for new event
        keyboard.add(InlineKeyboardButton("➕ Додати нову подію", callback_data='add_new_event'))

        # Add buttons for existing events
        for idx, event in enumerate(events):
            keyboard.add(InlineKeyboardButton(
                text=f"{event['name']} ({event['date']})",
                callback_data=f'event_{idx}'
            ))

        keyboard.add(InlineKeyboardButton("❌ Скасувати", callback_data='cancel_event_edit'))

        bot.send_message(
            message.chat.id,
            "Меню редагування подій:\nОберіть дію або подію для редагування:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції start_events_edit: {e}")
        bot.reply_to(message, "Виникла помилка при завантаженні подій. Спробуйте ще раз.")



@bot.callback_query_handler(func=lambda call: call.data == 'add_new_event')
def add_new_event(call):
    try:
        user_context[call.from_user.id] = {'action': 'adding_event'}
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Введіть назву нової події:",
            reply_markup=None
        )
        bot.register_next_step_handler(call.message, process_new_event_name)
    except Exception as e:
        logger.error(f"Помилка у функції add_new_event: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")

def process_new_event_name(message):
    try:
        user_context[message.from_user.id]['event_name'] = message.text
        bot.reply_to(
            message,
            "Введіть дату події у форматі ДД.ММ.РР або ДД.ММ.РР-ДД.ММ.РР:"
        )
        bot.register_next_step_handler(message, process_new_event_date)
    except Exception as e:
        logger.error(f"Помилка у функції process_new_event_name: {e}")
        bot.reply_to(message, "Виникла помилка. Спробуйте ще раз.")

def process_new_event_date(message):
    try:
        user_context[message.from_user.id]['event_date'] = message.text
        bot.reply_to(
            message,
            "Введіть час події (або '-' якщо час не вказується):"
        )
        bot.register_next_step_handler(message, process_new_event_time)
    except Exception as e:
        logger.error(f"Помилка у функції process_new_event_date: {e}")
        bot.reply_to(message, "Виникла помилка. Спробуйте ще раз.")

def process_new_event_time(message):
    try:
        user_data = user_context[message.from_user.id]
        events = load_events()

        new_event = {
            'name': user_data['event_name'],
            'date': user_data['event_date'],
            'time': message.text
        }

        events.append(new_event)
        save_events(events)

        # Log for admins
        log_message = (
            f"➕ Додано нову подію!\n"
            f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
            f"Назва: {new_event['name']}\n"
            f"Дата: {new_event['date']}\n"
            f"Час: {new_event['time']}"
        )

        for admin_id in ADMIN_IDS:
            if str(admin_id) != str(message.from_user.id):
                try:
                    bot.send_message(admin_id, log_message)
                except Exception as e:
                    logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.reply_to(
            message,
            f"✅ Подію успішно додано!\n\n"
            f"Назва: {new_event['name']}\n"
            f"Дата: {new_event['date']}\n"
            f"Час: {new_event['time']}"
        )

        user_context.pop(message.from_user.id, None)

    except Exception as e:
        logger.error(f"Помилка у функції process_new_event_time: {e}")
        bot.reply_to(message, "Виникла помилка при збереженні події. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data.startswith('event_'))
def edit_event_menu(call):
    try:
        event_index = int(call.data.split('_')[1])  # тут був індекс події
        events = load_events()
        event = events[event_index]

        user_context[call.from_user.id] = {'event_index': event_index}

        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            InlineKeyboardButton("✏️ Змінити назву", callback_data=f'change_name_{event_index}'),
            InlineKeyboardButton("📅 Змінити дату", callback_data=f'change_date_{event_index}'),
            InlineKeyboardButton("⏰ Змінити час", callback_data=f'change_time_{event_index}'),
            InlineKeyboardButton("🗑️ Видалити подію", callback_data=f'delete_event_{event_index}'),
            InlineKeyboardButton("↩️ Назад", callback_data='back_to_events')
        )

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"Редагування події:\n\n"
                 f"Назва: {event['name']}\n"
                 f"Дата: {event['date']}\n"
                 f"Час: {event['time']}\n\n"
                 f"Оберіть дію:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції edit_event_menu: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")


# Handlers for editing event details
@bot.callback_query_handler(func=lambda call: call.data.startswith(('change_name_', 'change_date_', 'change_time_')))
def handle_event_change(call):
    try:
        action, event_index = call.data.split('_')[1:3]
        event_index = int(event_index)
        events = load_events()
        event = events[event_index]

        user_context[call.from_user.id].update({
            'action': f'changing_{action}',
            'event_index': event_index
        })

        prompts = {
            'name': "Введіть нову назву події:",
            'date': "Введіть нову дату події (ДД.ММ.РР або ДД.ММ.РР-ДД.ММ.РР):",
            'time': "Введіть новий час події (або '-' якщо час не вказується):"
        }

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=prompts[action],
            reply_markup=None
        )
        bot.register_next_step_handler(call.message, process_event_change)

    except Exception as e:
        logger.error(f"Помилка у функції handle_event_change: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка. Спробуйте ще раз.")

def process_event_change(message):
    try:
        user_data = user_context[message.from_user.id]
        events = load_events()
        event = events[user_data['event_index']]

        # Determine what we're changing
        field = user_data['action'].split('_')[1]
        old_value = event[field]
        event[field] = message.text

        save_events(events)

        # Log for admins
        log_message = (
            f"🔄 Зміна події!\n"
            f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
            f"Подія: {event['name']}\n"
            f"Змінено {field}: {old_value} → {message.text}"
        )

        for admin_id in ADMIN_IDS:
            if str(admin_id) != str(message.from_user.id):
                try:
                    bot.send_message(admin_id, log_message)
                except Exception as e:
                    logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.reply_to(
            message,
            f"✅ Подію успішно оновлено!\n\n"
            f"Назва: {event['name']}\n"
            f"Дата: {event['date']}\n"
            f"Час: {event['time']}"
        )

        user_context.pop(message.from_user.id, None)

    except Exception as e:
        logger.error(f"Помилка у функції process_event_change: {e}")
        bot.reply_to(message, "Виникла помилка при оновленні події. Спробуйте ще раз.")
@bot.callback_query_handler(func=lambda call: call.data.startswith('delete_event_'))
def delete_event(call):
    try:
        event_index = int(call.data.split('_')[2])
        events = load_events()
        deleted_event = events.pop(event_index)  # Remove the event

        save_events(events)

        # Log for admins
        log_message = (
            f"🗑️ Видалено подію!\n"
            f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
            f"Назва: {deleted_event['name']}\n"
            f"Дата: {deleted_event['date']}\n"
            f"Час: {deleted_event['time']}"
        )

        for admin_id in ADMIN_IDS:
            if str(admin_id) != str(call.from_user.id):
                try:
                    bot.send_message(admin_id, log_message)
                except Exception as e:
                    logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

        bot.answer_callback_query(call.id)
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="✅ Подію успішно видалено!",
            reply_markup=None
        )
    except Exception as e:
        logger.error(f"Помилка у функції delete_event: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при видаленні події. Спробуйте ще раз.")

@bot.callback_query_handler(func=lambda call: call.data == 'cancel_edit_event_')
def cancel_schedule_edit(call):
    try:
        # Очищаємо контекст користувача
        user_context.pop(call.from_user.id, None)

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="❌ Редагування розкладу скасовано.",
            reply_markup=None
        )
    except Exception as e:
        logger.error(f"Помилка у функції cancel_schedule_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при скасуванні. Спробуйте ще раз.")
@bot.callback_query_handler(func=lambda call: call.data == 'back_to_events')
def back_to_events(call):
    try:
        user_context.pop(call.from_user.id, None)  # Очищаємо контекст користувача

        # Завантажуємо список подій
        events = load_events()
        keyboard = InlineKeyboardMarkup(row_width=1)

        # Додаємо кнопки для існуючих подій
        for idx, event in enumerate(events):
            keyboard.add(InlineKeyboardButton(
                text=f"{event['name']} ({event['date']})",
                callback_data=f'event_{idx}'
            ))

        # Додаємо кнопку для додавання нової події
        keyboard.add(InlineKeyboardButton("➕ Додати нову подію", callback_data='add_new_event'))

        keyboard.add(InlineKeyboardButton("❌ Скасувати", callback_data='cancel_event_edit'))

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Меню редагування подій:\nОберіть дію або подію для редагування:",
            reply_markup=keyboard
        )
    except Exception as e:
        logger.error(f"Помилка у функції back_to_events: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при поверненні до редагування подій.")
@bot.callback_query_handler(func=lambda call: call.data == 'cancel_event_edit')
def cancel_event_edit(call):
    try:
        user_context.pop(call.from_user.id, None)  # Очищаємо контекст користувача

        # Повертаємо користувача до меню редагування подій
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="❌ Редагування події скасовано.",
            reply_markup=None
        )
    except Exception as e:
        logger.error(f"Помилка у функції cancel_event_edit: {e}")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Виникла помилка при скасуванні редагування події.")





users = {}
sending_state = {}
users = load_users()
def create_users_keyboard():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    for user_id, data in users.items():
        username = data.get('username', 'Без username')
        first_name = data.get('first_name', 'Без імені')
        button_text = f"@{username} - {first_name}"
        keyboard.add(KeyboardButton(button_text))
    keyboard.add(KeyboardButton("❌ Скасувати"))
    return keyboard
@bot.message_handler(commands=['send'])
def send_message_command(message):
    if message.from_user.id == 621400959:
        keyboard = create_users_keyboard()
        sending_state[message.from_user.id] = 'selecting_user'
        bot.send_message(
            message.chat.id,
            "Виберіть користувача та напишіть повідомлення:",
            reply_markup=keyboard
        )

@bot.message_handler(func=lambda message: message.from_user.id in sending_state)
def handle_send_process(message):
    if message.from_user.id != 621400959:
        return

    if message.text == "❌ Скасувати":
        del sending_state[message.from_user.id]
        bot.send_message(
            message.chat.id,
            "Відправку скасовано",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    state = sending_state[message.from_user.id]

    if state == 'selecting_user':
        # Знаходимо user_id за текстом кнопки
        selected_user = None
        for user_id, data in users.items():
            button_text = f"@{data['username']} - {data['first_name']}"
            if message.text == button_text:
                selected_user = user_id
                break

        if selected_user:
            sending_state[message.from_user.id] = {
                'user_id': selected_user,
                'state': 'entering_message'
            }
            bot.send_message(
                message.chat.id,
                f"Введіть повідомлення для користувача @{users[selected_user]['username']}:",
                reply_markup=ReplyKeyboardRemove()
            )

    elif isinstance(state, dict) and state['state'] == 'entering_message':
        try:
            user_id = state['user_id']
            chat_id = users[user_id]['chat_id']

            # Відправляємо повідомлення користувачу
            bot.send_message(chat_id, message.text)

            # Підтверджуємо відправку адміністратору
            bot.send_message(
                message.chat.id,
                "✅ Повідомлення успішно відправлено!",
                reply_markup=ReplyKeyboardRemove()
            )

            # Очищаємо стан
            del sending_state[message.from_user.id]

        except Exception as e:
            bot.send_message(
                message.chat.id,
                f"❌ Помилка при відправці: {e}",
                reply_markup=ReplyKeyboardRemove()
            )
            del sending_state[message.from_user.id]

import json
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from functools import wraps

def load_users():
    """Завантаження користувачів з JSON файлу"""
    with open('users.json', 'r', encoding='utf-8') as file:
        return json.load(file)

def load_banned_users():
    """Завантаження списку забанених користувачів"""
    try:
        with open('banned_users.json', 'r', encoding='utf-8') as file:
            return json.load(file)
    except FileNotFoundError:
        return {}

def save_banned_users(banned_users):
    """Збереження списку забанених користувачів"""
    with open('banned_users.json', 'w', encoding='utf-8') as file:
        json.dump(banned_users, file, ensure_ascii=False, indent=4)

def check_ban(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        if is_admin(message.from_user.id):
            return func(message, *args, **kwargs)

        banned_users = load_banned_users()
        user_id = str(message.from_user.id)

        if user_id in banned_users:
            bot.reply_to(
                message,
                "❌ Ви не можете використовувати функції бота, оскільки ви забанені."
            )
            return
        return func(message, *args, **kwargs)
    return wrapper

def get_users_keyboard(page=1):
    """Створення клавіатури зі списком користувачів"""
    keyboard = InlineKeyboardMarkup()
    users_dict = load_users()
    banned_users = load_banned_users()

    # Конвертуємо словник в список для пагінації
    users_list = []
    for user_id, data in users_dict.items():
        users_list.append({
            "id": user_id,
            "username": data["username"],
            "first_name": data["first_name"],
            "is_banned": user_id in banned_users
        })

    # Розрахунок індексів для поточної сторінки
    items_per_page = 15
    total_pages = max((len(users_list) + items_per_page - 1) // items_per_page, 1)
    page = min(max(page, 1), total_pages)  # Обмежуємо сторінку валідними значеннями

    start_idx = (page - 1) * items_per_page
    end_idx = min(start_idx + items_per_page, len(users_list))

    # Додаємо кнопки користувачів
    current_page_users = users_list[start_idx:end_idx]
    for user in current_page_users:
        ban_status = "🚫 " if user['is_banned'] else ""
        display_text = f"{ban_status}{user['first_name']}(@{user['username']})"
        keyboard.add(InlineKeyboardButton(
            text=display_text,
            callback_data=f"select_user_{user['id']}"
        ))

    # Додаємо кнопки навігації
    navigation_buttons = []

    if total_pages > 1:
        if page > 1:
            navigation_buttons.append(
                InlineKeyboardButton("◀️", callback_data=f"page_{page-1}")
            )

        navigation_buttons.append(
            InlineKeyboardButton(f"{page}/{total_pages}", callback_data="ignore")
        )

        if page < total_pages:
            navigation_buttons.append(
                InlineKeyboardButton("▶️", callback_data=f"page_{page+1}")
            )

        keyboard.row(*navigation_buttons)

    return keyboard

@bot.message_handler(commands=['users'])
@check_ban
def send_message_command(message):
    """Команда для відправки повідомлення"""
    if is_admin(message.from_user.id):
        keyboard = get_users_keyboard(page=1)
        bot.reply_to(
            message,
            "👥 Оберіть користувача для взаємодії:",
            reply_markup=keyboard
        )
    else:
        bot.reply_to(message, "⛔️ У вас немає прав для використання цієї команди.")


def show_user_actions(chat_id, message_id, user_id, username, first_name):
    """Показ меню дій з користувачем"""
    keyboard = InlineKeyboardMarkup(row_width=2)
    banned_users = load_banned_users()
    is_banned = user_id in banned_users

    ban_button = InlineKeyboardButton(
        "🔓 Розбанити" if is_banned else "🔒 Забанити",
        callback_data=f"{'unban' if is_banned else 'ban'}_{user_id}"
    )

    message_button = InlineKeyboardButton(
        "✉️ Надіслати повідомлення",
        callback_data=f"send_{user_id}"
    )

    back_button = InlineKeyboardButton(
        "↩️ Назад",
        callback_data="back_to_users"
    )

    keyboard.add(ban_button, message_button)
    keyboard.add(back_button)

    status = "🚫 Забанений" if is_banned else "✅ Активний"
    text = (f"👤 Користувач: {first_name} (@{username})\n"
            f"📊 Статус: {status}\n\n"
            f"Оберіть дію:")

    bot.edit_message_text(
        chat_id=chat_id,
        message_id=message_id,
        text=text,
        reply_markup=keyboard
    )
def ban_user(call, user_id):
   """Функція для бану користувача"""
   banned_users = load_banned_users()
   users = load_users()
   if user_id not in users:
       bot.answer_callback_query(call.id, "⚠️ Користувача не знайдено")
       return

   banned_users[user_id] = True
   save_banned_users(banned_users)
   user = users[user_id]

   # Логування бану
   log_message = (
       f"🚫 Бан користувача\n"
       f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
       f"Заблокований користувач: {user['first_name']} (@{user['username']})\n"
       f"ID: {user_id}"
   )

   # Надсилання логу іншим адмінам
   for admin_id in ADMIN_IDS:
       try:
           if str(admin_id) != str(call.from_user.id):
               bot.send_message(admin_id, log_message)
       except Exception as e:
           logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

   show_user_actions(
       call.message.chat.id,
       call.message.message_id,
       user_id,
       user['username'],
       user['first_name']
   )

   # Повідомлення користувачу про бан
   try:
       bot.send_message(
           user_id,
           "🚫 Вас було заблоковано адміністратором. Ви не можете використовувати функції бота."
       )
   except:
       pass

   bot.answer_callback_query(call.id, "✅ Користувача успішно заблоковано")

def unban_user(call, user_id):
   """Функція для розбану користувача"""
   banned_users = load_banned_users()
   users = load_users()
   if user_id not in users:
       bot.answer_callback_query(call.id, "⚠️ Користувача не знайдено")
       return

   if user_id in banned_users:
       del banned_users[user_id]
       save_banned_users(banned_users)

   user = users[user_id]

   # Логування розбану
   log_message = (
       f"✅ Розбан користувача\n"
       f"Адмін: {call.from_user.first_name} (@{call.from_user.username})\n"
       f"Розблокований користувач: {user['first_name']} (@{user['username']})\n"
       f"ID: {user_id}"
   )

   # Надсилання логу іншим адмінам
   for admin_id in ADMIN_IDS:
       try:
           if str(admin_id) != str(call.from_user.id):
               bot.send_message(admin_id, log_message)
       except Exception as e:
           logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

   show_user_actions(
       call.message.chat.id,
       call.message.message_id,
       user_id,
       user['username'],
       user['first_name']
   )

   # Повідомлення користувачу про розбан
   try:
       bot.send_message(
           user_id,
           "✅ Вас було розблоковано адміністратором. Тепер ви можете використовувати бота."
       )
   except:
       pass

   bot.answer_callback_query(call.id, "✅ Користувача успішно розблоковано")

def start_send_message(call, user_id):
    """Початок процесу відправки повідомлення"""
    users = load_users()
    banned_users = load_banned_users()

    if user_id in users:
        user = users[user_id]
        if user_id in banned_users:
            bot.answer_callback_query(
                call.id,
                "⚠️ Цей користувач заблокований! Розблокуйте його для відправки повідомлення.",
                show_alert=True
            )
            return

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"✏️ Введіть повідомлення для користувача {user['first_name']} (@{user['username']}):"
        )
        bot.register_next_step_handler(call.message, send_message_to_user, user_id)

def send_message_to_user(message, user_id):
   """Відправка повідомлення користувачу"""
   try:
       # Отримання інформації про користувача
       user = bot.get_chat(user_id)

       banned_users = load_banned_users()
       if user_id in banned_users:
           bot.reply_to(message, "⚠️ Цей користувач заблокований! Розблокуйте його для відправки повідомлення.")
           return

       # Логування надсилання повідомлення
       log_message = (
           f"📨 Надіслано адмін-повідомлення\n"
           f"Адмін: {message.from_user.first_name} (@{message.from_user.username})\n"
           f"Отримувач: {user.first_name} (@{user.username})\n"
           f"ID отримувача: {user_id}\n"
           f"Текст повідомлення: {message.text}"
       )

       # Надсилання повідомлення
       bot.send_message(user_id, message.text)
       bot.reply_to(message, "✅ Повідомлення успішно відправлено!")

       # Логування для інших адмінів
       for admin_id in ADMIN_IDS:
           try:
               if str(admin_id) != str(message.from_user.id):
                   bot.send_message(admin_id, log_message)
           except Exception as e:
               logger.error(f"Не вдалося відправити лог адміну {admin_id}: {e}")

   except Exception as e:
       bot.reply_to(message, f"❌ Помилка при відправці повідомлення: {str(e)}")


import telebot
import json
import time
import os
import logging
from datetime import datetime

# Налаштування логування
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("bot_log.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# Шлях до файлу з користувачами
USERS_FILE = 'users.json'

# Функція для завантаження користувачів з JSON файлу
def load_users():
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, 'r', encoding='utf-8') as file:
            return json.load(file)
    return {}

# Функція для збереження користувачів у JSON файл
def save_users(users):
    with open(USERS_FILE, 'w', encoding='utf-8') as file:
        json.dump(users, file, indent=4, ensure_ascii=False)


# Обробник команди /broadcast для початку розсилки
@bot.message_handler(commands=['broadcast'])
def broadcast_command(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "У вас немає прав для використання цієї команди.")
        return

    bot.reply_to(message, "Надішліть повідомлення для розсилки. Це може бути текст, зображення або відео.\n\nДля скасування використовуйте команду /cancel")
    bot.register_next_step_handler(message, process_broadcast_content)

# Обробник контенту для розсилки
def process_broadcast_content(message):
    if message.text == '/cancel':
        bot.reply_to(message, "Розсилку скасовано.")
        return

    # Визначаємо тип контенту
    content_type = message.content_type
    broadcast_data = {
        'type': content_type,
        'text': None,
        'media_id': None,
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }

    if content_type == 'text':
        broadcast_data['text'] = message.text

    elif content_type == 'photo':
        broadcast_data['media_id'] = message.photo[-1].file_id
        broadcast_data['text'] = message.caption

    elif content_type == 'video':
        broadcast_data['media_id'] = message.video.file_id
        broadcast_data['text'] = message.caption

    else:
        bot.reply_to(message, "Непідтримуваний тип контенту. Підтримуються: текст, фото, відео.")
        bot.register_next_step_handler(message, process_broadcast_content)
        return

    # Повідомляємо про початок розсилки
    users = load_users()
    total_users = len(users)

    if total_users == 0:
        bot.reply_to(message, "Немає користувачів для розсилки.")
        return

    # Оцінка часу розсилки (приблизно)
    est_time = total_users * 0.1  # 0.1 секунди на користувача
    est_minutes = int(est_time // 60)
    est_seconds = int(est_time % 60)

    bot.reply_to(
        message,
        f"Розсилка почалася... Загальна кількість отримувачів: {total_users}\n"
        f"Приблизний час завершення: {est_minutes} хв {est_seconds} сек"
    )

    # Запускаємо розсилку у пакетному режимі
    start_broadcast(message.chat.id, broadcast_data, users)

# Функція для пакетного відправлення повідомлень
def start_broadcast(admin_chat_id, broadcast_data, users):
    total_users = len(users)
    successful = 0
    failed = 0

    # Відправляємо початкову статистику
    status_message = bot.send_message(
        admin_chat_id,
        f"Розсилка: 0/{total_users} відправлено\n"
        f"✅ Успішно: 0\n"
        f"❌ Невдало: 0"
    )

    # Зберігаємо час початку для оцінки залишкового часу
    start_time = time.time()

    # Розбиваємо користувачів на пакети для обробки
    user_ids = list(users.keys())
    batch_size = 50  # Кількість користувачів на пакет
    update_frequency = 10  # Оновлюємо статус кожні N користувачів

    # Починаємо розсилку по батчам
    for i in range(0, total_users, batch_size):
        batch = user_ids[i:i+batch_size]

        for idx, user_id in enumerate(batch):
            try:
                # Визначаємо тип повідомлення і відправляємо
                if broadcast_data['type'] == 'text':
                    bot.send_message(user_id, broadcast_data['text'])

                elif broadcast_data['type'] == 'photo':
                    bot.send_photo(
                        user_id,
                        broadcast_data['media_id'],
                        caption=broadcast_data['text']
                    )

                elif broadcast_data['type'] == 'video':
                    bot.send_video(
                        user_id,
                        broadcast_data['media_id'],
                        caption=broadcast_data['text']
                    )

                successful += 1

            except Exception as e:
                failed += 1
                error_msg = str(e)[:100]  # Обмежуємо довжину повідомлення про помилку
                logger.error(f"Помилка відправки користувачу {user_id}: {error_msg}")

            processed = successful + failed

            # Оновлюємо статус з певною частотою
            if processed % update_frequency == 0 or processed == total_users:
                # Розрахунок прогресу та залишкового часу
                progress = processed / total_users
                elapsed_time = time.time() - start_time

                # Оцінка залишкового часу (якщо оброблено більше 5% користувачів)
                remaining_str = ""
                if progress > 0.05:
                    estimated_total = elapsed_time / progress
                    remaining_time = estimated_total - elapsed_time
                    remaining_min = int(remaining_time // 60)
                    remaining_sec = int(remaining_time % 60)
                    remaining_str = f"\n⏱ Залишилось: {remaining_min} хв {remaining_sec} сек"

                try:
                    bot.edit_message_text(
                        f"Розсилка: {processed}/{total_users} відправлено ({int(progress*100)}%)\n"
                        f"✅ Успішно: {successful}\n"
                        f"❌ Невдало: {failed}"
                        f"{remaining_str}",
                        admin_chat_id,
                        status_message.message_id
                    )
                except Exception as e:
                    logger.error(f"Помилка оновлення статусу: {str(e)}")

        # Пауза між пакетами для запобігання блокування API
        if i + batch_size < total_users:
            time.sleep(1)  # Пауза 1 секунда між пакетами

    # Вимірюємо загальний час виконання
    total_time = time.time() - start_time
    minutes = int(total_time // 60)
    seconds = int(total_time % 60)

    # Відправляємо підсумковий звіт
    bot.send_message(
        admin_chat_id,
        f"📊 Розсилку завершено!\n\n"
        f"📨 Всього користувачів: {total_users}\n"
        f"✅ Успішних відправок: {successful}\n"
        f"❌ Невдалих відправок: {failed}\n"
        f"⏱ Загальний час: {minutes} хв {seconds} сек\n\n"
        f"Розсилку розпочато: {broadcast_data['timestamp']}"
    )

# Захист від помилок при розсилці
@bot.message_handler(content_types=['text', 'photo', 'video', 'document', 'audio'])
def handle_messages(message):
    # Обробка повідомлень, що не є командами
    pass

from functools import wraps
import time
import traceback
from threading import Lock

# Потокобезпечне управління статусом
status_lock = Lock()
bot_status = {"running": False}

def with_status_update(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        try:
            result = f(*args, **kwargs)
            with status_lock:
                bot_status["running"] = True
            return result
        except Exception as e:
            with status_lock:
                bot_status["running"] = False
            raise e
    return wrapper

@app.route(WEBHOOK_PATH, methods=['POST'])
@with_status_update
def webhook():
    if request.headers.get('content-type') != 'application/json':
        logger.warning(f"Невірний content-type: {request.headers.get('content-type')}")
        return 'Тип контенту не підтримується!', 400

    json_string = request.get_data().decode('utf-8')
    logger.debug(f"Отримані дані: {json_string}")
    update = telebot.types.Update.de_json(json_string)
    bot.process_new_updates([update])
    return 'OK', 200

@app.route('/health')
@with_status_update
def health_check():
    webhook_info = bot.get_webhook_info()
    if not webhook_info.url or webhook_info.last_error_message:
        reset_webhook()

    return {
        "status": "OK" if bot_status["running"] else "ПОМИЛКА",
        "webhook_url": webhook_info.url,
        "last_error": webhook_info.last_error_message,
        "pending_updates": webhook_info.pending_update_count
    }

def reset_webhook():
    bot.remove_webhook()
    time.sleep(0.1)  # Запобігання race condition
    bot.set_webhook(url=WEBHOOK_URL)
    logger.info("Вебхук успішно перевстановлено")

if __name__ == '__main__':
    logger.info("Запуск бота...")
    try:
        reset_webhook()
        application = app
    except Exception as e:
        logger.error(f"Помилка запуску: {e}")
        raise


# Для PythonAnywhere
application = app
