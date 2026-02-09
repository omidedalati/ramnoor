import os
import io
import re
import logging
import json
from datetime import datetime, timedelta
from contextlib import redirect_stdout

import pandas as pd
import matplotlib
matplotlib.use("Agg")  # تنظیم بک‌اند برای سرور بدون مانیتور
import matplotlib.pyplot as plt
import seaborn as sns
from openai import OpenAI

import telegram
from telegram import Update  # <--- Added this import
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from telegram.request import HTTPXRequest

# ============================
#  تنظیمات و پیکربندی
# ============================

# 1. توکن تلگرام
TELEGRAM_TOKEN = "7909728428:AAHXXHzJOSEqHUzbEe1hEYVT38i7cA4e2yk"

# 2. تنظیمات هوش مصنوعی (OpenRouter)
OPENROUTER_API_KEY = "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"  # <--- کلید خود را اینجا بگذارید
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
AI_MODEL_NAME = "google/gemini-2.0-flash-exp:free"

# 3. مسیر فایل‌ها
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data", "control")
os.makedirs(DATA_DIR, exist_ok=True)
EXCEL_FILE = os.path.join(DATA_DIR, "projects.xlsx")
CONTEXT_FILE = os.path.join(DATA_DIR, "bot_context.txt")

# 4. تنظیمات لاگینگ
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# لیست درصدهای پیشرفت برای دکمه‌ها
PROGRESS_OPTIONS = [25, 50, 75, 100]

# ============================
#  بخش ۱: مدیریت فایل اکسل
# ============================

def load_projects_data():
    """خواندن فایل اکسل و بازگرداندن دیکشنری {نام_شیت: دیتافریم}"""
    if not os.path.exists(EXCEL_FILE):
        return {}

    try:
        xls = pd.ExcelFile(EXCEL_FILE)
        projects = {sheet_name: xls.parse(sheet_name) for sheet_name in xls.sheet_names}

        for name, df in projects.items():
            # تمیزکاری نام ستون‌ها
            df.columns = [str(c).strip() for c in df.columns]

            # اطمینان از وجود ستون‌های حیاتی
            if "ID" not in df.columns:
                df["ID"] = range(1, len(df) + 1)
            
            if "Progress (%)" not in df.columns:
                df["Progress (%)"] = 0

            df["ID"] = pd.to_numeric(df["ID"], errors="coerce").fillna(0).astype(int)
            df["Progress (%)"] = pd.to_numeric(df["Progress (%)"], errors="coerce").fillna(0).astype(float)
            
            # تبدیل تاریخ‌ها به رشته برای نمایش بهتر
            if "Start Date" in df.columns:
                df["Start Date"] = df["Start Date"].astype(str)
            if "End Date" in df.columns:
                df["End Date"] = df["End Date"].astype(str)

            # ستون موقت برای منطق بات
            df["Last Progress (%)"] = df["Progress (%)"]
            projects[name] = df

        return projects
    except Exception as e:
        logger.error(f"Error loading Excel: {e}")
        return {}

def save_projects_data(projects):
    """ذخیره تغییرات در اکسل"""
    try:
        # حذف ستون‌های موقت قبل از ذخیره
        projects_to_save = {}
        for sheet_name, df in projects.items():
            df_copy = df.copy()
            if "Last Progress (%)" in df_copy.columns:
                df_copy = df_copy.drop(columns=["Last Progress (%)"])
            projects_to_save[sheet_name] = df_copy

        with pd.ExcelWriter(EXCEL_FILE, engine="openpyxl") as writer:
            for sheet_name, df in projects_to_save.items():
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        return True
    except PermissionError:
        logger.error("Excel file is open!")
        return False
    except Exception as e:
        logger.error(f"Save error: {e}")
        return False

def get_combined_dataframe():
    """ترکیب تمام شیت‌ها در یک دیتافریم واحد برای تحلیل هوش مصنوعی"""
    projects = load_projects_data()
    all_dfs = []
    for name, df in projects.items():
        df_copy = df.copy()
        df_copy['Project Name'] = name  # اضافه کردن نام پروژه به عنوان یک ستون
        all_dfs.append(df_copy)
    
    if all_dfs:
        return pd.concat(all_dfs, ignore_index=True)
    return pd.DataFrame()

