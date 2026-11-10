from pydantic import BaseModel, ConfigDict, Field


CV_ANALYSIS_SCHEMA_VERSION = "1"

######################
# FULLY AI-GENERATED #
# OPEN TO DISCUSSION #
######################

#       _________
#      |  O   O  |
#      |    🚽   |
#      |_________|
#          ||
#     SKIBIDI DOP
#          ||
#     POOP OVERLOAD
#          ||
#       💀💀💀


#                                     -++==-----------------==-
#                                    ****+-----------------=+***+
#                                    **+=---------:..:------=+**@
#                                    +==-------*@@@@@@@@@@*==+**@
#                                 -@@@@@@@*++*@@@@@@@@@@@@@%****@
#                                @@@@@@@@@@@**@@@@@@*++*%#@@****@
#                               *@@@*-*@@@@@=*@@@@=@@@@@  @@@***@
#                               -@@@@@@- @@@ -*@@*@@@@@@@.+@@@**%
#                                @@@@@@*.*@* -+**%@@@@@@@%@*:-=*@
#                                @@@@@@@@@#=:-++==*@@@@@*-  :--*@.
#                               :+*@@@*++*%-.-+**+===-----==***%@:
#                              .%*=--=**@#*------*@@@@@@@@@@@@@@@-
#                               *@@@@@@@@@@@@@@@@@**@@@@@@@@@@@@@-
#                                +@@@@@@*@@@@@@@@=  .+@@@@@@@@@@@=
#                                  #*@@@%@@@@@@@@@@@@@%*%@@@@@@@@+
#                                   :*@@@@@@@@@***%@@*+**#@@@@@@@+
#                                    -@@@@@@@@@@@@@*++***%@@@@@@@+
#                                     :@@@@@@@@**+++***%@@#%@@@@@*
#                                      @@@@@@@@%%#@@@@@@%***#@@@@*
#                                     .%@@@@@@@@@@@@@#*******#%@@*
#                                     -+@@@@@@@@@@#***********--*+
#                                     #=@@@@@@@#************@@***=
#                                    #@*@@@@@%************%%@@@**-
#                                    @@@#@@@@*************%%@@@**=
#                                    @@@+@@@@#************#%@@@@**
#                                    @@@+@@@@@%#***********%@@@@%*+
#                                   :@@@+@@@@@@%##*********#@@@%-+=
#                                   %@@@@@@@@@%%#**********#@@@*=+
#                                   @@@@@@@@@@%%##*********#@@%=+:
#                                   *@@@@@@@@@%%###*******#%@@*+*
#                                   @@+ @@@@@@@%%%###**###%@@*-*.
#                                   =@+ @@@@@@@%%%#######%#****#
#                                  .@%@@@@@@@@@@%%%%#####*@@@*%@
#                                   @@%@@@@@@@@@@%%###%@@@@@*@@@
#                                   .*#@@@@@@@@@@@%%%%@@@@@@@@
#                                  :+*@+ @@@@@@@*..=%@@@@@@@=
#                                 =+*@:  %@@@@@@     @@@%@@@
#                               .+*#%    +@@@@@@     #****@%
#                              ++*%*     :@#@@@@     *****@*
#                            =+**@+      :@*#@@@     *****@*
#                           +++*@:       =@**@@@     -****@+
#                         =++*%@          @@@@@%      %@@@@*
#                        +++*@*           @@@@@@      *@@@@@
#                      +++*#@=            #@@@@@      :@@@%@-
#                    =****@@.              @@@@@       @@%@@*
#                  -**+*#@@                #@@@@:      #@@@@*
#                -*****@@#                 :@@@@*      *@@@@=
#              .******@@*                   @@@@*      +@@@@
#             ******%@@+                    @@@@#      .@@@@
#           *******%@@.                     @%@@@       @@@@
#         :******#@@@                      -**%@@%     +%%%@
#        *#****#%@@*                      -+**%@@@@    *+**@*
#      =#*****%@@@=                    :-=****%@@@@@@ -=+***@=
#     #@%**#%@@@@          .**+=-:::--=+****@@@@@@@@*-==+*****
#    #@@@@@@@@@%          ***+***+=+*****@@@@@@#***===++++++**+
#       +@@@@@           :@@#******#@@@@@:       -+********+***+
#                            *%@%%*.           :=**#***@**@*#@*@:
#                                              #@@@**@@**#*-+:


class CVOutputModel(BaseModel):
    """Base configuration for CV analysis output models."""

    model_config = ConfigDict(extra="forbid")


class Evidence(CVOutputModel):
    """A passage from the CV supporting an extracted item."""

    quote: str = Field(description="An exact or near-exact excerpt from the source CV.")
    section: str | None = Field(
        default=None, description="The CV section where the evidence was found."
    )
    page_number: int | None = Field(
        default=None, description="Source page number, if available."
    )


class CandidateIdentity(CVOutputModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class WorkExperience(CVOutputModel):
    company: str | None = None
    job_title: str | None = None
    location: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    is_current: bool | None = None
    responsibilities: list[str] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class Education(CVOutputModel):
    institution: str | None = None
    degree: str | None = None
    field_of_study: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class Skill(CVOutputModel):
    name: str
    category: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class Project(CVOutputModel):
    name: str
    description: str | None = None
    role: str | None = None
    technologies: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class Language(CVOutputModel):
    name: str
    proficiency: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class Certification(CVOutputModel):
    name: str
    issuer: str | None = None
    date: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class CVAnalysis(CVOutputModel):
    """Structured result of analyzing a candidate's CV."""

    identity: CandidateIdentity = Field(
        description="Candidate identity and contact information."
    )
    professional_summary: str | None = Field(
        default=None,
        description="A concise summary grounded exclusively in CV content.",
    )
    work_experience: list[WorkExperience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    missing_or_unclear_information: list[str] = Field(
        default_factory=list,
        description=(
            "Relevant information that is absent, incomplete, or ambiguous "
            "in the CV. Do not guess missing values."
        ),
    )

