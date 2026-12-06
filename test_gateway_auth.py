import requests
import os

URL = "http://localhost:8000/api/v1/repair"
KEY = os.getenv("ZYRQUEN_API_KEY")

def test(name, headers, payload):
    print(f"\n--- Test: {name} ---")
    try:
        res = requests.post(URL, headers=headers, json=payload, timeout=10)
        print(f"HTTP Status: {res.status_code}")
        print(f"Response: {res.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    if KEY:
        headers = {"X-API-Key": KEY}
        # 1. External LLM (จะ FAILED เพราะ OpenAI เครดิตหมด แต่ Gateway ต้องรับเรื่อง)
        test("Valid Key + External LLM", headers, {"case_name": "case_01_syntax_error", "provider": "external_llm"})
        
        # 2. Native Model (ต้อง BLOCKED)
        test("Valid Key + Native Model", headers, {"case_name": "case_01_syntax_error", "provider": "native_model"})
    else:
        print("⚠️ ZYRQUEN_API_KEY is missing.")

    # 3. No Key (ต้อง 401)
    test("No Key", {}, {"case_name": "case_01_syntax_error", "provider": "external_llm"})

    # 4. Wrong Key (ต้อง 403)
    test("Wrong Key", {"X-API-Key": "zyrquen_fake_key_999"}, {"case_name": "case_01_syntax_error", "provider": "external_llm"})
