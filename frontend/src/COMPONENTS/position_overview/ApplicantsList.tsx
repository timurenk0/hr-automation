import { List, Paper } from "@mui/material"
import ApplicantsListItem from "./ApplicantsListItem"
import React, { useState } from "react";
import { useGetPdfs } from "@/hooks/usePdf";

const ApplicantsList = ({
    applicantId,
    setApplicantId
}: {
    applicantId: string | null,
    setApplicantId: (x: string) => void
}) => {
    const [activeFilter, setActiveFilter] = useState(0);
    const [scrollState, setScrollState] = useState({
        top: false,
        bottom: false
    });

    const { data: applicants, isLoading } = useGetPdfs();

    const handleScroll = (e: React.UIEvent<HTMLUListElement>) => {
        const target = e.currentTarget;

        setScrollState({
            top: target.scrollTop > 0,
            bottom: target.scrollTop + target.clientHeight < target.scrollHeight - 1
        })
    }
    
    const filters = [
        "Last Seen",
        "Favorites",
        "Rejected"
    ];

    // const applicants = [
    //     {
    //         id: 1,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 2,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 3,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 4,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 5,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 6,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 7,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 8,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 9,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    //     {
    //         id: 10,
    //         name: "Alex Morgan",
    //         position: "Marketing coordinator",
    //         score: 67
    //     },
    // ]
    
    if (!applicants || isLoading) {
        return (
            <h1>Loading...</h1>
        )
    }

    if (applicants.length < 1) {
        return (
            <h1>Applicant list is empty for now...</h1>
        )
    }
    
    return (
        <section className="flex flex-col h-full min-h-0">
            {/* Filters */}
            <div className="flex gap-x-2 shrink-0">
                {filters.map((f, idx) => (
                    <div
                        key={idx}
                        className={`bg-ghost/20 cursor-pointer rounded-t-md py-2 px-2 text-sm ${filters[activeFilter] === f && `bg-white px-4`}`}
                        onClick={() => setActiveFilter(idx)}
                    >{f}</div>
                ))}
            </div>
            
            <Paper
                sx={{
                    height: "100%",
                    display: "flex",
                    flexDirection: "column",
                    minHeight: 0,
                    overflow: "hidden",
                    position: "relative"
                }}
            >

                {scrollState.top && (
                        <div
                            className="absolute top-0 left-0 right-0 h-4 pointer-events-none z-10 shadow-[inset_0_8_8_-8]"
                            style={{
                                boxShadow: "inset 0 8px 10px -4px rgba(0, 0, 0, 0.35)"
                            }}
                        />
                )}
                
                {/* Applicants list */}
                <List
                    onScroll={handleScroll}
                    sx={{
                        flex: 1,
                        minHeight: 0,
                        overflowY: "auto",
                        overflowX: "hidden",
                        "&::-webkit-scrollbar": {
                            display: "none"
                        }
                    }}
                >
                    {applicants.map((a) => (
                        <ApplicantsListItem key={a.id} applicant={a} isActive={applicantId === a.id} onClick={() => setApplicantId(a.id)} />
                    ))}
                </List>

                {scrollState.bottom && (
                        <div
                            className="absolute bottom-0 left-0 right-0 h-4 pointer-events-none z-10"
                            style={{
                                boxShadow: "inset 0 -8px 10px -4px rgba(0, 0, 0, 0.35)"
                            }}
                        />
                )}
            </Paper>
        </section>
    )
}

export default ApplicantsList