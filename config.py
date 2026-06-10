import os
from dotenv import load_dotenv

load_dotenv()

DIRECT_TOKEN = os.environ["DIRECT_TOKEN"]
ANTHROPIC_TOKEN = os.environ["ANTHROPIC_TOKEN"]
CLIENT_LOGIN = os.environ["CLIENT_LOGIN"]

APP_NAME = "Direct Analyst"
