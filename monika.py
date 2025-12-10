"""
================================================================================
MONIKA - AI Voice Assistant (gTTS Version)
================================================================================

A fully working Python voice assistant with wake-word detection, bilingual
support (English & Bengali), and various productivity features.

Uses gTTS (Google Text-to-Speech) for voice output - simple and reliable.

================================================================================
DEPENDENCIES (Install via pip)
================================================================================
pip install sounddevice vosk playsound==1.2.2 gtts langdetect schedule

Note: playsound 1.2.2 is recommended for stability on Windows.

================================================================================
MODEL DOWNLOAD INSTRUCTIONS
================================================================================
1. Download the Vosk model from:
   https://alphacephei.com/vosk/models
   
   Recommended: vosk-model-small-en-us-0.15 (for English)
   Direct link: https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
   
2. Extract the model folder to:
   model/vosk-model-small-en-us-0.15/
   
   Your folder structure should look like:
   model/
   └── vosk-model-small-en-us-0.15/
       ├── am/
       ├── conf/
       ├── graph/
       ├── ivector/
       └── README

================================================================================
HOW TO RUN
================================================================================
python monika.py

- Say "Monika" to wake up the assistant
- Then give your command
- Say "bye" or "stop" to exit

================================================================================
FEATURES
================================================================================
- Wake word detection ("Monika")
- Bilingual: English & Bengali (auto-detect or manual switch)
- gTTS voice synthesis (English & Bengali)
- Study schedule reminders (6:30 AM, 11:00 AM, 5:00 PM, 9:30 PM)
- Progress tracking (save/show/clear)
- Task management (add/list/clear tasks)
- Pomodoro focus sessions (25 minutes)
- Time and date
- Motivation quotes
- Emotion detection and empathetic responses

================================================================================
"""

import os
import sys
import time
import queue
import json
import random
import tempfile
import re
from datetime import datetime

# Third-party imports
import sounddevice as sd
from gtts import gTTS
from playsound import playsound
from langdetect import detect
import schedule
from vosk import Model, KaldiRecognizer


# ============================================================================
# CONFIGURATION
# ============================================================================

WAKE_WORD = "monika"
# Accept close variants so Vosk "monica" or "moni ka" still wake her up
WAKE_WORD_VARIANTS = ["monika", "monica", "moni ka", "moni", "monikaaa"]
MUSIC_FILE = "music.m4a"  # Optional: place a music file here for reminders
LANG_MODE = "english"     # Default language: "english" or "bengali"
EMOTION = "neutral"       # Current detected emotion

# File paths for data storage
PROGRESS_FILE = "daily_progress.txt"
TASK_FILE = "tasks.txt"
VOICE_FILE = "voice.mp3"  # TTS output file
NOTES_FILE = "notes.txt"

# Vosk model path
MODEL_PATH = "model/vosk-model-small-en-us-0.15"

# Bengali pronunciation helpers (transliteration to clearer Bangla script/words)
BN_REPLACEMENTS = {
    "monika": "মোনিকা",
    "bangla": "বাংলা",
    "bengali": "বাংলা",
    "porashuna": "পড়াশুনা",
    "somoy": "সময়",
    "tarikh": "তারিখ",
    "shomoy": "সময়",
    "ruti": "রুটি",
    "pani": "পানি",
    "biday": "বিদায়",
    "motivation": "মোটিভেশন",
    "focus": "ফোকাস",
    "session": "সেশন",
    "break": "ব্রেক",
    "timer": "টাইমার",
    "reminder": "রিমাইন্ডার",
    "note": "নোট",
    "task": "টাস্ক",
    "progress": "প্রগ্রেস",
}

BN_DIGITS = {
    "0": "শূন্য",
    "1": "এক",
    "2": "দুই",
    "3": "তিন",
    "4": "চার",
    "5": "পাঁচ",
    "6": "ছয়",
    "7": "সাত",
    "8": "আট",
    "9": "নয়",
}


# ============================================================================
# TEXT-TO-SPEECH (gTTS)
# ============================================================================

