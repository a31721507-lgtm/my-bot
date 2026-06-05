import logging
import asyncio
import re
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, ChatMemberUpdatedFilter
from aiogram.filters.chat_member_updated import MEMBER, KICKED, LEFT
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ================== CONFIG ==================
BOT_TOKEN = "8888935656:AAGgXsY2caoM52H8Imd2HibDJ8QB3hLkcvw"
DEVELOPER_ID = 7775380692
DEVELOPER_USERNAME = "mohemedHCM"
# ===========================================

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ================== DATABASE SYSTEM ==================
conn = sqlite3.connect("bot_data.db", check_same_thread=False)
cursor = conn.cursor()

# إنشاء الجداول الأساسية
cursor.execute("""
CREATE TABLE IF NOT EXISTS channels (
    channel_id INTEGER PRIMARY KEY,
    user_id INTEGER,
    expire_date TEXT,
    is_vip INTEGER
)
""")
cursor.execute("CREATE TABLE IF NOT EXISTS vip_users (user_id INTEGER PRIMARY KEY)")
cursor.execute("CREATE TABLE IF NOT EXISTS vip_codes (code TEXT PRIMARY KEY)")
cursor.execute("CREATE TABLE IF NOT EXISTS bot_users (user_id INTEGER PRIMARY KEY)")
cursor.execute("CREATE TABLE IF NOT EXISTS bot_admins (admin_id INTEGER PRIMARY KEY)")

cursor.execute("""
CREATE TABLE IF NOT EXISTS admin_settings (
    admin_id INTEGER PRIMARY KEY,
    notifications_enabled INTEGER DEFAULT 1
)
""")

# جدول جديد لتخزين التقييمات الفريدة لكل عضو
cursor.execute("""
CREATE TABLE IF NOT EXISTS bot_ratings (
    user_id INTEGER PRIMARY KEY,
    rating_value INTEGER
)
""")
conn.commit()

def db_is_admin(user_id):
    if user_id == DEVELOPER_ID: return True
    cursor.execute("SELECT admin_id FROM bot_admins WHERE admin_id = ?", (user_id,))
    return cursor.fetchone() is not None

def db_add_admin(admin_id):
    cursor.execute("INSERT OR IGNORE INTO bot_admins (admin_id) VALUES (?)", (admin_id,))
    cursor.execute("INSERT OR IGNORE INTO admin_settings (admin_id, notifications_enabled) VALUES (?, 1)", (admin_id,))
    conn.commit()

def db_del_admin(admin_id):
    cursor.execute("DELETE FROM bot_admins WHERE admin_id = ?", (admin_id,))
    cursor.execute("DELETE FROM admin_settings WHERE admin_id = ?", (admin_id,))
    conn.commit()

def db_get_all_admins():
    cursor.execute("SELECT admin_id FROM bot_admins")
    admins = [row[0] for row in cursor.fetchall()]
    if DEVELOPER_ID not in admins:
        admins.append(DEVELOPER_ID)
    return admins

def db_get_notifiable_admins():
    cursor.execute("SELECT admin_id FROM admin_settings WHERE notifications_enabled = 1")
    admins = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT notifications_enabled FROM admin_settings WHERE admin_id = ?", (DEVELOPER_ID,))
    row = cursor.fetchone()
    if row:
        if row[0] == 1 and DEVELOPER_ID not in admins:
            admins.append(DEVELOPER_ID)
    else:
        if DEVELOPER_ID not in admins:
            admins.append(DEVELOPER_ID)
    return admins

def db_toggle_notifications(admin_id):
    cursor.execute("INSERT OR IGNORE INTO admin_settings (admin_id, notifications_enabled) VALUES (?, 1)", (admin_id,))
    cursor.execute("UPDATE admin_settings SET notifications_enabled = 1 - notifications_enabled WHERE admin_id = ?", (admin_id,))
    conn.commit()
    cursor.execute("SELECT notifications_enabled FROM admin_settings WHERE admin_id = ?", (admin_id,))
    return cursor.fetchone()[0] == 1

def db_add_user_to_stats(user_id):
    cursor.execute("INSERT OR IGNORE INTO bot_users (user_id) VALUES (?)", (user_id,))
    conn.commit()

def db_get_all_users():
    cursor.execute("SELECT user_id FROM bot_users")
    return [row[0] for row in cursor.fetchall()]

def db_get_stats_counts():
    cursor.execute("SELECT COUNT(*) FROM bot_users")
    total_users = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM channels")
    total_channels = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM vip_codes")
    total_codes = cursor.fetchone()[0]
    return total_users, total_channels, total_codes