# ============================
#  بخش ۲: منطق هوش مصنوعی (AI)
# ============================

def get_ai_response(user_query, df_schema, df_sample, api_key):
    """ارسال درخواست به هوش مصنوعی برای دریافت کد پایتون"""
    if not api_key:
        return "کلید API هوش مصنوعی تنظیم نشده است."

    client = OpenAI(
        base_url=OPENROUTER_BASE_URL,
        api_key=api_key,
    )

    system_prompt = f"""
You are a Python Data Analyst Assistant for Project Management.
You have a pandas DataFrame named `df` which contains data from ALL projects.

DATAFRAME SCHEMA:
{df_schema}

SAMPLE DATA:
{df_sample}

RULES:
1. Answer in Persian (Farsi).
2. If the user asks for a chart or analysis, generate PYTHON CODE.
3. Wrap code in ```python ... ``` blocks.
4. Use `df` directly. Do NOT load CSV/Excel.
5. Use `matplotlib` or `seaborn` for plots. Do NOT use `plt.show()`.
6. Use `print()` to show text results (numbers, lists, tables).
7. If the question is irrelevant to data, just answer normally in Persian.
"""

    try:
        completion = client.chat.completions.create(
            model=AI_MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_query}
            ]
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"خطا در ارتباط با هوش مصنوعی: {e}"

def execute_ai_code(code, df):
    """اجرای کد تولید شده توسط هوش مصنوعی"""
    # تمیزکاری کد
    code = code.replace("plt.show()", "")
    
    buffer_out = io.StringIO()
    image_buf = None
    success = False
    error_msg = None

    try:
        # اجرای کد و ضبط خروجی متنی
        with redirect_stdout(buffer_out):
            # محیط ایزوله اجرا
            local_scope = {"df": df, "plt": plt, "sns": sns, "pd": pd}
            exec(code, {}, local_scope)
        
        success = True
        
        # چک کردن اینکه آیا نموداری تولید شده؟
        if plt.get_fignums():
            image_buf = io.BytesIO()
            plt.savefig(image_buf, format='png', dpi=100, bbox_inches='tight')
            image_buf.seek(0)
            plt.clf()  # پاک کردن برای دفعه بعد

    except Exception as e:
        error_msg = str(e)

    return success, buffer_out.getvalue(), image_buf, error_msg

# ============================
#  بخش ۳: لاجیک‌های پروژه (تاخیر و ...)
# ============================

def apply_delay(df, task_id, delay_minutes):
    """اعمال تاخیر (مشابه کد قبلی شما)"""
    if delay_minutes <= 0: return df, 0
    
    # تبدیل موقت به datetime
    df["Start Date"] = pd.to_datetime(df["Start Date"], errors='coerce')
    df["End Date"] = pd.to_datetime(df["End Date"], errors='coerce')

    mask = df["ID"] == task_id
    if not mask.any(): return df, 0
    
    idx = df[mask].index[0]
    
    # اعمال تاخیر
    if pd.notna(df.loc[idx, "End Date"]):
        df.loc[idx, "End Date"] = df.loc[idx, "End Date"] + timedelta(minutes=delay_minutes)
    
    # منطق ساده انتشار تاخیر (Simplified)
    # برای جلوگیری از پیچیدگی در این فایل واحد، فقط روی خود تسک اعمال می‌کنیم
    # اگر منطق پیچیده Dependencies دارید، تابع خودتان را اینجا جایگزین کنید
    
    # بازگشت به string
    df["Start Date"] = df["Start Date"].astype(str)
    df["End Date"] = df["End Date"].astype(str)
    
    return df, 1

# ============================
#  بخش ۴: هندلرهای تلگرام
# ============================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 سلام! من دستیار هوشمند مدیریت پروژه هستم.\n\n"
        "🔹 **مدیریت:** دستور /projects برای لیست پروژه‌ها و ثبت پیشرفت.\n"
        "🔹 **هوش مصنوعی:** هر سوالی دارید بپرسید (مثلاً: 'نمودار پیشرفت پروژه الفا رو بکش' یا 'چندتا تسک عقب افتاده داریم؟')."
    )

