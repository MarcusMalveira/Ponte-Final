import os
import time
from pathlib import Path
from dotenv import load_dotenv
from google import genai


class AIService:

    def __init__(self):
        load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

        api_token = os.getenv("GEMINI_API_TOKEN")

        if not api_token:
            raise ValueError("Token não encontrado no arquivo .env.")

        self.client = genai.Client(api_key=api_token)
        self.model = "gemini-3.5-flash-lite"

    def translate_sign_language_video(self, video_path):

        video_file = None

        try:
            print("Fazendo upload do vídeo para a IA...")

            video_file = self.client.files.upload(file=video_path)

            deadline = time.monotonic() + 120

            while video_file.state.name == "PROCESSING":

                if time.monotonic() >= deadline:
                    return "Erro: Tempo de processamento excedido."

                time.sleep(2)

                video_file = self.client.files.get(
                    name=video_file.name
                )

            if video_file.state.name != "ACTIVE":
                return "Erro: Não foi possível processar o vídeo."

            print("Vídeo processado. Traduzindo sinal...")

            prompt = (
                "Analise os sinais de Libras presentes neste vídeo. "
                "Traduza para uma palavra ou frase curta em português. "
                "Se não reconhecer o sinal, informe isso. "
                "Não invente traduções."
            )

            response = self.client.models.generate_content(
                model=self.model,
                contents=[video_file, prompt]
            )

            return response.text.strip() if response.text else "Sinal não reconhecido."

        except Exception as e:
            return f"Erro na IA: {type(e).__name__}"

        finally:
            if video_file is not None:
                try:
                    self.client.files.delete(name=video_file.name)
                except Exception:
                    pass