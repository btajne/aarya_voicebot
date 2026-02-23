#!/usr/bin/env python3
import warnings
warnings.filterwarnings("ignore")

import sounddevice as sd
import requests
import wave
import tempfile
import os
import time
import subprocess
import threading
import tkinter as tk
from PIL import Image, ImageTk
import cv2
import datetime

# ================================
# CONFIG
# ================================
MIC_DEVICE = "hw:2,0"              # USB mic index
SAMPLE_RATE = 48000
CHANNELS = 1                # 🔴 MUST BE MONO
RECORD_SECONDS = 6

STATE = "IDLE"
reply = ""
state_lock = threading.Lock()

ELEVEN_API_KEY = "sk_527b4e2851fb5e97621d473c099f9f3da5eb062abb18b381"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

# ================================
# SOUNDDEVICE GLOBAL DEFAULTS (IMPORTANT)
# ================================
sd.default.device = MIC_DEVICE
sd.default.samplerate = SAMPLE_RATE
sd.default.channels = CHANNELS
sd.default.dtype = "int16"

# ================================
# VIDEO PLAYER
# ================================
class VideoPlayer(tk.Tk):
    def __init__(self, videos):
        super().__init__()

        self.title("Aarya VoiceBot")
        self.attributes("-fullscreen", True)
        self.configure(bg="black")
        self.bind("<q>", lambda e: os._exit(0))

        self.w = self.winfo_screenwidth()
        self.h = self.winfo_screenheight()

        self.label = tk.Label(self, bg="black")
        self.label.pack(fill="both", expand=True)

        self.videos = videos
        self.cap = None
        self.current_state = None
        self.frame_job = None

        self.btn = tk.Button(
            self,
            text="Activate Aarya",
            font=("Arial", 42, "bold"),
            fg="white",
            bg="black",
            command=self.activate,
            bd=0,
            activeforeground="cyan"
        )
        self.btn.place(relx=0.5, rely=0.5, anchor="center")

        self.show("idle")

    def activate(self):
        global STATE
        with state_lock:
            if STATE == "IDLE":
                STATE = "RECORDING"
        self.btn.place_forget()

    def show_button(self):
        if STATE == "IDLE":
            self.btn.place(relx=0.5, rely=0.5, anchor="center")

    def open_video(self, path):
        if self.cap:
            self.cap.release()

        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            print("❌ Cannot open:", path)
            return False

        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        return True

    def show(self, state):
        if state == self.current_state:
            return

        print("🎬 Switching to:", state)
        self.current_state = state

        if self.frame_job:
            self.after_cancel(self.frame_job)

        if self.open_video(self.videos[state]):
            self.update_frame()

    def update_frame(self):
        ret, frame = self.cap.read()
        if not ret:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = self.cap.read()
            if not ret:
                return

        frame = cv2.resize(frame, (self.w, self.h))
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        img = ImageTk.PhotoImage(Image.fromarray(frame))
        self.label.config(image=img)
        self.label.image = img

        self.frame_job = self.after(33, self.update_frame)

# ================================
# AUDIO RECORDING
# ================================
def record_fixed_time():
    audio = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16"
    )
    sd.wait()   # 🔴 MUST WAIT
    return audio

def write_wav(audio):
    file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    with wave.open(file.name, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    return file.name

# ================================
# SPEECH TO TEXT
# ================================
def transcribe_audio(file):
    try:
        with open(file, "rb") as f:
            r = requests.post(
                STT_URL,
                headers={"xi-api-key": ELEVEN_API_KEY},
                files={"file": f},
                data={"model_id": "scribe_v1", "language_code": "en"},
                timeout=20
            )
        if r.status_code == 200:
            return r.json().get("text", "")
    except Exception as e:
        print("STT error:", e)
    return ""

# ================================
# BRAIN
# ================================
def answer_command(cmd):
    t = (cmd or "").lower()
    now = datetime.datetime.now()

    if "time" in t:
        return now.strftime("The time is %I:%M %p")
    if "date" in t:
        return now.strftime("Today's date is %d %B %Y")
    if "day" in t:
        return now.strftime("Today is %A")
    if "hello" in t or "hi" in t:
        return "Hi, I am Aarya, your receptionist robot. How can I assist you today?"
    if "your name" in t:
        return "My name is Aarya. I am a receptionist robot developed by Ecrux Bot."
    if "company" in t:
        return "Ecrux Bot is a robotics company making educational and industrial robots."

    return "I did not catch that. Please repeat."

# ================================
# TEXT TO SPEECH (OFFLINE & STABLE)
# ================================
def speak_text(text):
    subprocess.run(
        ["espeak-ng", "-s", "150", "-v", "en", text],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

# ================================
# THREAD WORKERS
# ================================
def record_thread():
    global STATE, reply

    audio = record_fixed_time()
    path = write_wav(audio)
    text = transcribe_audio(path)
    os.remove(path)

    reply = answer_command(text)
    print("USER:", text)
    print("BOT:", reply)

    with state_lock:
        STATE = "SPEAKING"

def speak_thread():
    global STATE
    speak_text(reply)
    with state_lock:
        STATE = "IDLE"

# ================================
# MAIN LOOP
# ================================
def run_voice(gui):
    global STATE
    while True:
        with state_lock:
            state = STATE

        if state == "IDLE":
            gui.after(0, gui.show, "idle")
            gui.after(0, gui.show_button)

        elif state == "RECORDING":
            gui.after(0, gui.show, "listening")
            with state_lock:
                STATE = "BUSY"
            threading.Thread(target=record_thread, daemon=True).start()

        elif state == "SPEAKING":
            gui.after(0, gui.show, "speaking")
            with state_lock:
                STATE = "BUSY"
            threading.Thread(target=speak_thread, daemon=True).start()

        time.sleep(0.05)

# ================================
# START
# ================================
if __name__ == "__main__":
    videos = {
        "idle": "aarya_idle.mp4",
        "listening": "aarya_listening.mp4",
        "speaking": "aarya_speaking.mp4"
    }

    app = VideoPlayer(videos)
    threading.Thread(target=run_voice, args=(app,), daemon=True).start()
    app.mainloop()

