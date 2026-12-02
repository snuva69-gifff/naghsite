import cv2
import mediapipe as mp
import numpy as np
import random as r
import math
import base64
import threading

from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit

app = Flask(__name__)
app.config["SECRET_KEY"] = "drawing-project"

socketio = SocketIO(
    app,
    async_mode="threading",
    max_http_buffer_size=2000000
)

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils

users = {}
lock = threading.Lock()


def draw_welding(prev_pt, curr_pt, drawing, particles):

    cv2.line(drawing, prev_pt, curr_pt, (250, 0, 0), 7)

    if prev_pt == curr_pt:
        return

    for _ in range(r.randint(8, 15)):

        t = r.random()

        px = int(prev_pt[0] + (curr_pt[0] - prev_pt[0]) * t)
        py = int(prev_pt[1] + (curr_pt[1] - prev_pt[1]) * t)

        speed = r.uniform(0.5, 8)
        angle = r.uniform(0, math.pi * 2)

        particles.append({
            "x": px,
            "y": py,
            "vx": math.cos(angle) * speed,
            "vy": math.sin(angle) * speed,
            "life": r.randint(1, 2),
            "size": 1
        })


def create_user():

    return {
        "hands": mp_hands.Hands(
            max_num_hands=2,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        ),
        "drawing": np.zeros((360, 640, 3), dtype=np.uint8),
        "particles": [],
        "prevx": 0,
        "prevy": 0
    }


@app.route("/")
def home():
    return render_template("index.html")


@socketio.on("connect")
def connected():

    with lock:
        users[request.sid] = create_user()


@socketio.on("disconnect")
def disconnected():

    with lock:
        user = users.pop(request.sid, None)

        if user:
            user["hands"].close()


@socketio.on("clear")
def clear_drawing():

    with lock:
        user = users.get(request.sid)

        if user:
            user["drawing"][:] = 0
            user["particles"].clear()


@socketio.on("frame")
def receive_frame(data):

    with lock:

        user = users.get(request.sid)

        if not user:
            return

        try:

            img_data = base64.b64decode(data.split(",")[1])

            frame = cv2.imdecode(
                np.frombuffer(img_data, np.uint8),
                cv2.IMREAD_COLOR
            )

            if frame is None:
                return

            frame = cv2.resize(frame, (640, 360))

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            result = user["hands"].process(rgb)

            black = np.zeros_like(frame)

            drawing = user["drawing"]
            particles = user["particles"]

            prevx = user["prevx"]
            prevy = user["prevy"]

            if result.multi_hand_landmarks:

                landmark = result.multi_hand_landmarks[0]

                h, w, c = frame.shape

                index = landmark.landmark[8]

                x = int(index.x * w)
                y = int(index.y * h)

                index_up = (
                    landmark.landmark[8].y <
                    landmark.landmark[6].y
                )

                middle_up = (
                    landmark.landmark[12].y <
                    landmark.landmark[10].y
                )

                ring_up = (
                    landmark.landmark[16].y <
                    landmark.landmark[14].y
                )

                pinky_up = (
                    landmark.landmark[20].y <
                    landmark.landmark[18].y
                )

                if index_up and not middle_up and not ring_up and not pinky_up:

                    if prevx == 0 and prevy == 0:
                        prevx, prevy = x, y

                    draw_welding(
                        (prevx, prevy),
                        (x, y),
                        drawing,
                        particles
                    )

                    prevx, prevy = x, y

                else:

                    prevx, prevy = 0, 0

                if (
                    not index_up and
                    not

middle_up and
                    not ring_up and
                    not pinky_up
                ):

                    drawing[:] = 0
                    particles.clear()

                mp_draw.draw_landmarks(
                    black,
                    landmark,
                    mp_hands.HAND_CONNECTIONS
                )

            else:

                prevx, prevy = 0, 0

            for p in particles[:]:

                p["x"] += p["vx"]
                p["y"] += p["vy"]

                p["life"] -= 1

                cv2.circle(
                    drawing,
                    (int(p["x"]), int(p["y"])),
                    p["size"],
                    (0, 255, 0),
                    -1
                )

                if p["life"] <= 0:
                    particles.remove(p)

            user["prevx"] = prevx
            user["prevy"] = prevy

            output = cv2.add(black, drawing)

            success, buffer = cv2.imencode(
                ".jpg",
                output,
                [cv2.IMWRITE_JPEG_QUALITY, 65]
            )

            if success:

                encoded = base64.b64encode(
                    buffer
                ).decode("utf-8")

                emit(
                    "result",
                    "data:image/jpeg;base64," + encoded
                )

        except Exception as e:
            print("Error:", e)


if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=5000,
        debug=False
    )