def db_get_channels_by_user(user_id):
    cursor.execute("SELECT channel_id, expire_date, is_vip FROM channels WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    return [{"channel_id": r[0], "expire_date": datetime.strptime(r[1], "%Y-%m-%d %H:%M:%S"), "is_vip": bool(r[2])} for r in rows]

def db_get_channel_by_id(channel_id):
    cursor.execute("SELECT expire_date, is_vip FROM channels WHERE channel_id = ?", (channel_id,))
    row = cursor.fetchone()
    if row:
        return {"expire_date": datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S"), "is_vip": bool(row[1])}
    return None

def db_is_user_vip(user_id):
    cursor.execute("SELECT user_id FROM vip_users WHERE user_id = ?", (user_id,))
    return cursor.fetchone() is not None

def db_promote_user_to_vip(user_id):
    cursor.execute("INSERT OR IGNORE INTO vip_users (user_id) VALUES (?)", (user_id,))
    forever_date = (datetime.now() + timedelta(days=99999)).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("UPDATE channels SET is_vip = 1, expire_date = ? WHERE user_id = ?", (forever_date, user_id))
    conn.commit()

def db_promote_channel_direct(channel_id):
    forever_date = (datetime.now() + timedelta(days=99999)).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("INSERT OR REPLACE INTO channels (channel_id, user_id, expire_date, is_vip) VALUES (?, ?, ?, 1)", 
                   (channel_id, DEVELOPER_ID, forever_date))
    conn.commit()

def db_add_channel(channel_id, user_id, expire_date, is_vip):
    date_str = expire_date.strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("INSERT OR REPLACE INTO channels (channel_id, user_id, expire_date, is_vip) VALUES (?, ?, ?, ?)", 
                   (channel_id, user_id, date_str, int(is_vip)))
    conn.commit()

def db_add_code(code):
    cursor.execute("INSERT OR IGNORE INTO vip_codes (code) VALUES (?)", (code,))
    conn.commit()

def db_check_and_use_code(code):
    cursor.execute("SELECT code FROM vip_codes WHERE code = ?", (code,))
    if cursor.fetchone():
        cursor.execute("DELETE FROM vip_codes WHERE code = ?", (code,))
        conn.commit()
        return True
    return False

# جلب تفاصيل وإحصاءات التقييم العام
def db_get_rating_stats():
    cursor.execute("SELECT COUNT(*), AVG(rating_value) FROM bot_ratings")
    row = cursor.fetchone()
    count = row[0] if row[0] else 0
    avg = round(row[1], 1) if row[1] else 0.0
    return count, avg

def db_save_user_rating(user_id, rate_value):
    cursor.execute("INSERT OR REPLACE INTO bot_ratings (user_id, rating_value) VALUES (?, ?)", (user_id, rate_value))
    conn.commit()

# ================== BAD WORDS FILTER ==================
def normalize(text):
    text = text.lower()
    return (text
            .replace("1", "ي").replace("@", "ا").replace("$", "س").replace("0", "و")
            .replace("|", "").replace("/", "").replace("ة", "ه").replace("أ", "ا")
            .replace("إ", "ا").replace("آ", "ا").replace("ى", "ي")
            .replace("ڨ", "ق").replace("گ", "ق").replace("ڥ", "ف").replace("ؤ", "و").replace("ئ", "ي")
    )

def remove_repeats(text):
    return re.sub(r"(.)\1+", r"\1", text)

def clean_symbols(text):
    return re.sub(r"[^a-zA-Z0-9\u0600-\u06FF ]", "", text)

def is_bad(text):
    text = normalize(text)
    text = remove_repeats(text)
    text = clean_symbols(text)
    patterns = [
        r".*نيك.*", r".*منيك.*", r".*تنيك.*", r".*زب.*", r".*قحب.*", r".*قحاب.*", r".*کس.*", r".*مكس.*",
        r".*حتشون.*", r".*سوة.*", r".*سوتي.*", r".*طحان.*", r".*مطحن.*", r".*عطاي.*", r".*معطي.*", r".*نقش.*",
        r".*منقش.*", r".*تيتيز.*", r".*شرموط.*", r".*شلاضم.*", r".*لوط.*", r".*ملوط.*", r".*شذوذ.*", r".*ديوث.*",
        r".*بزول.*", r".*بزازل.*", r".*مؤخر.*", r".*فخذ.*", r".*سكس.*", r".*بورنو.*", r".*مصلط.*", r".*مبوق.*",
        r".*قواد.*", r".*مقود.*", r".*جيعان.*", r".*مكشوف.*", r".*بوقل.*", r".*مسكوب.*", r".*عريان.*", r".*فاضح.*",
        r".*يمك.*", r".*امك.*", r".*اختك.*", r".*ختك.*", r".*باباك.*", r".*ربك.*", r".*دينك.*", r".*طير.*",
        r".*جداك.*", r".*حرمتك.*", r".*سلالتك.*", r".*جدك.*", r".*عايلتك.*", r".*فاميلتك.*", r".*عائلتك.*",
        r".*كلب.*", r".*كلاب.*", r".*حمار.*", r".*حمير.*", r".*خرا.*", r".*مخرا.*", r".*خري.*", r".*وسخ.*",
        r".*موسخ.*", r".*غبي.*", r".*اغبياء.*", r".*حقير.*", r".*حقر.*", r".*بغل.*", r".*بغال.*", r".*فايح.*",
        r".*رخيص.*", r".*رخيس.*", r".*رخاس.*", r".*خنزير.*", r".*حلوف.*", r".*جيفة.*", r".*خامج.*", r".*خامجة.*",
        r".*مسخ.*", r".*ممسوخ.*", r".*شحات.*", r".*طلب.*", r".*سارق.*", r".*شفار.*", r".*كذاب.*", r".*منافق.*",
        r".*شاذ.*", r".*مقمل.*", r".*ملعون.*", r".*لعن.*", r".*طز.*", r".*تفو.*", r".*بصق.*", r".*ياو.*",
        r".*نصب.*", r".*نصاب.*", r".*احتيال.*", r".*هكر.*", r".*ثغرة.*", r".*تهكير.*", r".*شحن مجاني.*",
        r".*اربح.*", r".*ربح.*", r".*فلوس مجانا.*", r".*اموال مجانية.*", r".*موقع اباحي.*", r".*روابط تعارف.*"
    ]
    return any(re.search(p, text) for p in patterns)

# ================== STATES ==================
class AdminStates(StatesGroup):
    waiting_for_code = State()
    waiting_for_broadcast = State()

class UserStates(StatesGroup):
    waiting_for_forward = State()
    waiting_for_vip_code = State()

# ================== BROADCAST SYSTEM TO ADMINS ==================
async def send_admin_notification(text: str):
    notifiable_admins = db_get_notifiable_admins()
    for admin_id in notifiable_admins:
        try:
            await bot.send_message(chat_id=admin_id, text=text, parse_mode="Markdown")
            await asyncio.sleep(0.05)
        except: pass

# ================== NEW COMMANDS MENU GENERATOR ==================
async def setup_bot_commands_menu(bot: Bot):
    user_commands = [
        types.BotCommand(command="start", description="🚀 تشغيل وإعادة تهيئة البوت")
    ]
    await bot.set_my_commands(commands=user_commands, scope=types.BotCommandScopeAllPrivateChats())
    
    admin_commands = [
        types.BotCommand(command="start", description="🚀 تشغيل وإعادة تهيئة البوت"),
        types.BotCommand(command="panel", description="👑 لوحة تحكم المشرفين والأكواد"),
        types.BotCommand(command="admins", description="👮‍♂️ عرض قائمة المشرفين الحاليين"),
        types.BotCommand(command="help_dev", description="📜 دليل الأوامر والعمليات الإدارية")
    ]
    
    all_admins = db_get_all_admins()
    for admin_id in all_admins:
        try:
            await bot.set_my_commands(commands=admin_commands, scope=types.BotCommandScopeChat(chat_id=admin_id))
        except: pass

# ================== PRIVATE CHAT FUNCTION ==================
def get_main_menu_keyboard(user_id: int):
    kb_buttons = [
        [
            types.InlineKeyboardButton(text="⚙️ إدَارَة القَنَوَات ⚙️", callback_data="manage_menu"),
            types.InlineKeyboardButton(text="👑 تَرْقِيَة VIP 👑", callback_data="activate_vip")
        ],
        [
            types.InlineKeyboardButton(text="📝 الكَلِمَات المَحْظُورَة", callback_data="btn_badwords"),
            types.InlineKeyboardButton(text="💡 نَصَائِح التَّأْمِين", callback_data="btn_tips")
        ],
        [
            types.InlineKeyboardButton(text="🛠️ فَحْص الصَّلَاحِيَات", callback_data="btn_checkperms"),
            types.InlineKeyboardButton(text="📈 فَوَائِد الحِمَايَة", callback_data="btn_benefits")
        ],
        [
            types.InlineKeyboardButton(text="❓ الأَسْئِلَة الشَّائِعَة", callback_data="btn_faq"),
            types.InlineKeyboardButton(text="⭐ تَقْيِيم البُوت", callback_data="btn_feedback")
        ],
        [
            types.InlineKeyboardButton(text="🤝 طَلَب دَعْم أَوْ شَرَاكَة 🤝", url=f"tg://user?id={DEVELOPER_ID}")
        ]
    ]
    return types.InlineKeyboardMarkup(inline_keyboard=kb_buttons)

@dp.message(Command("start"), F.chat.type == "private")
async def start_private(message: types.Message):
    user_id = message.from_user.id
    db_add_user_to_stats(user_id)
    
    rate_count, rate_avg = db_get_rating_stats()
    is_vip = db_is_user_vip(user_id)
    status_text = "✨ نوع حسابك: 👑 **VIP مدى الحياة ✅**\n" if is_vip else "✨ نوع حسابك: ⏳ **مجاني (خطة القناة الواحدة)**\n"
    
    welcome_msg = (
        "✨ **مَرْحَبًا بِكَ فِي بُوتْ حِمَايَة القَنَوَات التِّلْقَائِي** ✨\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        f"{status_text}"
        f"📊 تقييم البوت العام: ⭐ `{rate_avg}/10` (من قِبل `{rate_count}` شخص قيموا البوت)\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        "💡 يرجى اختيار إحدى الخدمات المتوفرة من القائمة أدناه:"
    )
    await message.answer(text=welcome_msg, reply_markup=get_main_menu_keyboard(user_id), parse_mode="Markdown")

# ================== NOTIFICATION HANDLERS ==================
@dp.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=KICKED))
async def bot_blocked_handler(event: types.ChatMemberUpdated):
    user = event.from_user
    notif_text = (
        "⚠️ **إشعار حظر (Block) جديد:**\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        f"👤 الاسم: {user.full_name}\n"
        f"🆔 الآيدي: `{user.id}`\n"
        f"🔗 الحساب: @{user.username if user.username else 'لا يوجد'}\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        "❌ قام المستخدم بحظر البوت وإيقافه."
    )
    await send_admin_notification(notif_text)

