import { useQuery } from "@tanstack/react-query"
import UploadFileIcon from "@mui/icons-material/UploadFile"


const ParsedFiles = () => {
    const { data: parsedFiles = {}, isLoading } = useQuery<Record<string, { filename: string, links: string[] }>>({
        queryKey: ["parsed-files"],
        queryFn: async () => {
            const res = await fetch("http://localhost:8000/api/pdf-parsed"); // exposes legacy endpoint

            const data = await res.json();
            if (!res.ok) {
                console.error(data)
                throw new Error(`Failed to fetch (${res.status} ${res.statusText})`)
            } 


            console.log(data);
            return data
        }
    });

    console.log(parsedFiles);

    if (isLoading) {
        return (<h1>Loading parsed files...</h1>)
    }
  
  return (
    <div className="flex flex-col gap-y-4">
        { Object.entries(parsedFiles).map(([k, v]) => (
            <div className="border flex items-center justify-evenly rounded" key={k}>
                <div className="flex text-xl">
                    <UploadFileIcon />
                    <p>{v.filename}</p>
                </div>
                <ul className="text-sm">
                    { v.links.map((l, idx) => (
                        <li key={idx}>{l}</li>
                    )) }
                </ul>
            </div>
        )) }
    </div>
  )
}

export default ParsedFiles