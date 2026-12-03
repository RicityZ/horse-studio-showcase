"""Chinese (source) → Thai (target). One token per Han character; a Latin/digit run = one token."""
import re

CODE = "zh"
LANG_NAME_TH = "ภาษาจีน"
PHRASE_SIZE = (2, 6)
PHRASE_UNIT_TH = "ตัวอักษร"
EXAMPLE_FIELD = "example_zh"
LIMITS = {"phrase_line_chars": 6}
_WORDS = {"没关系", "加油", "辛苦了", "慢慢来", "好久不见", "不好意思", "随便你", "小菜一碟", "说来话长", "一言为定",
          "我们", "明天", "今天", "大家", "你", "我"}


def norm(text: str) -> list[str]:
    return re.findall(r"[一-鿿]|[A-Za-z0-9]+", text.lower())


def join(tokens: list[str]) -> str:
    return "".join(tokens)


def segment(tokens: list[str]) -> list[str]:
    """Greedy longest-match over a tiny dictionary (the real product uses jieba)."""
    s, out, i = "".join(tokens), [], 0
    while i < len(s):
        for n in range(min(6, len(s) - i), 0, -1):
            if n == 1 or s[i:i + n] in _WORDS:
                out.append(s[i:i + n])
                i += n
                break
    return out


def phrase_size(phrase: str) -> int:
    return len(norm(phrase))


def worth_showing(gram: tuple) -> bool:
    return any(len(u) > 1 for u in gram) or "".join(gram) in GLOSSARY


def reading(phrase: str) -> str:
    return {"加油": "jiā yóu", "没关系": "méi guān xi", "好久不见": "hǎo jiǔ bú jiàn"}.get(phrase, "pīn yīn")


GLOSSARY = {
    "没关系": ("ไม่เป็นไร", "ตอบเวลามีคนขอโทษ", "没关系，别放在心上。", "ไม่เป็นไร อย่าคิดมาก"),
    "加油": ("สู้ ๆ", "ให้กำลังใจ", "明天考试，加油！", "พรุ่งนี้สอบ สู้ ๆ"),
    "辛苦了": ("เหนื่อยหน่อยนะ", "ขอบคุณที่ทำงานหนัก", "今天大家辛苦了。", "วันนี้ทุกคนเหนื่อยหน่อยนะ"),
    "慢慢来": ("ค่อย ๆ ทำ", "ไม่ต้องรีบ", "你慢慢来。", "ค่อย ๆ ทำนะ"),
    "好久不见": ("ไม่เจอกันนาน", "ทักคนที่ไม่ได้เจอนาน", "好久不见！", "ไม่เจอกันนานเลย"),
    "不好意思": ("ขอโทษนะ / ขอโทษที่รบกวน", "ใช้ขอโทษหรือเรียกคน", "不好意思，我来晚了。", "ขอโทษที่มาสาย"),
    "随便你": ("แล้วแต่เธอ", "ให้อีกฝ่ายเลือก", "吃什么都行，随便你。", "กินอะไรก็ได้ แล้วแต่เธอ"),
    "小菜一碟": ("เรื่องกล้วย ๆ", "ง่ายมาก", "这个问题小菜一碟。", "เรื่องนี้ง่ายมาก"),
    "说来话长": ("เรื่องมันยาว", "เล่าไม่จบง่าย ๆ", "这件事说来话长。", "เรื่องนี้มันยาว"),
    "一言为定": ("ตกลงตามนี้", "สัญญากันแล้วนะ", "那就一言为定了。", "งั้นตกลงตามนี้"),
}
