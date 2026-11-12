import ApplicantsList from "../components/position_overview/ApplicantsList"
import FileUploadBtn from "../components/position_overview/FileUploadBtn"

const PositionOverview = () => {
  return (
    <div className="grid grid-cols-3 w-full h-full">
        <div className="flex flex-col gap-y-4 col-span-1 w-full h-full min-h-0">
          <FileUploadBtn />
          <ApplicantsList />
        </div>
    </div>
  )
}

export default PositionOverview