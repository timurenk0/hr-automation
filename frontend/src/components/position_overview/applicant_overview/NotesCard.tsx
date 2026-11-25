import { Button, TextField } from "@mui/material"

const NotesCard = () => {
  
  return (
    <div className="w-full h-full flex flex-col gap-y-2">
      <p className="italic">
        Notes
      </p>
       <TextField
          fullWidth
          multiline
          rows={4}
          placeholder="Enter your notes here..."
       />
       <Button variant="contained" className="self-end">Save</Button>
    </div>
  )
}

export default NotesCard