async def show_projects_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    projects = load_projects_data()
    if not projects:
        await update.message.reply_text("📂 هیچ فایل پروژه‌ای یافت نشد.")
        return

    keyboard = [[telegram.InlineKeyboardButton(f"📂 {name}", callback_data=f"select_{name}")] for name in projects.keys()]
    reply_markup = telegram.InlineKeyboardMarkup(keyboard)
    
    text = "لطفاً پروژه مورد نظر را انتخاب کنید:"
    if update.message:
        await update.message.reply_text(text, reply_markup=reply_markup)
    else:
        await update.callback_query.edit_message_text(text, reply_markup=reply_markup)

# --- هندلرهای دکمه‌ای (Callback) ---
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id

    # بازگشت
    if data == "back_to_projects":
        await show_projects_command(update, context)
        return

    # انتخاب پروژه
    if data.startswith("select_"):
        project_name = data.split("_", 1)[1]
        context.user_data['active_project'] = project_name # ذخیره در مموری موقت
        
        projects = load_projects_data()
        df = projects.get(project_name)
        
        # پیدا کردن اولین تسک ناتمام
        pending = df[df["Progress (%)"] < 100].sort_values("ID")
        if pending.empty:
            await query.edit_message_text(f"✅ پروژه {project_name} تکمیل شده است.", 
                                          reply_markup=telegram.InlineKeyboardMarkup([[telegram.InlineKeyboardButton("🔙 لیست", callback_data="back_to_projects")]]))
        else:
            task = pending.iloc[0]
            await send_task_card(query.message, project_name, task)

    # ثبت پیشرفت
    elif data.startswith("progress_"):
        parts = data.split("_") # progress_ProjectName_TaskID_Percent
        project_name = parts[1]
        task_id = int(parts[2])
        percent = float(parts[3])
        
        projects = load_projects_data()
        if project_name in projects:
            df = projects[project_name]
            df.loc[df["ID"] == task_id, "Progress (%)"] = percent
            projects[project_name] = df
            if save_projects_data(projects):
                await query.message.reply_text(f"✅ تسک {task_id} در {project_name} به {int(percent)}% تغییر یافت.")
                # نشان دادن تسک بعدی... (برای خلاصه شدن کد تکرار نمیکنم)
            else:
                await query.message.reply_text("⛔ خطا در ذخیره فایل.")

    # ثبت تاخیر (ورود به حالت انتظار)
    elif data.startswith("delay_"):
        parts = data.split("_")
        project_name = parts[1]
        task_id = int(parts[2])
        context.user_data['waiting_for_delay'] = (project_name, task_id)
        
        cancel_btn = telegram.InlineKeyboardMarkup([[telegram.InlineKeyboardButton("🔙 انصراف", callback_data=f"select_{project_name}")]])
        await query.edit_message_text(f"⏳ برای تسک {task_id}، میزان تأخیر (دقیقه) را بنویسید:", reply_markup=cancel_btn)

async def send_task_card(message, project_name, task):
    """ارسال پیام وضعیت تسک با دکمه‌ها"""
    text = (f"🏗 **پروژه:** {project_name}\n"
            f"📌 **تسک:** `{task['ID']}` - {task['Task Name']}\n"
            f"📅 **پایان:** {task['End Date']}\n"
            f"📊 **پیشرفت:** {int(task['Progress (%)'])}%")
    
    buttons = []
    # ردیف درصدها
    row = [telegram.InlineKeyboardButton(f"{p}%", callback_data=f"progress_{project_name}_{task['ID']}_{p}") 
           for p in PROGRESS_OPTIONS if p > task['Progress (%)']]
    if row: buttons.append(row)
    
    # دکمه تاخیر و بازگشت
    buttons.append([telegram.InlineKeyboardButton("⏳ اعلام تأخیر", callback_data=f"delay_{project_name}_{task['ID']}")])
    buttons.append([telegram.InlineKeyboardButton("🔙 لیست پروژه‌ها", callback_data="back_to_projects")])
    
    try:
        await message.edit_text(text, reply_markup=telegram.InlineKeyboardMarkup(buttons), parse_mode="Markdown")
    except:
        await message.reply_text(text, reply_markup=telegram.InlineKeyboardMarkup(buttons), parse_mode="Markdown")

