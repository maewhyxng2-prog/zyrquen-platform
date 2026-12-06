from abc import ABC, abstractmethod

class BaseLLMProvider(ABC):
    @abstractmethod
    def generate_patch(self, buggy_code: str, test_code: str) -> dict:
        """
        รับโค้ดที่พังและเทสต์ แล้วส่งคืน Candidate Patch
        ต้องคืนค่าเป็น Dictionary: {"raw_response": str, "extracted_patch": str}
        """
        pass
