import logging
import os

from dotenv import load_dotenv
from flask import Flask, render_template

from app.routes.api import api
from app.services.ai_service import DEFAULT_GEMINI_MODEL

load_dotenv()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE_URL=os.getenv("DATABASE_URL"),
        GEMINI_API_KEY=os.getenv("GEMINI_API_KEY"),
        GEMINI_MODEL=os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
        GROQ_API_KEY=os.getenv("GROQ_API_KEY"),
        GROQ_MODEL=os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile",
    )
    if test_config:
        app.config.update(test_config)

    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    app.register_blueprint(api)

    @app.get("/")
    def customer_page():
        return render_template("index.html")

    @app.get("/dashboard")
    def dashboard_page():
        return render_template("dashboard.html")

    return app
