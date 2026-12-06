# บั๊ก: พยายาม import ฟังก์ชัน format_name ที่ไม่มีอยู่จริงใน helper.py
from repo.helper import format_string

def greet(name):
    return f"Hello {format_string(name)}"
