import { Paper } from "@mui/material"
import { SocialIcon } from "react-social-icons"
import ApplicantSkillCard from "./ApplicantSkillCard"

const ApplicantOverview = () => {
  return (
    <section className="flex flex-col h-full">
        <Paper
            sx={{
                height: "100%",
                display: "flex",
                padding: "1rem",
                flexDirection: "column",
                gap: "2rem",
                minHeight: 0,
                overflow: "hidden"
            }}
        >
            {/* Applicant quick info */}
            <div className="flex justify-between">
                {/* Applicant personal info */}
                <div className="flex">
                    {/* Applicant pfp */}
                    <div className="flex justify-center items-center rounded-full aspect-square bg-accent">
                        <p className="text-xl text-white font-semibold">AM</p>
                    </div>
                
                    <div className="ps-4">
                        <p className="text-2xl font-semibold">Alex Morgan</p>
                        <p className="text-sm text-ghost">Marketing coordinator</p>
                        <a className="text-sm text-accent underline" href="mailto:redacted@example.invalid">alex.morgan@gmail.com</a>
                    </div>
                </div>

                {/* Applicant social links */}
                <div className="flex justify-center items-center gap-x-2">
                    <SocialIcon style={{
                        width: "2.5rem",
                        height: "2.5rem",
                    }} target="_blank" url="https://linkedin.com/in/timurzheltenkov" />
                    <SocialIcon style={{
                        width: "2.5rem",
                        height: "2.5rem",
                    }} target="_blank" url="https://github.com/timurenk0" />
                    <SocialIcon style={{
                        width: "2.5rem",
                        height: "2.5rem",
                    }} target="_blank" url="https://t.me/zheltenkovt" />
                </div>
            </div>

            {/* AI Overview */}
            <div className="grid grid-cols-5">
                {/* Overview */}
                <div className="col-span-3">
                    <p className="text-ghost text-sm">SKILLS</p>                    
                    {/* Skills */}
                    <div className="flex gap-x-2 mb-4">
                        <ApplicantSkillCard>hello</ApplicantSkillCard>
                        <ApplicantSkillCard>world</ApplicantSkillCard>
                    </div>
                    <div className="shadow-[0_0_10px_-4px] rounded p-4">
                        Lorem ipsum dolor sit amet, consectetur adipisicing elit. Mollitia minus quibusdam, aut voluptate eos nulla voluptatibus eius accusantium ullam? Delectus harum quae voluptatem ad repellendus facilis nostrum, reprehenderit mollitia iste.
                        Delectus inventore amet aperiam corrupti veniam sunt quis! Expedita magnam dolore quas placeat, excepturi voluptates nemo provident a, repudiandae eveniet hic optio vero? Voluptatum quo eveniet totam laudantium, consectetur officia.
                        Provident dignissimos voluptates nam facilis vel quae vitae, delectus corporis libero voluptatem repellendus hic placeat voluptatum, aut odit laboriosam cumque. Aspernatur quis corrupti expedita dignissimos blanditiis minus rerum? Repudiandae, necessitatibus!
                        Excepturi qui sunt, dolor temporibus veritatis repudiandae vel totam commodi nemo quisquam, debitis tempora aliquam nihil officiis accusamus. Qui nesciunt consequatur voluptatum dolores mollitia voluptas odio vel facilis repudiandae cupiditate!
                    </div>
                </div>

                {/* Score */}
                <div className="col-span-2">

                </div>
            </div>
        </Paper>
    </section>
  )
}

export default ApplicantOverview