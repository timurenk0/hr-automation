import FileUpload from "./components/FileUpload"
import ParsedFiles from "./components/ParsedFiles"

const App = () => {
  return (
    <div className="flex flex-col gap-y-8">
      <FileUpload />
      <ParsedFiles />
    </div>
  )
}

export default App