import os
import queue
import time
from datetime import datetime
import json
import random
import asyncio

import schedule
from playsound import playsound
import edge_tts
from langdetect import detect

import sounddevice as sd
from vosk import Model, KaldiRecognizer

# -------------------------
# CONFIG
# -------------------------
WAKE_WORD = "monika"
MUSIC_FILE = "music.m4a"
LANG_MODE = "english"   # or "bengali"
EMOTION = "neutral"

PROGRESS_FILE = "daily_progress.txt"
TASK_FILE = "tasks.txt"

# Vosk model path (English)
MODEL_PATH = "model/vosk-model-small-en-us-0.15"  # change if your folder is different

# -------------------------
# HUMAN-LIKE VOICE (Edge-TTS)
# -------------------------

# Female neural voices
EN_VOICE = "en-IN-NeerjaNeural"    # Indian English female
BN_VOICE = "bn-IN-TanishaaNeural"  # Bengali female

async def tts_and_play(text: str, voice_name: str, out_file: str):
    tts = edge_tts.Communicate(text, voice_name)
    await tts.save(out_file)
    playsound(out_file)

def speak(text: str):
    """Speak in current language with neural female voice."""
    global LANG_MODE
    voice = EN_VOICE
    out_file = "voice_en.mp3"
    if LANG_MODE == "bengali":
        voice = BN_VOICE
        out_file = "voice_bn.mp3"

    print(f"Monika ({LANG_MODE}):", text)
    try:
        asyncio.run(tts_and_play(text, voice, out_file))
    except Exception as e:
        print("TTS error:", e)

# -------------------------
# Check Vosk model
# -------------------------

if not os.path.exists(MODEL_PATH):
    print("Vosk model missing.")
    speak("Vosk model missing. Please download the model and place it correctly.")
    raise SystemExit

model = Model(MODEL_PATH)
recognizer = KaldiRecognizer(model, 16000)
audio_q = queue.Queue()

def audio_callback(indata, frames, time_info, status):
    if status:
        print("Sounddevice status:", status)
    audio_q.put(bytes(indata))

def listen_from_mic(timeout: float = None) -> str:
    """Listen from microphone and return recognized text."""
    recognizer.Reset()
    result = ""
    with sd.RawInputStream(
        samplerate=16000,
        blocksize=8000,
        dtype="int16",
        channels=1,
        callback=audio_callback,
    ):
        start = time.time()
        while True:
            data = audio_q.get()
            if recognizer.AcceptWaveform(data):
                res = json.loads(recognizer.Result())
                text = res.get("text", "")
                result += " " + text
                break
            if timeout and (time.time() - start) > timeout:
                break
    return result.strip()

def listen_auto() -> str:
    """Listen and auto-detect language (English/Bengali) using langdetect."""
    global LANG_MODE
    text = listen_from_mic(timeout=5)
    print("You:", text)
    if not text:
        return ""
    try:
        lang = detect(text)
        if lang.startswith("bn"):
            LANG_MODE = "bengali"
        else:
            LANG_MODE = "english"
    except Exception:
        pass
    return text.lower()

# -------------------------
# Emotion detection
# -------------------------

def detect_emotion(t: str):
    global EMOTION
    t = t.lower()
    sad = ["tired", "sad", "boring", "confused", "pressure", "stress", "chinta",
           "kharap", "lonely"]
    happy = ["happy", "good", "great", "awesome", "majja", "bhalo", "excited", "proud"]
    if any(w in t for w in sad):
        EMOTION = "sad"
    elif any(w in t for w in happy):
        EMOTION = "happy"
    else:
        EMOTION = "neutral"

def emotion_reply(msg: str) -> str:
    if EMOTION == "sad":
        return msg + " Chinta korona, ami achhi tomar sathe. Dheere dheere sob thik hoye jabe."
    if EMOTION == "happy":
        return msg + " Wah! Eibhabei energy maintain koro."
    return msg

# -------------------------
# Greetings, time & date
# -------------------------

def greet_time_based():
    now = datetime.now().hour
    if now < 5:
        base = "You should sleep now."
        bn = "Ekhon ghumer somoy, valo kore ghumao."
    elif now < 12:
        base = "Good morning, let's study well today."
        bn = "Shubho shokal, aaj bhalo kore porashuna korbo."
    elif now < 18:
        base = "Good afternoon, keep going."
        bn = "Shubho dupur, porashuna cholte thakuk."
    else:
        base = "Good evening, don't forget your night study."
        bn = "Shubho sandhya, rater porashuna bhulbena."
    speak(bn if LANG_MODE == "bengali" else base)

