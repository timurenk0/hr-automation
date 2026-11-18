const AIScoreCard = ({}) => {
  return (
    <div className="p-2">
        <p className="mb-2">AI Score</p>
        <div className="grid grid-cols-[1fr_auto] gap-y-4 gap-x-2">
            <>
                <div className="relative h-2 self-center bg-ghost/50">
                    <div
                        className="absolute top-0 left-0 right-0 h-full bg-accent/50"
                        style={{
                            width: `${67}%`
                        }}
                    />
                </div>
                <p className="text-sm">67% Experience</p>
            </>
            <>
                <div className="relative h-2 self-center bg-ghost/50">
                    <div
                        className="absolute top-0 left-0 right-0 h-full bg-accent/50"
                        style={{
                            width: `${67}%`
                        }}
                    />
                </div>
                <p className="text-sm">67% Education</p>
            </>
            <>
                <div className="relative h-2 self-center bg-ghost/50">
                    <div
                        className="absolute top-0 left-0 right-0 h-full bg-accent/50"
                        style={{
                            width: `${67}%`
                        }}
                    />
                </div>
                <p className="text-sm">67% Projects</p>
            </>
        </div>
    </div>
  )
}

export default AIScoreCard