FROM python:3.13.0b4-slim-bookworm

RUN pip install --upgrade pip

# RUN pip install json
RUN pip install pyTelegramBotAPI
RUN pip install epicstore_api