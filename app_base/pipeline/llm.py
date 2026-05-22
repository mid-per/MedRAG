import requests

class LLM:
    def __init__(self, host="http://localhost:11434", model="llama3.1:8b"):
        self.host = host
        self.model = model

    def generate(self, prompt):
        try:
            response = requests.post(
                f"{self.host}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0,
                        "seed": 42,
                        "num_ctx": 3072, 
                        "num_predict": 300  # cap response length
                    }
                },
                timeout=(10, 120) # (connect_timeout, read_timeout)
            )
            return response.json()["response"]
        except requests.exceptions.Timeout:
            return "TIMEOUT"
        except Exception as e:
            return f"ERROR: {e}"