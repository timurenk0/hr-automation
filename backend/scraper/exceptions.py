from core.exception_handlers import ApplicationError


class ApifyConfigurationError(ApplicationError):
    status_code = 503
    code = "APIFY_NOT_CONFIGURED"
    message = "Configure application settings and APIFY_TOKEN before LinkedIn scraping."

    def __init__(self):
        super().__init__(self.message)
