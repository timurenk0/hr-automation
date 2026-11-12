import { Button } from "@mui/material"

const FileUploadBtn = () => {
  return (
    <div className="w-full flex justify-center align-center">
      <Button
        variant="text"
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
      </Button>
    </div>
  )
}

export default FileUploadBtn