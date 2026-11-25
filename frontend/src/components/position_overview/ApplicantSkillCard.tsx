const ApplicantSkillCard = ({
  children
}: {
  children: Extract<React.ReactNode, string | number>
}) => {
  return (
    <div className="px-2 py-1 text-sm rounded-xl bg-ghost/25">{children}</div>
  )
}

export default ApplicantSkillCard