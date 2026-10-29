from dataclasses import dataclass


# Keep the original URL alongside its platform identifier. The service uses
# these values to create a PDFLink; category is reserved for later classification.
@dataclass(slots=True)
class ExtractedLink:
    url: str
    platform: str | None = None
    category: str | None = None