def speak(text: str):
    """
    Speak the given text using gTTS.
    Uses English or Bengali based on LANG_MODE.
    """
    global LANG_MODE
    
    # Select language code and TLD to get clearer regional accent (IN for Bengali)
    lang_code = "en" if LANG_MODE == "english" else "bn"
    tld = "com" if LANG_MODE == "english" else "co.in"

    # Improve Bengali pronunciation when text is in Latin script
    if LANG_MODE == "bengali":
        t_norm = text
        for k, v in BN_REPLACEMENTS.items():
            t_norm = re.sub(rf"\b{k}\b", v, t_norm, flags=re.IGNORECASE)
        # Replace digits with Bengali words for clearer reading
        for d, w in BN_DIGITS.items():
            t_norm = t_norm.replace(d, w)
        text = t_norm
    
    print(f"Monika ({LANG_MODE}): {text}")
    tmp_file = None
    
    try:
        # Use a temp file to avoid permission/lock issues on Windows
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as tmp:
            tmp_file = tmp.name

        # Generate speech
        tts = gTTS(text=text, lang=lang_code, tld=tld, slow=False)
        tts.save(tmp_file)
        
        # Play the audio
        playsound(tmp_file)
        
    except Exception as e:
        print(f"[TTS Error] {e}")
    finally:
        if tmp_file and os.path.exists(tmp_file):
            try:
                os.remove(tmp_file)
            except OSError:
                # If cleanup fails, just log and continue
                print(f"[TTS Cleanup Warning] Could not delete temp file: {tmp_file}")


# ============================================================================
# VOSK SPEECH RECOGNITION SETUP
# ============================================================================

# Check if model exists
if not os.path.exists(MODEL_PATH):
    print("=" * 60)
    print("[ERROR] Vosk model not found!")
    print(f"Expected path: {MODEL_PATH}")
    print("")
    print("Please download the model from:")
    print("https://alphacephei.com/vosk/models")
    print("")
    print("Extract to: model/vosk-model-small-en-us-0.15/")
    print("=" * 60)
    sys.exit(1)

# Initialize Vosk model and recognizer
print("[INFO] Loading Vosk model...")
model = Model(MODEL_PATH)
recognizer = KaldiRecognizer(model, 16000)
print("[INFO] Vosk model loaded successfully!")

# Audio queue for microphone input
audio_queue = queue.Queue()


def audio_callback(indata, frames, time_info, status):
    """Callback function for sounddevice to capture audio."""
    if status:
        print(f"[Audio Status] {status}")
    audio_queue.put(bytes(indata))


def listen_from_mic(timeout: float = 5.0) -> str:
    """
    Listen from microphone using sounddevice and return recognized text.
    
    Args:
        timeout: Maximum seconds to listen for speech
        
    Returns:
        Recognized text string
    """
    global recognizer
    
    recognizer.Reset()
    result = ""
    
    # Clear any old audio data
    while not audio_queue.empty():
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            break
    
    try:
        with sd.RawInputStream(
            samplerate=16000,
            blocksize=8000,
            dtype="int16",
            channels=1,
            callback=audio_callback,
        ):
            start_time = time.time()
            
            while True:
                try:
                    data = audio_queue.get(timeout=0.5)
                except queue.Empty:
                    if timeout and (time.time() - start_time) > timeout:
                        break
                    continue
                
                if recognizer.AcceptWaveform(data):
                    res = json.loads(recognizer.Result())
                    if res.get("text"):
                        result = res["text"]
                        break
                
                # Check timeout
                if timeout and (time.time() - start_time) > timeout:
                    # Get partial result
                    partial = json.loads(recognizer.FinalResult())
                    if partial.get("text"):
                        result = partial["text"]
                    break
                    
    except Exception as e:
        print(f"[Mic Error] {e}")
    
    return result.strip()


def listen_auto() -> str:
    """
    Listen from microphone and auto-detect language (English/Bengali).
    Updates LANG_MODE based on detected language.
    
    Returns:
        Recognized text in lowercase
    """
    global LANG_MODE
    
    text = listen_from_mic(timeout=5.0)
    print(f"You: {text}")
    
    if not text:
        return ""
    
    # Try to detect language
    try:
        detected_lang = detect(text)
        if detected_lang.startswith("bn"):
            LANG_MODE = "bengali"
        else:
            LANG_MODE = "english"
    except Exception:
        # Keep current language mode if detection fails
        pass
    
    return text.lower()


