import os
from app import create_app

# Vercel Python Serverless WSGI entry point
app = create_app(os.environ.get("FLASK_ENV", "production"))
