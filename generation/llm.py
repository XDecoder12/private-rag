
import requests
from generation.prompts import build_prompt

OLLAMA_URL = "http://localhost:11434"
MODEL_NAME = "qwen3:8b"


class LLMService:

    def __init__(self):
        self.url = f"{OLLAMA_URL}/api/chat"
        self.model = MODEL_NAME

    def generate(
        self,
        question: str,
        context: str,
        system_prompt: str
    ) -> str:

        user_prompt = build_prompt(
            question=question,
            context=context
        )

        response = requests.post(
            self.url,
            json={
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_prompt
                    }
                ],
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    "num_predict": 600
                }
            },
            timeout=300
        )

        response.raise_for_status()

        data = response.json()

        return data["message"]["content"].strip()