# ============================================================================
# EMOTION DETECTION
# ============================================================================

SAD_WORDS = [
    "tired", "sad", "boring", "confused", "pressure", "stress",
    "chinta", "kharap", "lonely", "upset", "anxious", "worried",
    "frustrated", "depressed", "exhausted", "overwhelmed"
]

HAPPY_WORDS = [
    "happy", "good", "great", "awesome", "majja", "bhalo",
    "excited", "proud", "wonderful", "fantastic", "amazing",
    "excellent", "perfect", "joy"
]


def detect_emotion(text: str):
    """Detect emotion from user's text and update global EMOTION."""
    global EMOTION
    
    t = text.lower()
    
    if any(word in t for word in SAD_WORDS):
        EMOTION = "sad"
    elif any(word in t for word in HAPPY_WORDS):
        EMOTION = "happy"
    else:
        EMOTION = "neutral"


def emotion_reply(msg: str) -> str:
    """Add empathetic response based on detected emotion."""
    if EMOTION == "sad":
        if LANG_MODE == "bengali":
            return msg + " Chinta korona, ami achhi tomar sathe. Dheere dheere sob thik hoye jabe."
        else:
            return msg + " Don't worry, I'm here with you. Things will get better."
    
    if EMOTION == "happy":
        if LANG_MODE == "bengali":
            return msg + " Wah! Eibhabei energy maintain koro!"
        else:
            return msg + " Great! Keep up this amazing energy!"
    
    return msg


# ============================================================================
# GREETINGS, TIME & DATE
# ============================================================================

def greet_time_based():
    """Give a time-appropriate greeting."""
    hour = datetime.now().hour
    
    if hour < 5:
        en_msg = "You should be sleeping now. Take rest."
        bn_msg = "Ekhon ghumer somoy, valo kore ghumao."
    elif hour < 12:
        en_msg = "Good morning! Let's make today productive."
        bn_msg = "Shubho shokal! Aaj bhalo kore porashuna korbo."
    elif hour < 17:
        en_msg = "Good afternoon! Keep up the good work."
        bn_msg = "Shubho dupur! Porashuna cholte thakuk."
    elif hour < 21:
        en_msg = "Good evening! Don't forget your study session."
        bn_msg = "Shubho sandhya! Porashuna bhulbena."
    else:
        en_msg = "Good night! Time for your night study session."
        bn_msg = "Shubho ratri! Rater porashuna shuru koro."
    
    speak(bn_msg if LANG_MODE == "bengali" else en_msg)


def tell_time():
    """Tell the current time and date."""
    now = datetime.now()
    time_str = now.strftime("%I:%M %p")
    date_str = now.strftime("%d %B %Y")
    
    if LANG_MODE == "bengali":
        speak(f"Ekhon shomoy {time_str}. Aajker tarikh {date_str}.")
    else:
        speak(f"The time is {time_str}, and today's date is {date_str}.")


# ============================================================================
# MOTIVATION SYSTEM
# ============================================================================

MOTIVATION_LINES_EN = [
    "Small consistent steps beat big random efforts.",
    "You are not late. You are right on time for your own journey.",
    "Focus for just the next twenty five minutes. Nothing else matters.",
    "Your future self will thank you for what you are doing now.",
    "Every expert was once a beginner. Keep going!",
    "Progress, not perfection. Just keep moving forward.",
    "You've overcome challenges before, and you will again.",
    "The only way to do great work is to love what you do.",
    "Believe in yourself. You are capable of amazing things.",
    "Success is the sum of small efforts repeated day after day.",
]

MOTIVATION_LINES_BN = [
    "Chhoto chhoto step e boro success ashe.",
    "Tumi ekdomo late na, tomar journey tomar nijer time e choltese.",
    "Ekhon sudhu agami poychollish minute e focus koro.",
    "Tomar future self aajker porashunar jonno tomake dhonnobaad dibe.",
    "Prottek expert ekbar beginner chhilo. Themo na!",
    "Perfection na, progress chai. Shudhu egiye cholo.",
    "Tumi age o challenge face korecho, abar o parbe.",
    "Nijer upor bishwas rakho. Tumi onek kichu korte parbe.",
    "Success holo chhoto chhoto effort er sum, protidin.",
    "Je kore, sei pare. Tumi o parbe!",
]


