import { List, Paper } from "@mui/material"
import ApplicantsListItem from "./ApplicantsListItem"
import { useState } from "react";

const ApplicantsList = () => {
    const [activeFilter, setActiveFilter] = useState(0);
    const [activeApplicant, setActiveApplicant] = useState<number | null>(null);
    
    const filters = [
        "Last Seen",
        "Favorites",
        "Rejected"
    ];

    const applicants = [
        {
            id: 1,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 2,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 3,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 4,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 5,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 6,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 7,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 8,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 9,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },
        {
            id: 10,
            name: "Alex Morgan",
            position: "Marketing coordinator",
            score: 67
        },

    ]
    
    return (
        <div className="flex flex-col h-full min-h-0">
            {/* Filters */}
            <div className="flex gap-x-2 shrink-0">
                {filters.map((f, idx) => (
                    <div
                        key={idx}
                        className={`bg-ghost/20 hover:cursor-pointer rounded-t-md py-2 px-2 text-sm ${filters[activeFilter] === f && `bg-white px-4`}`}
                        onClick={() => setActiveFilter(idx)}
                    >{f}</div>
                ))}
            </div>
            
            <Paper
                className="rounded"
                sx={{
                    height: "100%",
                    display: "flex",
                    flexDirection: "column",
                    minHeight: 0,
                    overflow: "hidden"
                }}
            >
                {/* Applicants list */}
                <List sx={{
                    flex: 1,
                    minHeight: 0,
                    overflowY: "auto",
                    overflowX: "hidden",
                    "&::-webkit-scrollbar": {
                        display: "none"
                    }
                }}>
                    {applicants.map((a) => (
                        <ApplicantsListItem key={a.id} applicant={a} isActive={activeApplicant === a.id} onClick={() => setActiveApplicant(a.id)} />
                    ))}
                </List>
            </Paper>
        </div>
    )
}

export default ApplicantsList