@dp.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=MEMBER))
async def bot_unblocked_or_started_handler(event: types.ChatMemberUpdated):
    if event.old_chat_member.status in [KICKED, LEFT]:
        user = event.from_user
        notif_text = (
            "🚀 **انضمام مستخدم جديد للبوت:**\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            f"👤 الاسم: {user.full_name}\n"
            f"🆔 الآيدي: `{user.id}`\n"
            f"🔗 الحساب: @{user.username if user.username else 'لا يوجد'}\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            "✅ قام بالدخول وتفعيل البوت الآن."
        )
        await send_admin_notification(notif_text)

# ================== CALLBACK HANDLERS ==================
@dp.callback_query(F.data == "btn_badwords")
async def btn_badwords(callback: types.CallbackQuery):
    text = (
        "📜 **قائمة الكلمات والعبارات التي يقوم البوت بنسفها فوراً:**\n\n"
        "البوت مزود بفلتر ذكي ومتطور يكتشف كافة العبارات النابية، والشتائم، والكلمات المسيئة حتى لو تم كتابتها برموز مشوهة أو حروف مكررة.\n\n"
        "💡 *ملاحظة:* يرجى رفع البوت مشرفاً بصلاحية حذف الرسائل ليقوم بدوره الحتمي."
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "btn_tips")
async def btn_tips(callback: types.CallbackQuery):
    text = (
        "💡 **نصائح ذهبية لتأمين وحماية قنوات التلجرام الكبيرة:**\n\n"
        "1️⃣ قم بتفعيل التحقق بخطوتين (Two-Step Verification) على حساب المالك الأصلي.\n"
        "2️⃣ لا ترفع أي بوت مجهول الهوية كمشرف بصلاحيات إدارية كاملة.\n"
        "3️⃣ تفادى تحويل روابط خارجية مجهولة قد تحتوي على ثغرات سبام.\n"
        "4️⃣ اعتمد على بوت حماية موثوق لتنظيف وضبط الألفاظ تلقائياً."
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "btn_checkperms")
async def btn_checkperms(callback: types.CallbackQuery):
    text = (
        "🛠️ **كيف تتأكد من أن البوت يشتغل بدون أي مشاكل؟**\n\n"
        "تأكد من إعطاء البوت الصلاحيات الإدارية التالية داخل القناة:\n"
        "✅ **حذف رسائل المشرفين والأعضاء (Delete Messages):** صلاحية حتمية لينجح في مسح السب والتحويل الفوري.\n"
        "❌ لا يحتاج البوت لصلاحيات مثل (إضافة مشرفين جدد أو تغيير معلومات القناة)."
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "btn_benefits")
async def btn_benefits(callback: types.CallbackQuery):
    text = (
        "📈 **ما هي الفوائد الكبيرة لحماية وضبط محتوى قناتك؟**\n\n"
        "🥇 **المصداقية والاحترافية:** المحتوى النظيف الخالي من الألفاظ البذيئة يجذب المتابعين والشركات للإعلان لديك.\n"
        "🥈 **توفير الوقت والجهد:** بدلاً من مراقبة المنشورات يدوياً، الروبوت يؤدي المهمة بدقة وفي أجزاء من الثانية.\n"
        "🥉 **منع السبام:** حذف أي منشور محوّل يمنع استغلال قناتك في ترويج إعلانات لقنوات أخرى."
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "btn_faq")
async def btn_faq(callback: types.CallbackQuery):
    text = (
        "❓ **الأسئلة الشائعة والإجابات السريعة (FAQ):**\n\n"
        "📌 **س: كم مدة الاشتراك التجريبي المجاني للبوت؟**\n"
        "📝 **ج:** يمنحك البوت 7 أيام مجانية كاملة لحماية قناتك الأولى تلقائياً فور ربطها بدون أكواد.\n\n"
        "📌 **س: ماذا يحدث لقناتي بعد انتهاء الخطة المجانية؟**\n"
        "📝 **ج:** يتوقف البوت عن الحذف التلقائي للمنشورات المسيئة أو المحولة، لحين تفعيل كود VIP دائم.\n\n"
        "📌 **س: هل ميزة الـ VIP تدعم حماية قنوات متعددة؟**\n"
        "📝 **ج:** نعم بكل تأكيد! تتيح لك خطة VIP المتقدمة ترقية حسابك بالكامل وحماية عدد قنوات لانهائي ولأوقات لانهائية مدى الحياة.\n\n"
        "📌 **س: كيف يتعرف البوت على القناة لحمايتها؟**\n"
        "📝 **ج:** بمجرد رفع البوت مشرفاً وتحويل رسالة واحدة منها للخاص هنا، يقوم بقراءة وتخزين بيانات القناة فوراً."
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]])
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "btn_feedback")
async def btn_feedback(callback: types.CallbackQuery):
    rate_count, rate_avg = db_get_rating_stats()
    text = (
        f"⭐ **تَقْيِيم أَدَاء وَجُودَة البُوتْ** ⭐\n\n"
        f"📊 الإحصائيات العامة الحالية للتقييم:\n"
        f"▪️ متوسط النتيجة الإجمالية: `{rate_avg}/10`\n"
        f"▪️ عدد الأشخاص الذين قيموا البوت حتى الآن: `{rate_count}` عضو مسجل.\n\n"
        f"يرجى اختيار تقييمك الشخصي للبوت من 1 إلى 10 مباشرة عبر الأزرار أدناه:"
    )
    buttons = [
        [
            types.InlineKeyboardButton(text="1️⃣", callback_data="rate_1"),
            types.InlineKeyboardButton(text="2️⃣", callback_data="rate_2"),
            types.InlineKeyboardButton(text="3️⃣", callback_data="rate_3"),
            types.InlineKeyboardButton(text="4️⃣", callback_data="rate_4"),
            types.InlineKeyboardButton(text="5️⃣", callback_data="rate_5")
        ],
        [
            types.InlineKeyboardButton(text="6️⃣", callback_data="rate_6"),
            types.InlineKeyboardButton(text="7️⃣", callback_data="rate_7"),
            types.InlineKeyboardButton(text="8️⃣", callback_data="rate_8"),
            types.InlineKeyboardButton(text="9️⃣", callback_data="rate_9"),
            types.InlineKeyboardButton(text="🔟", callback_data="rate_10")
        ],
        [types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة الرَّئِيسِيَّة", callback_data="menu_home")]
    ]
    await callback.message.edit_text(text, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data.startswith("rate_"))
async def process_rate_value(callback: types.CallbackQuery):
    rate_val = int(callback.data.split("_")[1])
    user_id = callback.from_user.id
    
    db_save_user_rating(user_id, rate_val)
    rate_count, rate_avg = db_get_rating_stats()
    
    user_info = f"👤 مستخدم: {callback.from_user.full_name} (`{callback.from_user.id}`)"
    report_text = f"📥 **وصلك تقييم أداء جديد للبوت من 10:**\n\n{user_info}\n⭐ التقييم المحدد: `{rate_val}/10`"
    
    try:
        await bot.send_message(chat_id=DEVELOPER_ID, text=report_text)
        kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْقَائِمَة", callback_data="menu_home")]])
        await callback.message.edit_text(f"✅ **شكراً جزيلاً لك!** تم تسجيل تقييمك وهو (`{rate_val}/10`) بنجاح.\n\n📊 الإحصائيات المحدثة الآن: `{rate_avg}/10` من قِبل `{rate_count}` مستخدم.", reply_markup=kb, parse_mode="Markdown")
    except:
        await callback.message.answer("❌ حدث خطأ أثناء إرسال التقييم.")
    await callback.answer()

@dp.callback_query(F.data == "menu_home")
async def menu_home(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    rate_count, rate_avg = db_get_rating_stats()
    is_vip = db_is_user_vip(user_id)
    status_text = "👑 نوع حسابك: **VIP مدى الحياة ✅**\n" if is_vip else "⏳ نوع حسابك: **مجاني (خطة القناة الواحدة)**\n"
    
    welcome_msg = (
        "✨ **مَرْحَبًا بِكَ فِي بُوتْ حِمَايَة القَنَوَات التِّلْقَائِي** ✨\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        f"{status_text}"
        f"📊 تقييم البوت العام: ⭐ `{rate_avg}/10` (من قِبل `{rate_count}` شخص قيموا البوت)\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        "💡 يرجى اختيار إحدى الخدمات المتوفرة من القائمة أدناه:"
    )
    await callback.message.edit_text(text=welcome_msg, reply_markup=get_main_menu_keyboard(user_id), parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "manage_menu")
async def manage_menu(callback: types.CallbackQuery):
    menu_buttons = [
        [types.InlineKeyboardButton(text="➕ إِضَافَة قَنَاة جَدِيدَة", callback_data="real_add_channel")],
        [types.InlineKeyboardButton(text="📋 قَائِمَة قَنَوَاتِي الـمَحْمِيَّة", callback_data="my_channels_list")],
        [types.InlineKeyboardButton(text="🔙 عَوْدَة لِلْخَلْف", callback_data="menu_home")]
    ]
    await callback.message.edit_text(
        "🛠️ **لَوْحَةُ التَّحَكُّمِ الـمُتَقَدِّمَة لِحِمَايَةِ القَنَوَاتِ:**\n\nاختر الإجراء المطلوب من الأزرار المتاحة أدناه:",
        reply_markup=types.InlineKeyboardMarkup(inline_keyboard=menu_buttons),
        parse_mode="Markdown"
    )
    await callback.answer()

@dp.callback_query(F.data == "real_add_channel")
async def real_add_channel(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    user_channels = db_get_channels_by_user(user_id)
    is_vip = db_is_user_vip(user_id)
    
    if len(user_channels) >= 1 and not is_vip:
        await callback.message.answer(
            "❌ **عذراً، لا يمكنك حماية أكثر من قناة واحدة في الحساب المجاني!**\n\n"
            "👑 يرجى ترقية حسابك إلى وضع **VIP مدى الحياة** لحماية عدد غير محدود من القنوات ولأجهزة لانهائية."
        )
        await callback.answer()
        return

    await callback.message.answer(
        "أضف البوت كمشرف في قناتك مع إعطائه جميع الصلاحيات اللازمة ثم حول أي رسالة من قناتك إلى البوت ليشتغل البوت بدون أخطاء ✅"
    )
    await state.set_state(UserStates.waiting_for_forward)
    await callback.answer()

@dp.callback_query(F.data == "my_channels_list")
async def my_channels_list(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_channels = db_get_channels_by_user(user_id)
    is_vip = db_is_user_vip(user_id)
    
    list_text = f"📋 **قائمة قنواتك المحمية (العدد الإجمالي: {len(user_channels)}):**\n\n"
    now = datetime.now()
    
    if not user_channels:
        list_text += "❌ لا تملك أي قنوات مضافة حالياً."
    else:
        for idx, ch in enumerate(user_channels, 1):
            try:
                chat_info = await bot.get_chat(ch["channel_id"])
                ch_title = chat_info.title
            except:
                ch_title = f"قناة {ch['channel_id']}"
                
            if ch["is_vip"] or is_vip:
                list_text += f"{idx}. 📢 **{ch_title}**\n   ⏳ المدة المتبقية: `♾️ VIP مدى الحياة (لانهائي)`\n\n"
            elif now > ch["expire_date"]:
                list_text += f"{idx}. 📢 **{ch_title}**\n   ⏳ المدة المتبقية: `❌ منتهي الصلاحية`\n\n"
            else:
                diff = ch["expire_date"] - now
                total_seconds = int(diff.total_seconds())
                hours = total_seconds // 3600
                minutes = (total_seconds % 3600) // 60
                
                days_text = diff.days
                remaining_hours_text = (total_seconds % 86400) // 3600
                
                list_text += (
                    f"{idx}. 📢 **{ch_title}**\n"
                    f"   ⏳ المدة المتبقية: `{hours}h:{minutes}m` "
                    f"({days_text} يوم و {remaining_hours_text} ساعة و {minutes} دقيقة)\n\n"
                )
                
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="🔙 عَوْدَة لِلَّوْحَة", callback_data="manage_menu")]])
    await callback.message.edit_text(list_text, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "activate_vip")