def motivate():
    """Give a motivational quote in the current language."""
    if LANG_MODE == "bengali":
        line = random.choice(MOTIVATION_LINES_BN)
    else:
        line = random.choice(MOTIVATION_LINES_EN)
    
    speak(emotion_reply(line))


# ============================================================================
# FUN EXTRAS
# ============================================================================

JOKES_EN = [
    "Why did the computer study so much? It wanted more cache!",
    "I told my laptop we should go on a break, it said: give me a reboot instead.",
    "Why was the math book sad? Too many problems.",
    "Focus is like Wi-Fi: stronger the closer you are to your goals.",
]

JOKES_BN = [
    "Computer eto porashuna kore keno? Cache barate chai!",
    "Laptop ke bollam break chai, shey bolllo reboot diye nei!",
    "Math boi keno sad? Prochur problem!",
    "Focus holo Wi-Fi moto, goal er kache holei strong hoy.",
]


def tell_joke():
    """Tell a short joke in the current language."""
    if LANG_MODE == "bengali":
        speak(random.choice(JOKES_BN))
    else:
        speak(random.choice(JOKES_EN))


# ============================================================================
# REMINDER & SCHEDULE SYSTEM
# ============================================================================

# Study schedule (8+8+8 routine)
SCHEDULE_TIMES = {
    "Morning Study (6:30 AM - 9:00 AM)": "06:30",
    "Midday Revision (11:00 AM - 1:00 PM)": "11:00",
    "Evening Study (5:00 PM - 7:00 PM)": "17:00",
    "Night Study (9:30 PM - 11:00 PM)": "21:30",
}

# Bengali versions of schedule
SCHEDULE_TIMES_BN = {
    "Sokal porashuna (6:30 - 9:00 AM)": "06:30",
    "Dupurer revision (11:00 AM - 1:00 PM)": "11:00",
    "Bikal porashuna (5:00 - 7:00 PM)": "17:00",
    "Rater porashuna (9:30 - 11:00 PM)": "21:30",
}


def play_music():
    """Play the music file if it exists."""
    if os.path.exists(MUSIC_FILE):
        try:
            playsound(MUSIC_FILE)
        except Exception as e:
            print(f"[Music Error] {e}")
    else:
        if LANG_MODE == "bengali":
            speak("Music file paowa jacche na.")
        else:
            speak("Music file not found.")


def remind_music(task: str):
    """Play music reminder 1 minute before study slot."""
    if LANG_MODE == "bengali":
        speak(f"Tomar kaj shuru hote jachhe: {task}. Music shono.")
    else:
        speak(f"Your study session is about to start: {task}. Here's some music.")
    play_music()


def remind_voice(task: str):
    """Voice reminder 10 minutes before study slot."""
    if LANG_MODE == "bengali":
        speak(emotion_reply(f"Dosh minute por tomar kaj shuru hobe: {task}. Tairi hao."))
    else:
        speak(emotion_reply(f"In ten minutes, your study session begins: {task}. Get ready!"))


def schedule_tasks():
    """Set up scheduled reminders for all study slots."""
    for task, time_str in SCHEDULE_TIMES.items():
        hour, minute = map(int, time_str.split(":"))
        total_minutes = hour * 60 + minute
        
        # Music reminder 1 minute before
        music_minutes = total_minutes - 1
        music_time = f"{music_minutes // 60:02d}:{music_minutes % 60:02d}"
        
        # Voice reminder 10 minutes before
        voice_minutes = total_minutes - 10
        voice_time = f"{voice_minutes // 60:02d}:{voice_minutes % 60:02d}"
        
        schedule.every().day.at(music_time).do(remind_music, task)
        schedule.every().day.at(voice_time).do(remind_voice, task)
    
    print("[INFO] Study reminders scheduled.")


