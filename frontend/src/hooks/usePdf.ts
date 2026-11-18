import { getPDF, getPDFs, uploadPDF } from "@/api/pdf";
import { QueryClient, useMutation, useQuery } from "@tanstack/react-query";

export function useGetPdfs() {
    return useQuery({
        queryKey: ["pdf-list"],
        queryFn: getPDFs
    });
}

export function useGetPdf(applicantId: string) {
    return useQuery({
        queryKey: ["pdf", applicantId],
        queryFn: () => getPDF(applicantId),
        enabled: !!applicantId
    });
}

export function useUploadPdf() {
    const queryClient = new QueryClient();
    
    return useMutation({
        mutationFn: uploadPDF,
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ["pdf-list"] })
    });
}