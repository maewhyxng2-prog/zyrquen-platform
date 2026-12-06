import requests
import sys
import os

GATEWAY_URL = "http://localhost:8000/api/v1/repair"
# ดึงคีย์จาก Environment Variable ห้าม Hardcode
ZYRQUEN_API_KEY = os.getenv("ZYRQUEN_API_KEY")

def request_repair(case_name, provider="external_llm"):
    if not ZYRQUEN_API_KEY:
        print("❌ Error: ZYRQUEN_API_KEY is not set in environment.")
        return
        
    print(f"🌐 Requesting repair for {case_name} via {provider}...")
    headers = {"Content-Type": "application/json", "X-API-Key": ZYRQUEN_API_KEY}
    payload = {"case_name": case_name, "provider": provider}
    
    try:
        # ใส่ Timeout 120 วินาที
        response = requests.post(GATEWAY_URL, headers=headers, json=payload, timeout=120)
        
        if response.status_code == 200:
            res_json = response.json()
            print(f"✅ Gateway Response: {res_json['status']}")
            print(f"Message: {res_json['message']}")
            # print(res_json.get('log', '')) # เปิดบรรทัดนี้ถ้าอยากดู Log เต็มๆ
        elif response.status_code in [403, 503, 504]:
            print(f"🚫 Gateway Blocked/Failed ({response.status_code}):", response.json().get("detail"))
        else:
            print(f"❌ Gateway Error ({response.status_code}):", response.text)
            
    except requests.exceptions.Timeout:
        print("❌ Error: Request timed out after 120 seconds.")
    except Exception as e:
        print(f"❌ Connection Error: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agent_harness_client.py <case_name> [provider]")
        sys.exit(1)
        
    case = sys.argv[1]
    prov = sys.argv[2] if len(sys.argv) > 2 else "external_llm"
    request_repair(case, prov)