async def activate_vip_step(callback: types.CallbackQuery, state: FSMContext):
    vip_promo_text = (
        "👑 **مميزات ترقية حسابك إلى وضع الـ VIP مدى الحياة:**\n\n"
        "✅ **قنوات لانهائية:** يمكنك إضافة وحماية أي عدد تريده من القنوات دون أي قيود.\n"
        "✅ **مدة لانهائية:** الحماية ستظل شغال للأبد مدى الحياة دون الحاجة للتجديد.\n"
        "✅ **دعم فني خاص:** البوت يعطيك أولوية قصوى وسرعة تامة في معالجة وحذف الكلمات.\n\n"
        f"👤 لشراء كود التفعيل المباشر، تواصل مع المطور الآن: [اضغط هنا لمراسلتي](tg://user?id={DEVELOPER_ID})\n\n"
        "📝 إذا كنت تملك كود التفعيل بالفعل، أرسله الآن in الشات ليتم الترقية فوراً:"
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="👤 مراسلة المطور للشراء", url=f"tg://user?id={DEVELOPER_ID}")]])
    await callback.message.answer(vip_promo_text, reply_markup=kb, parse_mode="Markdown")
    await state.set_state(UserStates.waiting_for_vip_code)
    await callback.answer()

# ================== 🔒 EXCLUSIVE DEVELOPER/ADMIN OPERATIONS PANEL ==================
def get_developer_keyboard(admin_id: int):
    cursor.execute("SELECT notifications_enabled FROM admin_settings WHERE admin_id = ?", (admin_id,))
    row = cursor.fetchone()
    notif_status = "🔔 مفعلة" if (not row or row[0] == 1) else "🔕 معطلة"
    
    kb = [
        [types.InlineKeyboardButton(text="🔑 إنشاء كود VIP جديد", callback_data="gen")],
        [types.InlineKeyboardButton(text="📊 الإحصائيات الشاملة", callback_data="view_stats")],
        [types.InlineKeyboardButton(text=f"تنظيم الإشعارات ({notif_status})", callback_data="toggle_notifs")],
        [types.InlineKeyboardButton(text="📢 عمل إذاعة عامة (Broadcast)", callback_data="start_broadcast")]
    ]
    return types.InlineKeyboardMarkup(inline_keyboard=kb)

