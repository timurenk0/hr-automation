import { getPDFs, uploadPDF } from "@/api/pdf";
import { QueryClient, useMutation, useQuery } from "@tanstack/react-query";

export function useGetPdfs() {
    return useQuery({
        queryKey: ["pdf-list"],
        queryFn: getPDFs
    });
}

export function useUploadPdf() {
    const queryClient = new QueryClient();
    
    return useMutation({
        mutationFn: uploadPDF,
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ["pdf-list"] })
    });
}