def tell_time():
    now = datetime.now()
    t_str = now.strftime("%I:%M %p")
    d_str = now.strftime("%d %B %Y")
    if LANG_MODE == "bengali":
        speak(f"Ekhon shomoy {t_str}. Aajker tarikh {d_str}.")
    else:
        speak(f"The time is {t_str}, and today's date is {d_str}.")

# -------------------------
# Motivation system
# -------------------------

MOTIVATION_LINES_EN = [
    "Small consistent steps beat big random efforts.",
    "You are not late. You are right on time for your own journey.",
    "Focus for just the next twenty five minutes. Nothing else matters.",
    "Your future self will thank you for what you are doing now.",
]

MOTIVATION_LINES_BN = [
    "Chhoto chhoto step e boro success ashe.",
    "Tumi ekdomo late na, tomar journey tomar nijer time e choltese.",
    "Ekhon sudhu agami poychollish minute e focus koro.",
    "Tomar future self aajker porashunar jonno tomake dhonnobaad dibe.",
]

def motivate():
    if LANG_MODE == "bengali":
        line = random.choice(MOTIVATION_LINES_BN)
    else:
        line = random.choice(MOTIVATION_LINES_EN)
    speak(emotion_reply(line))

# -------------------------
# Reminder & schedule
# -------------------------

def play_music():
    if os.path.exists(MUSIC_FILE):
        try:
            playsound(MUSIC_FILE)
        except Exception as e:
            print("Music error:", e)
    else:
        speak("Music file paoya jacche na.")

def remind_music(task: str):
    speak(emotion_reply(f"Tomar kaj shuru hote jachhe: {task}. Ekto music shuno."))
    play_music()

def remind_voice(task: str):
    speak(emotion_reply(f"10 minute por tomar kaj: {task} shuru hobe."))

# Study schedule (same as your timetable)
SCHEDULE_TIMES = {
    "Sokal porashuna (6:30–9:00 AM)": "06:30",
    "Dupurer revision (11:00 AM – 1:00 PM)": "11:00",
    "Bikal porashuna (5:00 – 7:00 PM)": "17:00",
    "Rater porashuna (9:30 – 11:00 PM)": "21:30",
}

def schedule_tasks():
    for task, t in SCHEDULE_TIMES.items():
        H, M = map(int, t.split(":"))
        total = H*60 + M
        m1 = f"{(total-11)//60:02d}:{(total-11)%60:02d}"
        m2 = f"{(total-10)//60:02d}:{(total-10)%60:02d}"
        schedule.every().day.at(m1).do(remind_music, task)
        schedule.every().day.at(m2).do(remind_voice, task)

def speak_schedule():
    if LANG_MODE == "bengali":
        speak("Ajker routine holo:")
    else:
        speak("Your study schedule for today is:")
    for task, t in SCHEDULE_TIMES.items():
        speak(f"{task}, start time {t}.")

# -------------------------
# Progress log & tasks
# -------------------------

def add_progress(text: str):
    with open(PROGRESS_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now()} — {text}\n")

def show_progress():
    if not os.path.exists(PROGRESS_FILE):
        speak("Kono progress record nei ekhono.")
        return
    with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()[-5:]  # last 5
    if LANG_MODE == "bengali":
        speak("Shesh kichu progress holo:")
    else:
        speak("Your recent progress:")
    for line in lines:
        speak(line.strip())

def clear_progress():
    if os.path.exists(PROGRESS_FILE):
        open(PROGRESS_FILE, "w", encoding="utf-8").close()
    speak("Shob progress clear kore deya holo.")

def add_task(text: str):
    with open(TASK_FILE, "a", encoding="utf-8") as f:
        f.write(text.strip() + "\n")
    speak("Task list e add hoye geche.")

def list_tasks():
    if not os.path.exists(TASK_FILE):
        speak("Task list khali ache.")
        return
    with open(TASK_FILE, "r", encoding="utf-8") as f:
        tasks = [t.strip() for t in f.readlines() if t.strip()]
    if not tasks:
        speak("Task list khali ache.")
        return
    if LANG_MODE == "bengali":
        speak("Tomar tasks gulo holo:")
    else:
        speak("Your current tasks are:")
    for i, t in enumerate(tasks, 1):
        speak(f"{i}. {t}")

def clear_tasks():
    if os.path.exists(TASK_FILE):
        open(TASK_FILE, "w", encoding="utf-8").close()
    speak("Shob tasks clear kore deya holo.")

# -------------------------
# Focus / Pomodoro session
# -------------------------

