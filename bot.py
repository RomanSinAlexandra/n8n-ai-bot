import os
import logging
import asyncio
import aiohttp
from io import BytesIO
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
WHISPER_API_URL = os.getenv("WHISPER_API_URL")
WHISPER_API_KEY = os.getenv("WHISPER_API_KEY")
WHISPER_MODEL = os.getenv("WHISPER_MODEL")
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

async def transcribe_voice(voice_buffer: BytesIO) -> str:
    data = aiohttp.FormData()

    data.add_field('file', voice_buffer, filename='voice.ogg', content_type='audio/ogg')
    data.add_field('model', WHISPER_MODEL)
    data.add_field('language', 'uk')
    
    headers = {"Authorization": f"Bearer {WHISPER_API_KEY}"}
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(WHISPER_API_URL, headers=headers, data=data) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    return result.get("text", "").strip()
                else:
                    error_msg = await resp.text()
                    logging.error(f"Помилка Whisper API: статус {resp.status}, відповідь: {error_msg}")
                    return ""
    except Exception as e:
        logging.error(f"Помилка під час транскрибації: {e}")
        return ""

async def send_to_n8n(user_id: int, user_name: str, text: str):
    payload = {
        "user_id": user_id,
        "user_name": user_name,
        "message": text
    }
    
    timeout = aiohttp.ClientTimeout(total=320)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(N8N_WEBHOOK_URL, json=payload) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("reply", "Вибачте, сталася помилка при обробці запиту.")
                else:
                    return f"Помилка сервера n8n: статус {response.status}"
    except asyncio.TimeoutError:
        return "ШІ-агент задумався надовго. Спробуйте повторити запит трохи пізніше."
    except Exception as e:
        logging.error(f"Помилка зв'язку з n8n: {e}")
        return "Не вдалося з'єднатися з сервером автоматизації."

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer("Привіт! Я — ваш ШІ-асистент. Готовий допомогти з розкладом. Ви можете писати мені або надсилати голосові повідомлення!")

@dp.message(F.voice)
async def handle_voice_message(message: types.Message):
    await bot.send_chat_action(chat_id=message.chat.id, action="record_voice")

    file_id = message.voice.file_id
    file = await bot.get_file(file_id)
    
    voice_buffer = BytesIO()
    await bot.download_file(file.file_path, voice_buffer)
    voice_buffer.seek(0)
    
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    transcribed_text = await transcribe_voice(voice_buffer)
    
    if not transcribed_text:
        await message.answer("Не вдалося розпізнати ваше голосове повідомлення. Спробуйте сказати чіткіше або напишіть текстом.")
        return
    
    response_text = await send_to_n8n(
        message.from_user.id, 
        message.from_user.full_name, 
        transcribed_text
    )
    
    await message.answer(response_text)

@dp.message(F.text)
async def handle_text_message(message: types.Message):
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    
    response_text = await send_to_n8n(
        message.from_user.id, 
        message.from_user.full_name, 
        message.text
    )
    await message.answer(response_text)

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())