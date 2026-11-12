import { Button } from "@mui/material"

const Header = () => {
  return (
    <header className="w-full bg-white py-2 px-4 flex justify-between items-center">
        <h1 className="text-lg font-semibold">Recruit<span className="text-accent">AI</span></h1>
        <Button variant="contained" sx={{ bgcolor: "var(--color-accent)" }}>Upload CVs</Button>
    </header>
  )
}

export default Header