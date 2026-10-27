import FileUpload from "./COMPONENTS/FileUpload"
import ParsedFiles from "./COMPONENTS/ParsedFiles"

const App = () => {
  return (
    <div className="flex flex-col gap-y-8">
      <FileUpload />
      <ParsedFiles />
    </div>
  )
}

export default App