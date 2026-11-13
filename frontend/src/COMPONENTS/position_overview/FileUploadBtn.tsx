import { Button } from "@mui/material"

const FileUploadBtn = ({
  setCv
}: {
  setCv: (x: File) => void
}) => {
  return (
    <div className="w-full flex justify-center align-center">
      <Button
        variant="text"
        component="label"
        sx={{
          color: "var(--color-accent)",
          background: `
            linear-gradient(to right, var(--color-accent) 50%, transparent 50%)
            top / 12px 1px repeat-x,
            linear-gradient(to right, var(--color-accent) 50%, transparent 50%)
            bottom / 12px 1px repeat-x,
            linear-gradient(to bottom, var(--color-accent) 50%, transparent 50%)
            left / 1px 12px repeat-y,
            linear-gradient(to bottom, var(--color-accent) 50%, transparent 50%)
            right / 1px 12px repeat-y
          `,
          paddingY: "0.5rem",
          width: "100%",
          fontSize: "1.5rem",
          ":hover": {
            bgcolor: "rgba(0, 0, 0, 0.05)"
          }
          }}>
        Upload Files
        <input hidden type="file" accept=".pdf" onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
          const files = e.target.files;
          if (!files || files.length < 1) {
            alert("No files chosen!");
            return
          }

          setCv(files[0]);
        }} />
      </Button>
    </div>
  )
}

export default FileUploadBtn