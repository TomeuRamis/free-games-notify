FROM python:slim

RUN pip install -y json
RUN pip install -y pyTelegramBotAPI
RUN pip install -y epicstore_api