@dp.message(Command("panel"))
async def developer_exclusive_panel(message: types.Message):
    user_id = message.from_user.id
    if not db_is_admin(user_id): return
    await message.answer("👑 **لوحة تحكم الإدارة والأكواد المتقدمة:**", reply_markup=get_developer_keyboard(user_id), parse_mode="Markdown")

@dp.callback_query(F.data == "toggle_notifs")
async def toggle_notifs_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if not db_is_admin(user_id): return
    is_enabled = db_toggle_notifications(user_id)
    status_str = "✅ تم تشغيل استقبال إشعارات الأعضاء والقنوات." if is_enabled else "❌ تم إيقاف استقبال الإشعارات."
    await callback.answer(status_str, show_alert=True)
    await callback.message.edit_reply_markup(reply_markup=get_developer_keyboard(user_id))

@dp.callback_query(F.data == "view_stats")
async def view_stats(callback: types.CallbackQuery):
    if not db_is_admin(callback.from_user.id): return
    total_users, total_channels, total_codes = db_get_stats_counts()
    stats_msg = (
        "📊 **إحصائيات مشروع بوت الحماية الحالية:**\n\n"
        f"👥 **إجمالي المستخدمين بالخاص:** `{total_users}` مستخدم\n"
        f"📢 **إجمالي القنوات المحمية:** `{total_channels}` قناة\n"
        f"🔑 **أكواد VIP غير المستعملة:** `{total_codes}` كود جاهز\n"
    )
    kb = types.InlineKeyboardMarkup(inline_keyboard=[[types.InlineKeyboardButton(text="⬅️ عودة للوحة", callback_data="dev_back")]])
    await callback.message.edit_text(stats_msg, reply_markup=kb, parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "dev_back")
