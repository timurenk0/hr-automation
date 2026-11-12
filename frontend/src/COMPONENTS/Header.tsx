import { Button } from "@mui/material"

const Header = () => {
  return (
    <header className="w-full bg-white py-2 px-4 flex justify-between items-center">
        <h1 className="text-xl font-semibold">Recruit<span className="text-green-600">AI</span></h1>
        <Button variant="contained" color="success">Upload CVs</Button>
    </header>
  )
}

export default Header