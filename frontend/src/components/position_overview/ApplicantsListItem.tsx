import type { UploadedPdf } from "@/api/types"
import { ListItem } from "@mui/material"


type Applicant = UploadedPdf;

const ApplicantsListItem = ({
    isActive,
    applicant,
    onClick
}: {
    isActive?: boolean,
    applicant: Applicant,
    onClick: () => void
}) => {
  return (
    <div onClick={onClick} className="hover:bg-ghost/10 cursor-pointer">
        <ListItem style={{
            display: "flex",
            justifyContent: "space-between",
            position: "relative",
            backgroundColor: isActive ? "color-mix(in srgb, var(--color-accent) 25%, transparent)" : "white",
        }} divider>
            <div className="flex">
                {/* Active bar */}
                {isActive && (
                    <div className="absolute left-0 top-0 bottom-0 w-1 bg-accent" />
                )}
        
                {/* Applican't pfp */}
                <div className="flex justify-center items-center p-2">
                    <div className="rounded-full aspect-square bg-accent p-2 flex justify-center items-center">
                        <p className="text-xs text-white font-semibold">AM</p>
                    </div>
                </div>
                {/* Applican't full name and short description */}
                <div className="flex flex-col items-start justify-center ps-1">
                    <p className="font-semibold text-md">{applicant.filename}</p>
                    <p className="text-ghost" style={{
                        fontSize: "0.75rem"
                    }}>{applicant.created_at}</p>
                </div>
            </div>
            {/* Score */}
            <div>
                <div className="flex justify-center px-3 py-1 rounded-lg bg-white text-sm font-bold items-center shadow-[inset_0_0_4px_rgba(0,0,0,0.2)]">
                    {67} 
                </div>
            </div>
        </ListItem>
    </div>
  )
}

export default ApplicantsListItem