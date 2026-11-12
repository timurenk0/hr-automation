import { List, Paper } from "@mui/material"
import ApplicantsListItem from "./ApplicantsListItem"
import { useState } from "react";

const ApplicantsList = () => {
    const [activeFilter, setActiveFilter] = useState(0);
    
    const filters = [
        "Last Seen",
        "Favorites",
        "Rejected"
    ];
    
    return (
        <div>
            {/* Filters */}
            <div className="flex gap-x-2">
                {filters.map((f, idx) => (
                    <div
                        key={idx}
                        className={`bg-ghost/20 hover:cursor-pointer rounded-t-md py-1 px-2 text-sm ${filters[activeFilter] === f && `bg-white px-4`}`}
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
                    <ApplicantsListItem isActive />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                    <ApplicantsListItem />
                </List>
            </Paper>
        </div>
    )
}

export default ApplicantsList