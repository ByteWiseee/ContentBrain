from dotenv import load_dotenv
import os

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
SESSION_SECRET = os.getenv("SESSION_SECRET")