# --- هندلر پیام متنی (هوش مصنوعی + ورودی تاخیر) ---
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    user_id = update.effective_user.id
    
    # 1. اگر منتظر عدد تاخیر هستیم
    if "waiting_for_delay" in context.user_data:
        project_name, task_id = context.user_data.pop("waiting_for_delay")
        try:
            minutes = int(user_text)
            projects = load_projects_data()
            if project_name in projects:
                df, _ = apply_delay(projects[project_name], task_id, minutes)
                projects[project_name] = df
                save_projects_data(projects)
                await update.message.reply_text(f"✅ {minutes} دقیقه تاخیر برای تسک {task_id} ثبت شد.")
            else:
                await update.message.reply_text("❌ پروژه پیدا نشد.")
        except ValueError:
            await update.message.reply_text("لطفاً فقط عدد وارد کنید.")
        return

    # 2. اگر پیام عادی است -> ارسال به هوش مصنوعی
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
    
    # بارگذاری کل داده‌ها برای تحلیل
    df_combined = get_combined_dataframe()
    
    if df_combined.empty:
        await update.message.reply_text("📂 داده‌ای برای تحلیل وجود ندارد. لطفاً فایل اکسل را بررسی کنید.")
        return

    # ساخت Schema برای پرامپت
    schema = "\n".join([f"{col}: {dtype}" for col, dtype in df_combined.dtypes.items()])
    sample = df_combined.head(3).to_string()

    # دریافت کد از AI
    ai_response = get_ai_response(user_text, schema, sample, OPENROUTER_API_KEY)
    
    # استخراج کد پایتون از پاسخ
    code_match = re.search(r"```python(.*?)```", ai_response, re.DOTALL)
    
    if code_match:
        code_to_run = code_match.group(1)
        # اجرا
        success, text_out, image_buf, error = execute_ai_code(code_to_run, df_combined)
        
        if success:
            if image_buf:
                await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="upload_photo")
                caption = text_out[:1000] if text_out else "📊 نمودار تحلیل داده"
                await update.message.reply_photo(photo=image_buf, caption=caption)
            elif text_out:
                await update.message.reply_text(f"📝 نتیجه:\n{text_out}")
            else:
                await update.message.reply_text("✅ عملیات انجام شد (خروجی متنی یا تصویری نداشت).")
        else:
            await update.message.reply_text(f"❌ خطا در اجرای کد تحلیل:\n{error}")
    else:
        # اگر کدی تولید نکرد (سوال عمومی بوده)
        await update.message.reply_text(ai_response)
    el

# ============================
#  Main Loop
# ============================

def main():
    print("🚀 Bot started...")
    
    # ساخت فایل نمونه اگر نباشد
    if not os.path.exists(EXCEL_FILE):
        print("⚠️ Excel not found, creating sample...")
        try:
            df = pd.DataFrame({
                "ID": [1, 2, 3],
                "Task Name": ["Start", "Middle", "End"],
                "Start Date": ["2023-01-01", "2023-01-02", "2023-01-03"],
                "End Date": ["2023-01-02", "2023-01-03", "2023-01-04"],
                "Progress (%)": [100, 50, 0]
            })
            with pd.ExcelWriter(EXCEL_FILE) as writer:
                df.to_excel(writer, sheet_name="Sample Project", index=False)
        except: pass

    # برای پروکسی (اگر نیاز دارید)
    request = HTTPXRequest(connection_pool_size=8, connect_timeout=60, read_timeout=60)
    
    application = Application.builder().token(TELEGRAM_TOKEN).request(request).build()

    # هندلرها
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("projects", show_projects_command))
    application.add_handler(CallbackQueryHandler(button_handler))
    
    # هندلر پیام متنی (هوش مصنوعی + ورودی‌ها)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    application.run_polling()

if __name__ == "__main__":
    main()
