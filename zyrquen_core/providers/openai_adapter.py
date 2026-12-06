import os
import re
from openai import OpenAI
from .base import BaseLLMProvider

class OpenAIAdapter(BaseLLMProvider):
    def __init__(self):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY is missing.")
        self.client = OpenAI(api_key=api_key)
        self.model = "gpt-4o-mini"

    def generate_patch(self, buggy_code: str, test_code: str) -> dict:
        prompt = f"Fix this code:\n{buggy_code}\nTo pass this test:\n{test_code}\nReturn ONLY code."
        
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        raw_resp = response.choices[0].message.content
        
        # สกัดโค้ดออกมา
        match = re.search(r'```python\n(.*?)```', raw_resp, re.DOTALL)
        patch = match.group(1).strip() if match else raw_resp.strip()
        
        return {"raw_response": raw_resp, "extracted_patch": patch}