def focus_session():
    if LANG_MODE == "bengali":
        speak("Pochish minute er focus session start holo. Phone theke dure thako.")
    else:
        speak("Starting a twenty five minute focus session. Stay away from your phone.")
    # Non-blocking: schedule reminder 25 minutes later
    schedule.every(25).minutes.do(end_focus_session).tag("focus_session")

def end_focus_session():
    # Clear this job so it doesn't repeat
    schedule.clear("focus_session")
    if LANG_MODE == "bengali":
        speak("Focus session sesh. Choto ekta break nao.")
    else:
        speak("Focus session finished. Take a short break.")

# -------------------------
# Wake-word via simple detection
# -------------------------

def wait_wake():
    greet_time_based()
    if LANG_MODE == "bengali":
        speak("Monika ready. Bolo 'Monika' jodi amake dakte chao.")
    else:
        speak("Monika is ready. Say 'Monika' to wake me up.")
    while True:
        schedule.run_pending()
        text = listen_auto()
        if WAKE_WORD in text:
            if LANG_MODE == "bengali":
                speak("Haan, ami shunchhi. Ki korte chai?")
            else:
                speak("Yes, I'm listening. What do you want me to do?")
            return
        time.sleep(0.1)

# -------------------------
# Help message
# -------------------------

def speak_help():
    if LANG_MODE == "bengali":
        msg = (
            "Ami ki ki korte pari: "
            "tomar routine remind korte pari, progress save korte pari, "
            "motivation dite pari, tasks add and dekhte pari, "
            "focus session start korte pari, time and date bolte pari, "
            "ar tomay bangla ba english e uttor dite pari."
        )
    else:
        msg = (
            "I can: remind your study slots, save your progress, "
            "motivate you, manage a simple task list, "
            "start a focus session, tell you the time and date, "
            "and talk in English or Bengali."
        )
    speak(msg)

# -------------------------
# Command handler
# -------------------------

def handle_command(cmd: str):
    global LANG_MODE
    detect_emotion(cmd)

    if "help" in cmd or "what can you do" in cmd:
        speak_help()
        return

    if "english" in cmd:
        LANG_MODE = "english"
        speak("Okay, I will speak in English now.")
        return

    if "bangla" in cmd or "bengali" in cmd:
        LANG_MODE = "bengali"
        speak("Thik ache, ekhon theke ami banglay kotha bolbo.")
        return

    if "time" in cmd or "shomoy" in cmd:
        tell_time()
        return

    if "date" in cmd or "tarikh" in cmd or "today" in cmd:
        tell_time()
        return

    if "schedule" in cmd or "routine" in cmd:
        speak_schedule()
        return

    if "motivate" in cmd or "inspire" in cmd:
        motivate()
        return

    if "progress" in cmd and ("show" in cmd or "dekhao" in cmd):
        show_progress()
        return

    if "clear progress" in cmd:
        clear_progress()
        return

    if "progress" in cmd or "complete" in cmd:
        if LANG_MODE == "bengali":
            speak("Ki complete korecho? Bolo.")
        else:
            speak("What did you complete? Tell me.")
        done = listen_auto()
        if done:
            detect_emotion(done)
            add_progress(done)
            speak(emotion_reply("Progress save hoye geche."))
        return

    if "add task" in cmd:
        # command like "add task dsa revision"
        task_text = cmd.replace("add task", "").strip()
        if not task_text:
            if LANG_MODE == "bengali":
                speak("Task ta ki? Bolo.")
            else:
                speak("What task should I add?")
            task_text = listen_auto()
        if task_text:
            add_task(task_text)
        return

    if "list tasks" in cmd or "show tasks" in cmd:
        list_tasks()
        return

    if "clear tasks" in cmd:
        clear_tasks()
        return

    if "focus session" in cmd or "focus start" in cmd:
        focus_session()
        return

    if "bye" in cmd or "stop" in cmd or "biday" in cmd:
        if LANG_MODE == "bengali":
            speak("Biday. Jokhon dorkar abar Monika ke dakbe.")
        else:
            speak("Goodbye. Call Monika again when you need me.")
        raise SystemExit

    # Default fallback:
    speak("Ami bujhte parini, abar ekbar bolbe?")

# -------------------------
# Main loop
# -------------------------

def run():
    schedule_tasks()
    speak("Monika assistant start holo.")

    while True:
        schedule.run_pending()
        wait_wake()
        cmd = listen_auto()
        if cmd:
            handle_command(cmd)
        time.sleep(0.2)

if __name__ == "__main__":
    run()
