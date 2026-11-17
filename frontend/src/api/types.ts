import type { components } from "./generated/schema"

export type UploadPdfRequest = Omit<components["schemas"]["Body_upload_pdf_api_upload_pdf_post"], "pdf"> & { pdf: File }
export type UploadedPdf = components["schemas"]["PDFDocumentSummary"]