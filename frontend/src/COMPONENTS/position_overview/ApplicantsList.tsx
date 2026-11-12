import { List, Paper } from "@mui/material"
import ApplicantsListItem from "./ApplicantsListItem"

const ApplicantsList = () => {
  return (
    <Paper
        className="rounded"
        sx={{
            height: "100%",
            display: "flex",
            flexDirection: "column",
            minHeight: 0,
            overflow: "hidden"
        }}
    >
        <List sx={{
            flex: 1,
            minHeight: 0,
            overflowY: "auto",
            overflowX: "hidden",
            "&::-webkit-scrollbar": {
                display: "none"
            }
        }}>
            <ApplicantsListItem isActive />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
            <ApplicantsListItem />
        </List>
    </Paper>
  )
}

export default ApplicantsList