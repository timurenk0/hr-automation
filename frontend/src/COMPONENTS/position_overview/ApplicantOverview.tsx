import { Paper } from "@mui/material"
import { SocialIcon } from "react-social-icons"
import ApplicantSkillCard from "./ApplicantSkillCard"
import { useEffect, useMemo, useState } from "react"
import { Document, Page, pdfjs } from "react-pdf"

import "react-pdf/dist/Page/AnnotationLayer.css"
import "react-pdf/dist/Page/TextLayer.css"
import { useGetPdf } from "@/hooks/usePdf"

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
    "pdfjs-dist/build/pdf.worker.min.mjs",
    import.meta.url
).toString()

const ApplicantOverview = ({
    applicantId
}: {
    applicantId: string
}) => {
    const [shownSection, setShownSection] = useState<"profile" | "cv">("profile");

    const { data: applicant, isLoading } = useGetPdf(applicantId);



    if (!applicant && isLoading) {
        return (
            <h1>Loading...</h1>
        )
    }

    if (!applicant) {
        return (
            <h1>No data...</h1>
        )
    }

    return (
        <section className="flex flex-col h-full">
            <Paper
                sx={{
                    height: "100%",
                    display: "flex",
                    padding: "1rem",
                    flexDirection: "column",
                    gap: "2rem",
                    minHeight: 0,
                    overflow: "hidden"
                }}
            >
                {/* Applicant quick info */}
                <div className="flex gap-x-4">
                    <button onClick={() => setShownSection("profile")} className={`${shownSection === "profile" && "border-b-2 border-accent"} cursor-pointer px-2`}>Profile Overfiew</button>    
                    {/* <button disabled={!cvAvailable} onClick={() => setShownSection("cv")} className={`${shownSection === "cv" && "border-b-2 border-accent"} ${!cvAvailable ? "text-ghost/50 cursor-not-allowed" : "cursor-pointer"} px-2`}>CV</button> */}
                </div>
                {shownSection === "profile" ? (
                    <>
                        <div className="flex justify-between">
                            {/* Applicant personal info */}
                            <div className="flex">
                                {/* Applicant pfp */}
                                <div className="flex justify-center items-center rounded-full aspect-square bg-accent">
                                    <p className="text-xl text-white font-semibold">AM</p>
                                </div>
                        
                                <div className="ps-4">
                                    <p className="text-2xl font-semibold">Alex Morgan</p>
                                    <p className="text-sm text-ghost">{applicant.id}</p>
                                    <a className="text-sm text-accent underline" href="mailto:redacted@example.invalid">alex.morgan@gmail.com</a>
                                </div>
                            </div>
                            {/* Applicant social links */}
                            <div className="flex justify-center items-center gap-x-2">
                                {(applicant.links && applicant.links.length > 0) ? applicant.links.map(l => (
                                    <SocialIcon
                                        key={l.id}
                                        style={{
                                            width: "2.5rem",
                                            height: "2.5rem",
                                        }}
                                        url={l.url}
                                        target="_blank"
                                    />
                                )) : "No links brodie"}
                            </div>
                        </div>
                        {/* AI Overview */}
                        <div className="grid grid-cols-5">
                            {/* Overview */}
                            <div className="col-span-3">
                                <p className="text-ghost text-sm">SKILLS</p>
                                {/* Skills */}
                                <div className="flex gap-x-2 mb-4">
                                    <ApplicantSkillCard>hello</ApplicantSkillCard>
                                    <ApplicantSkillCard>world</ApplicantSkillCard>
                                </div>
                                <div className="shadow-[0_0_10px_-4px] rounded p-4">
                                    {applicant.content}
                                </div>
                            </div>
                            {/* Score */}
                            <div className="col-span-2">
                            </div>
                        </div>
                    </>
                ) : "No CV uploaded"}
            </Paper>
        </section>
    )
}

export default ApplicantOverview