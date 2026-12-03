"""English (source) → Thai (target). Everything core needs to know about English lives here."""
import re

CODE = "en"
LANG_NAME_TH = "ภาษาอังกฤษ"
PHRASE_SIZE = (2, 6)
PHRASE_UNIT_TH = "คำ"
EXAMPLE_FIELD = "example_en"
LIMITS = {"phrase_line_chars": 14}
_STOP = {"a", "an", "the", "i", "you", "it", "to", "and", "of", "is", "so", "in", "on", "me", "my", "for", "be"}


def norm(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower().replace("’", "'"))


def join(tokens: list[str]) -> str:
    return " ".join(tokens)


def segment(tokens: list[str]) -> list[str]:
    return list(tokens)


def phrase_size(phrase: str) -> int:
    return len(phrase.split())


def worth_showing(gram: tuple) -> bool:
    return gram[0] not in {"and", "but", "so", "the"} and gram[-1] not in {"a", "the", "and", "to"} \
        and not all(w in _STOP for w in gram)


def reading(phrase: str) -> str:
    return {"piece of cake": "พีซ ออฟ เคก", "break a leg": "เบรก อะ เลก"}.get(phrase, "คำอ่านจำลอง")


# phrase → (meaning, explanation, example, Thai example). Stands in for the creative agent's knowledge.
GLOSSARY = {
    "give me a break": ("ขอร้องล่ะ / พอเถอะ", "ใช้ตอนรำคาญหรือไม่เชื่อ", "Oh, give me a break.", "โอ๊ย พอเถอะ"),
    "piece of cake": ("ง่ายมาก", "เรื่องกล้วย ๆ", "The test was a piece of cake.", "ข้อสอบง่ายมาก"),
    "hang in there": ("อดทนไว้นะ", "ให้กำลังใจคนที่เจอเรื่องยาก", "Hang in there, buddy.", "สู้ ๆ นะเพื่อน"),
    "call it a day": ("พอแค่นี้ก่อน", "เลิกงานวันนี้", "Let's call it a day.", "วันนี้พอแค่นี้"),
    "on my way": ("กำลังไป", "กำลังเดินทางไปหา", "I'm on my way.", "กำลังไปแล้ว"),
    "no big deal": ("ไม่ใช่เรื่องใหญ่", "ไม่เป็นไรหรอก", "It's no big deal.", "ไม่ใช่เรื่องใหญ่"),
    "break a leg": ("ขอให้โชคดี", "อวยพรก่อนขึ้นแสดง", "Break a leg tonight!", "ขอให้โชคดีคืนนี้"),
    "long time no see": ("ไม่เจอกันนานเลย", "ทักคนที่ไม่ได้เจอนาน", "Long time no see!", "ไม่เจอกันนานเลย"),
    "my bad": ("ผิดเอง", "ยอมรับผิดแบบสบาย ๆ", "Oops, my bad.", "อุ๊ย ผิดเอง"),
    "take your time": ("ไม่ต้องรีบ", "ค่อย ๆ ทำ", "Take your time.", "ไม่ต้องรีบนะ"),
    "all ears": ("ตั้งใจฟังอยู่", "พร้อมฟังเต็มที่", "I'm all ears.", "ฟังอยู่เลย"),
    "the last straw": ("ฟางเส้นสุดท้าย", "ทนไม่ไหวแล้ว", "That's the last straw.", "พอกันที"),
    "keep in touch": ("ติดต่อกันไว้นะ", "อย่าหายไปไหน", "Keep in touch!", "ติดต่อกันนะ"),
    "on the same page": ("เข้าใจตรงกัน", "คิดเหมือนกัน", "We're on the same page.", "เราเข้าใจตรงกัน"),
    "up to you": ("แล้วแต่เธอ", "ให้อีกฝ่ายตัดสินใจ", "It's up to you.", "แล้วแต่เธอเลย"),
    "don't get me wrong": ("อย่าเข้าใจผิดนะ", "พูดก่อนแย้ง", "Don't get me wrong.", "อย่าเข้าใจผิดนะ"),
}
