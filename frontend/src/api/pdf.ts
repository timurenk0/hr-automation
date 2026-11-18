import { api } from "./client";


export async function getPDFs() {
    const { data, error } = await api.GET("/api/pdf");

    if (error) throw error;

    return data;
}

export async function getPDF(applicantId: string) {
    const { data, error } = await api.GET("/api/pdf/{document_id}", {
        params: {
            path: {
                document_id: applicantId
            }
        }
    });

    if (error) throw error;

    return data;
}

export async function uploadPDF(file: File) {
    const formData = new FormData();
    formData.append("pdf", file);

    const response = await fetch("/api/upload-pdf", {
        method: "POST",
        body: formData
    });

    if (!response.ok) {
        console.error(`Failed to send POST request: ${response.status} ${response.statusText}`);
        return;
    }

    const data = await response.json();
    
    return data;
}