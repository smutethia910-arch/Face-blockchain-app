import os
import base64
import tempfile
import urllib.request
import cv2
import numpy as np
import cloudinary
import cloudinary.api

cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True
)

CLOUDINARY_FOLDER = "smart_door_users"

face_cascade = None
if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data"):
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

def get_first_part(text, sep="."):
    return next(iter(text.rsplit(sep, 1)), "")

def compute_hist_from_image(img):
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    if face_cascade is not None:
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(50, 50))
        if len(faces) > 0:
            x, y, w, h = max(faces, key=lambda f: f.item(2) * f.item(3))
            roi = gray[y:y+h, x:x+w]
        else:
            roi = gray
    else:
        h, w = gray.shape
        roi = gray[int(h*0.15):int(h*0.85), int(w*0.2):int(w*0.8)]

    roi = cv2.resize(roi, (128, 128))
    roi = cv2.equalizeHist(roi)
    hist = cv2.calcHist([roi], [0], None, [64], [0, 256])
    cv2.normalize(hist, hist)
    return hist

def extract_face_hist_from_path(image_path):
    img = cv2.imread(image_path)
    return compute_hist_from_image(img)

def extract_face_hist_from_url(image_url):
    try:
        req = urllib.request.urlopen(image_url, timeout=10)
        arr = np.asarray(bytearray(req.read()), dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        return compute_hist_from_image(img)
    except Exception:
        return None

def find_best_face_match(live_hist):
    best_score = 0.0
    matched_name = None

    response = cloudinary.api.resources(
        type="upload",
        prefix=f"{CLOUDINARY_FOLDER}/",
        max_results=100
    )

    for resource in response.get("resources", []):
        public_id = resource["public_id"]
        image_url = resource["secure_url"]
        filename_only = public_id.split("/")[-1]

        known_hist = extract_face_hist_from_url(image_url)
        if known_hist is not None:
            score = cv2.compareHist(live_hist, known_hist, cv2.HISTCMP_CORREL)
            if score > best_score:
                best_score = score
                matched_name = get_first_part(filename_only, ".").capitalize()

    return matched_name, best_score

def verify_base64_face(image_data, threshold=0.45):
    header, encoded = image_data.split(",", 1)
    image_bytes = base64.b64decode(encoded)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as temp_file:
        temp_file.write(image_bytes)
        temp_image_path = temp_file.name

    try:
        live_hist = extract_face_hist_from_path(temp_image_path)
    finally:
        if os.path.exists(temp_image_path):
            os.remove(temp_image_path)

    if live_hist is None:
        return False, None, 0.0, "Could not read camera frame."

    matched_first_name, best_score = find_best_face_match(live_hist)
    is_match = bool(matched_first_name and best_score >= threshold)
    return is_match, matched_first_name, best_score, None
