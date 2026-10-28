import asyncio
import httpx


class GithubScraper:
    def __init__(self):
        self._API_URL = "https://api.github.com"