def speak_schedule():
    """Speak the full study schedule."""
    if LANG_MODE == "bengali":
        speak("Ajker routine holo:")
        schedule_to_use = SCHEDULE_TIMES_BN
    else:
        speak("Your study schedule for today is:")
        schedule_to_use = SCHEDULE_TIMES
    
    for task, time_str in schedule_to_use.items():
        speak(f"{task}, start time {time_str}.")


# ============================================================================
# PROGRESS TRACKING
# ============================================================================

def add_progress(text: str):
    """Save progress entry with timestamp."""
    with open(PROGRESS_FILE, "a", encoding="utf-8") as f:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f.write(f"{timestamp} — {text}\n")
    
    if LANG_MODE == "bengali":
        speak("Progress save hoye geche.")
    else:
        speak("Progress saved successfully.")


def show_progress():
    """Show the last 5 progress entries."""
    if not os.path.exists(PROGRESS_FILE):
        if LANG_MODE == "bengali":
            speak("Kono progress record nei ekhono.")
        else:
            speak("No progress records found yet.")
        return
    
    with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()
    
    if not lines:
        if LANG_MODE == "bengali":
            speak("Progress file khali ache.")
        else:
            speak("Progress file is empty.")
        return
    
    # Get last 5 entries
    recent = lines[-5:]
    
    if LANG_MODE == "bengali":
        speak("Shesh kichu progress holo:")
    else:
        speak("Your recent progress:")
    
    for line in recent:
        speak(line.strip())


def clear_progress():
    """Clear all progress entries."""
    if os.path.exists(PROGRESS_FILE):
        open(PROGRESS_FILE, "w", encoding="utf-8").close()
    
    if LANG_MODE == "bengali":
        speak("Shob progress clear kore deya holo.")
    else:
        speak("All progress has been cleared.")


# ============================================================================
# TASK MANAGEMENT
# ============================================================================

def add_task(text: str):
    """Add a task to the task list."""
    with open(TASK_FILE, "a", encoding="utf-8") as f:
        f.write(text.strip() + "\n")
    
    if LANG_MODE == "bengali":
        speak("Task list e add hoye geche.")
    else:
        speak("Task has been added to your list.")


def list_tasks():
    """List all current tasks."""
    if not os.path.exists(TASK_FILE):
        if LANG_MODE == "bengali":
            speak("Task list khali ache.")
        else:
            speak("Your task list is empty.")
        return
    
    with open(TASK_FILE, "r", encoding="utf-8") as f:
        tasks = [t.strip() for t in f.readlines() if t.strip()]
    
    if not tasks:
        if LANG_MODE == "bengali":
            speak("Task list khali ache.")
        else:
            speak("Your task list is empty.")
        return
    
    if LANG_MODE == "bengali":
        speak("Tomar tasks gulo holo:")
    else:
        speak("Your current tasks are:")
    
    for i, task in enumerate(tasks, 1):
        speak(f"{i}. {task}")


def clear_tasks():
    """Clear all tasks."""
    if os.path.exists(TASK_FILE):
        open(TASK_FILE, "w", encoding="utf-8").close()
    
    if LANG_MODE == "bengali":
        speak("Shob tasks clear kore deya holo.")
    else:
        speak("All tasks have been cleared.")


# ============================================================================
# NOTES & QUICK REMINDERS
# ============================================================================

def add_note(text: str):
    """Save a quick note."""
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f.write(f"{timestamp} — {text}\n")
    if LANG_MODE == "bengali":
        speak("Note save hoye geche.")
    else:
        speak("Note saved.")


