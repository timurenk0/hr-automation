def load_models() -> None:
    """Register all ORM models with the shared Base without accessing the database.

    Call before using ORM relationships or Base.metadata. Python caches module
    imports, so repeated calls keep the same model and table definitions.
    """
    import pdf.models
    import scraper.models
    import ai.models