async def dev_back(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if not db_is_admin(user_id): return
    await callback.message.edit_text("👑 **لوحة تحكم الإدارة والأكواد المتقدمة:**", reply_markup=get_developer_keyboard(user_id), parse_mode="Markdown")
    await callback.answer()

@dp.callback_query(F.data == "start_broadcast")
async def start_broadcast(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != DEVELOPER_ID: 
        await callback.answer("❌ هذا الإجراء حكر على مالك البوت الأساسي فقط.", show_alert=True)
        return
    await callback.message.answer("📢 أرسل الآن الرسالة التي تريد إرسالها لجميع مستخدمي البوت:")
    await state.set_state(AdminStates.waiting_for_broadcast)
    await callback.answer()

@dp.callback_query(F.data == "gen")
async def gen(callback: types.CallbackQuery, state: FSMContext):
    if not db_is_admin(callback.from_user.id): return
    await callback.message.answer("أرسل الكود الجديد الذي تريد إنشائه في قاعدة البيانات:")
    await state.set_state(AdminStates.waiting_for_code)
    await callback.answer()

# ================== TEXT MESSAGES HANDLERS ==================
@dp.message(UserStates.waiting_for_forward)
async def process_channel_forward(message: types.Message, state: FSMContext):
    if message.forward_origin and message.forward_origin.type == "channel":
        channel_id = message.forward_origin.chat.id
        user_id = message.from_user.id
        is_vip = db_is_user_vip(user_id)
        
        expire_date = datetime.now() + timedelta(days=99999) if is_vip else datetime.now() + timedelta(days=7)
        db_add_channel(channel_id, user_id, expire_date, is_vip=is_vip)
        
        try:
            chat_info = await bot.get_chat(channel_id)
            ch_name = chat_info.title
        except: ch_name = "مخفية/خاصة"
            
        notif_text = (
            "📢 **تم ربط قناة جديدة بالبوت:**\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            f"👤 المالك: {message.from_user.full_name}\n"
            f"🆔 آيدي المالك: `{user_id}`\n"
            f"📺 القناة: {ch_name}\n"
            f"🆔 آيدي القناة: `{channel_id}`\n"
            f"📊 رتبة الاشتراك: {'👑 VIP مدى الحياة' if is_vip else '⏳ تجريبي 7 أيام'}\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            "🛡️ نظام الحماية التلقائي يعمل الآن داخلها."
        )
        await send_admin_notification(notif_text)
        await state.clear()
        await message.answer("✅ **تم ربط القناة بنجاح وبدء الحماية الحتمية!**\nاضغط /start للدخول للوحة التحكم مجدداً.")
    else:
        await message.answer("❌ خطأ! يرجى تحويل منشور صالح من القناة التي رفعت فيها البوت مشرفاً.")

@dp.message(UserStates.waiting_for_vip_code)
async def process_vip_code(message: types.Message, state: FSMContext):
    code = message.text.strip()
    user_id = message.from_user.id
    if db_check_and_use_code(code):
        db_promote_user_to_vip(user_id)
        
        notif_text = (
            "👑 **ترقية حساب VIP جديد عبر كود:**\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            f"👤 العضو: {message.from_user.full_name}\n"
            f"🆔 الآيدي: `{user_id}`\n"
            f"🔑 الكود المستخدم: `{code}`\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            "✅ تم منح المستخدم ميزات الترقية اللانهائية مدى الحياة."
        )
        await send_admin_notification(notif_text)
        await message.answer("🎉 **مبروك! تم ترقية حسابك بالكامل إلى وضع VIP مدى الحياة بنجاح!**\nاضغط /start لتحديث القوائم.")
        await state.clear()
    else:
        await message.answer("❌ الكود خاطئ أو مستعمل مسبقاً! يرجى التأكد من المطور.")

@dp.message(AdminStates.waiting_for_code)
async def save_code(message: types.Message, state: FSMContext):
    if not db_is_admin(message.from_user.id): return
    code = message.text.strip()
    db_add_code(code)
    await state.clear()
    await message.answer(f"✅ تم إنشاء كود الـ VIP بنجاح:\n`{code}`")

@dp.message(AdminStates.waiting_for_broadcast, F.from_user.id == DEVELOPER_ID)
async def process_broadcast(message: types.Message, state: FSMContext):
    users = db_get_all_users()
    await message.answer(f"🚀 جاري بدء الإرسال الإذاعي...")
    success_count = 0
    for u_id in users:
        try:
            await bot.send_message(chat_id=u_id, text=message.text, entities=message.entities)
            success_count += 1
            await asyncio.sleep(0.05)
        except: pass
    await state.clear()
    await message.answer(f"✅ انتهى البث بنجاح وتم إرسال الإذاعة لـ `{success_count}` مستخدم بنشاط.")

# ================== 🔒 COMMANDS FOR MANAGEMENT ==================
@dp.message(Command("help_dev"))
async def help_dev_commands(message: types.Message):
    user_id = message.from_user.id
    if not db_is_admin(user_id): return
    admin_help = (
        "👮‍♂️ **دليل أوامر المشرفين (Admins) في البوت:**\n\n"
        "🔹 `/admins` -> لعرض قائمة بكل الأدمنز المشرفين حالياً على البوت.\n"
        "🔹 `/check_channel آيدي_القناة` -> لفحص حالة أي قناة مسجلة.\n"
    )
    if user_id == DEVELOPER_ID:
        dev_help = (
            "👑 **أوامر المطور الحصرية والسرية:**\n\n"
            "🔸 `/panel` -> لفتح لوحة التحكم والإعدادات وإيقاف/تشغيل الإشعارات.\n"
            "🔸 `/add_admin آيدي_المشرف` -> لرفع مستخدم جديد إلى مرتبة أدمن.\n"
            "🔸 `/del_admin آيدي_المشرف` -> لسحب رتبة الأدمن وحذف إعداداته.\n"
            "🔸 `/vip_user آيدي_المستخدم` -> لتفعيل حساب مستخدم لـ VIP دائم.\n"
            "🔸 `/vip_channel آيدي_القناة` -> لتفعيل حماية قناة لـ VIP دائم.\n"
        )
        await message.answer(f"{dev_help}\n\n--------------------\n\n{admin_help}", parse_mode="Markdown")
    else:
        await message.answer(admin_help, parse_mode="Markdown")

@dp.message(Command("add_admin"), F.from_user.id == DEVELOPER_ID)
async def add_admin_command(message: types.Message):
    try:
        new_admin_id = int(message.text.split()[1])
        db_add_admin(new_admin_id)
        await setup_bot_commands_menu(bot)
        await message.answer(f"✅ تم إضافة المستخدم `{new_admin_id}` كمشرف بنجاح وتحديث قائمته الأوتوماتيكية!")
    except:
        await message.answer("❌ اكتب: `/add_admin آيدي_الأدمن`")

@dp.message(Command("del_admin"), F.from_user.id == DEVELOPER_ID)
async def del_admin_command(message: types.Message):
    try:
        target_admin_id = int(message.text.split()[1])
        db_del_admin(target_admin_id)
        try: await bot.delete_my_commands(scope=types.BotCommandScopeChat(chat_id=target_admin_id))
        except: pass
        await message.answer(f"❌ تم سحب رتبة المشرف وحذف إعدادات الآيدي `{target_admin_id}` بنجاح!")
    except:
        await message.answer("❌ اكتب: `/del_admin آيدي_الأدمن`")

@dp.message(Command("vip_user"), F.from_user.id == DEVELOPER_ID)
async def direct_vip_user(message: types.Message):
    try:
        target_user_id = int(message.text.split()[1])
        db_promote_user_to_vip(target_user_id)
        await message.answer(f"👑 تم تفعيل حساب المستخدم `{target_user_id}` VIP مدى الحياة مباشرة!")
    except:
        await message.answer("❌ اكتب: `/vip_user آيدي_المستخدم`")

@dp.message(Command("vip_channel"), F.from_user.id == DEVELOPER_ID)
async def direct_vip_channel(message: types.Message):
    try:
        target_channel_id = int(message.text.split()[1])
        db_promote_channel_direct(target_channel_id)
        await message.answer(f"👑 تم تفعيل حماية القناة `{target_channel_id}` VIP مدى الحياة مباشرة!")
    except:
        await message.answer("❌ اكتب: `/vip_channel آيدي_القناة`")

@dp.message(Command("admins"))
async def list_admins_command(message: types.Message):
    if not db_is_admin(message.from_user.id): return
    admins = db_get_all_admins()
    msg = f"👑 **مالك المشروع:** `{DEVELOPER_ID}`\n\n👮‍♂️ **قائمة المشرفين الحالية ({len(admins)}):**\n"
    for a_id in admins: msg += f"🔹 المشرف: `{a_id}`\n"
    await message.answer(msg, parse_mode="Markdown")

@dp.message(Command("check_channel"))
async def check_channel_command(message: types.Message):
    if not db_is_admin(message.from_user.id): return
    try:
        target_ch_id = int(message.text.split()[1])
        data = db_get_channel_by_id(target_ch_id)
        if not data:
            await message.answer("❌ القناة غير مسجلة.")
            return
        now = datetime.now()
        status = "👑 VIP مدى الحياة" if data["is_vip"] else ("❌ منتهي" if now > data["expire_date"] else f"⏳ متبقي { (data['expire_date'] - now).days + 1 } أيام مجانية")
        await message.answer(f"📋 **تقرير فحص القناة:**\n\n🆔 الآيدي: `{target_ch_id}`\n📊 الحالة: **{status}**", parse_mode="Markdown")
    except:
        await message.answer("❌ اكتب: `/check_channel آيدي_القناة`")

# ================== CHANNEL MONITOR ==================
@dp.channel_post()
async def monitor_channel_posts(message: types.Message):
    channel_id = message.chat.id
    now = datetime.now()
    data = db_get_channel_by_id(channel_id)
    if not data: return
    if not data["is_vip"] and now > data["expire_date"]: return

    if message.forward_origin is not None:
        try: await message.delete()
        except: return

    text = message.text or message.caption or ""
    if text and is_bad(text):
        try: await message.delete()
        except: pass

# ================== RUN & SETUP INITIAL MENU ==================
async def main():
    print("جاري إعداد وتطبيق نظام الـ Bot Commands المخصص بصورة حتمية...")
    await setup_bot_commands_menu(bot)
    print("تم التشغيل الكامل بنجاح. البوت جاهز تماماً للإطلاق!")
    
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())