def list_notes():
    """List the last 5 notes."""
    if not os.path.exists(NOTES_FILE):
        if LANG_MODE == "bengali":
            speak("Kono note nei ekhono.")
        else:
            speak("No notes yet.")
        return
    with open(NOTES_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()
    if not lines:
        if LANG_MODE == "bengali":
            speak("Note file khali ache.")
        else:
            speak("Note file is empty.")
        return
    recent = lines[-5:]
    if LANG_MODE == "bengali":
        speak("Shesh kichu note holo:")
    else:
        speak("Your recent notes:")
    for line in recent:
        speak(line.strip())


def clear_notes():
    """Clear all notes."""
    if os.path.exists(NOTES_FILE):
        open(NOTES_FILE, "w", encoding="utf-8").close()
    if LANG_MODE == "bengali":
        speak("Shob note clear kore deya holo.")
    else:
        speak("All notes cleared.")


def extract_minutes(text: str) -> int:
    """Extract first integer in text to use as minutes; returns -1 if none."""
    match = re.search(r"(\d+)", text)
    if match:
        return int(match.group(1))
    return -1


def start_timer(minutes: int):
    """Start a one-time countdown timer in minutes."""
    if minutes <= 0:
        if LANG_MODE == "bengali":
            speak("Timer er jonno ekta shobcheye kom ekti minute lagbe.")
        else:
            speak("Please provide at least one minute for the timer.")
        return
    tag = f"timer_{int(time.time())}"

    def timer_done():
        schedule.clear(tag)
        if LANG_MODE == "bengali":
            speak("Timer shesh! Kaj suru koro ba break niye nao.")
        else:
            speak("Timer finished! Let's move to your next task or take a break.")

    schedule.every(minutes).minutes.do(timer_done).tag(tag)
    if LANG_MODE == "bengali":
        speak(f"{minutes} minute er timer start kora holo.")
    else:
        speak(f"Started a {minutes} minute timer.")


def set_custom_reminder(time_str: str, message: str):
    """Schedule a daily custom reminder at HH:MM."""
    try:
        datetime.strptime(time_str, "%H:%M")
    except ValueError:
        if LANG_MODE == "bengali":
            speak("Time format thik na. HH:MM 24-ghonta format e bolo.")
        else:
            speak("Invalid time. Say it like 14:30 in 24-hour format.")
        return

    def remind_once():
        if LANG_MODE == "bengali":
            speak(emotion_reply(f"Smriti: {message}"))
        else:
            speak(emotion_reply(f"Reminder: {message}"))

    schedule.every().day.at(time_str).do(remind_once).tag("custom_reminder")
    if LANG_MODE == "bengali":
        speak(f"Reminder set holo {time_str} e: {message}")
    else:
        speak(f"Reminder set for {time_str}: {message}")


def clear_custom_reminders():
    """Clear all custom reminders."""
    schedule.clear("custom_reminder")
    if LANG_MODE == "bengali":
        speak("Shob custom reminder clear kore deya holo.")
    else:
        speak("All custom reminders cleared.")


# ============================================================================
# POMODORO FOCUS SESSION
# ============================================================================

focus_session_active = False
focus_session_end_time = None


def start_focus_session():
    """Start a 25-minute Pomodoro focus session."""
    global focus_session_active, focus_session_end_time
    
    focus_session_active = True
    focus_session_end_time = time.time() + (25 * 60)  # 25 minutes
    
    if LANG_MODE == "bengali":
        speak("Pochish minute er focus session shuru holo. Phone theke dure thako. Concentrate koro.")
    else:
        speak("Starting a twenty five minute focus session. Stay away from your phone. Concentrate!")


def check_focus_session():
    """Check if focus session has ended and notify user."""
    global focus_session_active, focus_session_end_time
    
    if focus_session_active and focus_session_end_time:
        if time.time() >= focus_session_end_time:
            focus_session_active = False
            focus_session_end_time = None
            
            if LANG_MODE == "bengali":
                speak("Focus session sesh! Bhalo koreche! Chhoto ekta break nao, pani khao.")
            else:
                speak("Focus session finished! Well done! Take a short break and drink some water.")


# ============================================================================
# HELP MESSAGE
# ============================================================================

def speak_help():
    """Speak the list of available commands."""
    if LANG_MODE == "bengali":
        msg = (
            "Ami ki ki korte pari: "
            "tomar routine remind korte pari, "
            "progress save korte pari, "
            "motivation dite pari, "
            "tasks add ar dekhte pari, notes save korte pari, "
            "focus session start korte pari, timer set korte pari, "
            "custom reminder set korte pari, time ar date bolte pari, "
            "ar tomay bangla ba english e uttor dite pari. "
            "Help er jonno 'help' bolo."
        )
    else:
        msg = (
            "Here's what I can do: "
            "Remind you about your study schedule, "
            "Save and show your progress, "
            "Give you motivation, "
            "Manage your task list and notes, "
            "Start a focus session or a timer, "
            "Set custom reminders, "
            "Tell you the time and date, "
            "And I can speak in English or Bengali. "
            "Say 'help' anytime for this list."
        )
    speak(msg)


# ============================================================================
# WAKE WORD DETECTION
# ============================================================================

def wait_for_wake_word():
    """
    Continuously listen for the wake word "Monika".
    Returns when wake word is detected.
    """
    while True:
        # Run scheduled tasks
        schedule.run_pending()
        
        # Check focus session
        check_focus_session()
        
        # Listen for audio
        text = listen_from_mic(timeout=3.0)
        
        if text:
            text_lower = text.lower()
            print(f"[Passive] Heard: {text_lower}")
            
            # Wake on any close variant
            if any(w in text_lower for w in WAKE_WORD_VARIANTS):
                if LANG_MODE == "bengali":
                    speak("Ha, bolo. Ki dorkar?")
                else:
                    speak("Yes, I'm listening. How can I help?")
                return
        
        # Small delay to prevent CPU overuse
        time.sleep(0.1)


# ============================================================================
# COMMAND HANDLER
# ============================================================================

def handle_command(cmd: str):
    """Process and execute user commands."""
    global LANG_MODE
    
    # Detect emotion from command
    detect_emotion(cmd)
    
    # ---- HELP ----
    if "help" in cmd or "what can you do" in cmd or "ki korte paro" in cmd:
        speak_help()
        return
    
    # ---- LANGUAGE SWITCH ----
    if "english" in cmd and ("speak" in cmd or "switch" in cmd or "change" in cmd):
        LANG_MODE = "english"
        speak("Okay, I will speak in English now.")
        return

    if "bangla" in cmd or "bengali" in cmd:
        if "speak" in cmd or "bolo" in cmd or "kotha" in cmd or "switch" in cmd:
            LANG_MODE = "bengali"
            speak("ঠিক আছে, এখন থেকে আমি বাংলায় কথা বলবো.")
            return
    
    # ---- TIME & DATE ----
    if "time" in cmd or "shomoy" in cmd:
        tell_time()
        return
    
    if "date" in cmd or "tarikh" in cmd or "today" in cmd:
        tell_time()
        return
    
    # ---- SCHEDULE ----
    if "schedule" in cmd or "routine" in cmd:
        speak_schedule()
        return
    
    # ---- MOTIVATION ----
    if "motivate" in cmd or "inspire" in cmd or "motivation" in cmd:
        motivate()
        return

    # ---- JOKES ----
    if "joke" in cmd or "haso" in cmd:
        tell_joke()
        return
    
    # Also motivate if user sounds sad
    if EMOTION == "sad":
        motivate()
    
    # ---- PROGRESS ----
    if "show progress" in cmd or "dekhao progress" in cmd or "progress dekhao" in cmd:
        show_progress()
        return
    
    if "clear progress" in cmd:
        clear_progress()
        return
    
    if "save progress" in cmd or "progress save" in cmd or "progress" in cmd or "complete" in cmd:
        if LANG_MODE == "bengali":
            speak("Ki complete korecho? Bolo.")
        else:
            speak("What did you complete? Tell me.")
        
        done = listen_auto()
        if done:
            detect_emotion(done)
            add_progress(done)
            speak(emotion_reply("Saved!"))
        return
    
    # ---- TASKS ----
    if "add task" in cmd:
        # Extract task from command
        task_text = cmd.replace("add task", "").strip()
        
        if not task_text:
            if LANG_MODE == "bengali":
                speak("Ki task add korte chao? Bolo.")
            else:
                speak("What task do you want to add?")
            task_text = listen_auto()
        
        if task_text:
            add_task(task_text)
        return
    
    if "list task" in cmd or "show task" in cmd or "tasks" in cmd:
        list_tasks()
        return
    
    if "clear task" in cmd:
        clear_tasks()
        return

    # ---- NOTES ----
    if "add note" in cmd or "save note" in cmd:
        note_text = cmd.replace("add note", "").replace("save note", "").strip()
        if not note_text:
            if LANG_MODE == "bengali":
                speak("Ki note rakhbo? Bolo.")
            else:
                speak("What note should I save?")
            note_text = listen_auto()
        if note_text:
            add_note(note_text)
        return

    if "show notes" in cmd or "list notes" in cmd or "notes" in cmd:
        list_notes()
        return

    if "clear notes" in cmd:
        clear_notes()
        return

    # ---- TIMER ----
    if "timer" in cmd:
        minutes = extract_minutes(cmd)
        if minutes <= 0:
            if LANG_MODE == "bengali":
                speak("Koto minute er timer? Number bolo.")
            else:
                speak("How many minutes should I set the timer for?")
            reply = listen_auto()
            minutes = extract_minutes(reply)
        if minutes > 0:
            start_timer(minutes)
        return

    # ---- CUSTOM REMINDER ----
    if "set reminder" in cmd:
        if LANG_MODE == "bengali":
            speak("Kokhon remind korbo? HH:MM 24-ghonta format e bolo.")
        else:
            speak("When should I remind you? Say time like 14:30 in 24-hour format.")
        time_answer = listen_auto()
        if LANG_MODE == "bengali":
            speak("Ki smriti dorkar? Bolo.")
        else:
            speak("What should I remind you about?")
        message_answer = listen_auto()
        if time_answer and message_answer:
            set_custom_reminder(time_answer, message_answer)
        return

    if "clear reminder" in cmd or "clear reminders" in cmd:
        clear_custom_reminders()
        return

    # ---- FOCUS SESSION ----
    if "focus" in cmd or "pomodoro" in cmd:
        if "start" in cmd or "session" in cmd or "shuru" in cmd:
            start_focus_session()
            return
    
    # ---- GREETING ----
    if "hello" in cmd or "hi" in cmd or "hey" in cmd or "namaste" in cmd:
        greet_time_based()
        return
    
    # ---- EXIT ----
    if "bye" in cmd or "stop" in cmd or "biday" in cmd or "exit" in cmd or "quit" in cmd:
        if LANG_MODE == "bengali":
            speak("Biday! Jokhon dorkar abar Monika ke dakbe. Bhalo theko!")
        else:
            speak("Goodbye! Call Monika again when you need me. Take care!")
        sys.exit(0)
    
    # ---- DEFAULT FALLBACK ----
    if LANG_MODE == "bengali":
        speak("Ami thik bujhte parlam na. Abar ekbar bolbe please?")
    else:
        speak("I didn't quite understand that. Could you please repeat?")


# ============================================================================
# MAIN LOOP
# ============================================================================

def run():
    """Main function to run the Monika voice assistant."""
    
    print("=" * 60)
    print("  MONIKA - AI Voice Assistant (gTTS Version)")
    print("=" * 60)
    print("")
    
    # Set up scheduled reminders
    schedule_tasks()
    
    # Initial greeting
    speak("Monika assistant ready!")
    greet_time_based()
    
    if LANG_MODE == "bengali":
        speak("Monika ready ache. 'Monika' bolo amake jodi dakte chao.")
    else:
        speak("Monika is ready. Say 'Monika' to wake me up anytime.")
    
    print("")
    print("[INFO] Listening for wake word 'Monika'...")
    print("[INFO] Say 'bye' or 'stop' to exit.")
    print("")
    
    # Main loop
    while True:
        try:
            # Wait for wake word
            wait_for_wake_word()

            # Stay in active mode until user says stop/bye (which exits)
            while True:
                print("[INFO] Listening for command...")
                cmd = listen_auto()

                if cmd:
                    handle_command(cmd)  # stop/bye inside will exit
                else:
                    if LANG_MODE == "bengali":
                        speak("Kichhu shunlam na. Abar bolo.")
                    else:
                        speak("I didn't hear anything. Please try again.")

                # Small pause to avoid tight loop
                time.sleep(0.1)

        except KeyboardInterrupt:
            print("\n[INFO] Interrupted by user.")
            if LANG_MODE == "bengali":
                speak("Biday!")
            else:
                speak("Goodbye!")
            break

        except SystemExit:
            # handle_command triggers exit; break outer loop
            break

        except Exception as e:
            print(f"[ERROR] {e}")
            time.sleep(1)
    
    print("[INFO] Monika assistant stopped.")


# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    run()
