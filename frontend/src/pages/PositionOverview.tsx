import { useState } from "react"
import ApplicantOverview from "../components/position_overview/ApplicantOverview"
import ApplicantsList from "../components/position_overview/ApplicantsList"
import FileUploadBtn from "../components/position_overview/FileUploadBtn"

const PositionOverview = () => {
  const [applicantId, setApplicantId] = useState<string | null>(null);
  
  return (
    <div className="grid grid-cols-5 gap-x-4 w-full h-full">
        <div className="flex flex-col gap-y-4 col-span-2 w-full h-full min-h-0">
          <FileUploadBtn setApplicantId={setApplicantId} />
          <ApplicantsList applicantId={applicantId} setApplicantId={setApplicantId} />
        </div>

        <div className="flex flex-col w-full h-full min-h-0 col-span-3">
          {applicantId ? (
            <ApplicantOverview applicantId={applicantId} />
          ) : "Choose applicant to overview"}
        </div>
    </div>
  )
}

export default PositionOverview