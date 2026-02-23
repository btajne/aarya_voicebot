#!/usr/bin/env python3
import warnings
warnings.filterwarnings("ignore")

import os
os.environ["OPENCV_FFMPEG_THREAD_COUNT"] = "1"

import sounddevice as sd
import requests
import wave
import tempfile
import time
import threading
import tkinter as tk
from PIL import Image, ImageTk
import cv2
import numpy as np
import subprocess

# ================================
# CONFIG
# ================================
MIC_DEVICE = "hw:2,0"
SAMPLE_RATE = 48000
CHANNELS = 1
RECORD_SECONDS = 4

AI_SERVER_URL = "http://10.125.18.128:8000/ask"

# ================================
# ELEVENLABS CONFIG
# ================================
ELEVEN_API_KEY = os.getenv("ELEVEN_API_KEY")

# 🇮🇳 Indian Female Voice (Voice Lab)
VOICE_ID ="3AMU7jXQuQa3oRvRqUmb"
TTS_MODEL = "eleven_turbo_v2"
TTS_URL = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"

STATE = "IDLE"
reply_text = ""
show_button = True
state_lock = threading.Lock()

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
        self.attributes("-fullscreen", True)
        self.bind("<q>", lambda e: os._exit(0))

        self.w = self.winfo_screenwidth()
        self.h = self.winfo_screenheight()

        self.label = tk.Label(self, bg="black")
        self.label.pack(fill="both", expand=True)

        self.videos = videos
        self.cap = None
        self.current = None
        self.frame_job = None

        self.btn = tk.Button(
            self,
            text="Activate Aarya",
            font=("Arial", 42, "bold"),
            fg="white",
            bg="black",
            bd=0,
            command=self.activate
        )

        self.show("idle")

    def activate(self):
        global STATE, show_button
        self.btn.place_forget()
        with state_lock:
            show_button = False
            STATE = "RECORDING"

    def show(self, state):
        if self.current == state:
            return
        self.current = state

        if self.frame_job:
            self.after_cancel(self.frame_job)
            self.frame_job = None

        if self.cap:
            self.cap.release()

        self.cap = cv2.VideoCapture(self.videos[state])
        self.update_frame()

    def update_frame(self):
        if not self.cap or not self.cap.isOpened():
            return

        ret, frame = self.cap.read()
        if not ret:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            return

        frame = cv2.resize(frame, (self.w, self.h))
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = ImageTk.PhotoImage(Image.fromarray(frame))
        self.label.config(image=img)
        self.label.image = img

        self.frame_job = self.after(33, self.update_frame)

# ================================
# AUDIO + STT
# ================================
def record_audio():
    audio = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16"
    )
    sd.wait()
    return audio.flatten()

def save_wav(audio):
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    with wave.open(f.name, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    return f.name

def transcribe(file):
    try:
        with open(file, "rb") as f:
            r = requests.post(
                STT_URL,
                headers={"xi-api-key": ELEVEN_API_KEY},
                files={"file": f},
                data={"model_id": "scribe_v1", "language_code": "en"},
                timeout=10
            )
        if r.status_code == 200:
            return r.json().get("text", "")
    except Exception as e:
        print("STT error:", e)
    return ""

# ================================
# SERVER
# ================================
def ask_server(text):
    try:
        r = requests.post(AI_SERVER_URL, json={"text": text}, timeout=10)
        return r.json().get("reply", "")
    except:
        return "Sorry, my brain is offline."

# ================================
# ELEVENLABS TTS (INDIAN FEMALE)
# ================================
def speak(text):
    if not text or not ELEVEN_API_KEY:
        return

    payload = {
        "text": text,
        "model_id": TTS_MODEL,
        "voice_settings": {
            "stability": 0.55,
            "similarity_boost": 0.75
        }
    }

    r = requests.post(
        TTS_URL,
        headers={"xi-api-key": ELEVEN_API_KEY},
        json=payload,
        timeout=15
    )

    if r.status_code != 200:
        print("TTS error:", r.text)
        return

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    tmp.write(r.content)
    tmp.close()

    subprocess.run(["play", tmp.name],
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    os.remove(tmp.name)

# ================================
# THREADS
# ================================
def record_thread():
    global reply_text, STATE
    audio = record_audio()
    path = save_wav(audio)
    text = transcribe(path)
    os.remove(path)

    print("USER:", text)
    reply_text = ask_server(text)
    print("BOT :", reply_text)

    with state_lock:
        STATE = "SPEAKING"

def speak_thread():
    global STATE, show_button
    speak(reply_text)
    with state_lock:
        STATE = "IDLE"
        show_button = True

# ================================
# MAIN LOOP
# ================================
def run(app):
    global STATE, show_button
    while True:
        with state_lock:
            s = STATE
            btn = show_button

        if s == "IDLE":
            app.after(0, app.show, "idle")
            if btn:
                app.after(0, app.btn.place, dict(relx=0.5, rely=0.5, anchor="center"))

        elif s == "RECORDING":
            app.after(0, app.show, "listening")
            with state_lock:
                STATE = "BUSY"
            threading.Thread(target=record_thread, daemon=True).start()

        elif s == "SPEAKING":
            app.after(0, app.show, "speaking")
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
    threading.Thread(target=run, args=(app,), daemon=True).start()
    app.mainloop()
