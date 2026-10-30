"""Small, reviewable taxonomy used by the requirement relevance baseline.

The taxonomy is deliberately data, not inference.  Adding an alias should be
safe to review in a code change and makes a match more transparent than a
large language model or an embedding index would be.
"""

from __future__ import annotations

from app.scanner.skills import SKILL_ALIASES


# Canonical names are the values persisted in requirement explanations. The
# aliases include stable technical identities and bounded paraphrases of
# recurring responsibilities; they are not intended to infer arbitrary
# semantic equivalence.
HARD_SKILL_ALIASES: dict[str, tuple[str, ...]] = SKILL_ALIASES

# Technical topics and practices help parse requirements, but their labels
# are contextual concepts rather than product or language identities.
TECHNICAL_CONCEPT_ALIASES: dict[str, tuple[str, ...]] = {
    "rest api": ("rest api", "restful api", "rest apis", "restful apis", "rest"),
    "ci/cd": ("ci/cd", "ci cd", "continuous integration", "continuous delivery", "continuous deployment"),
    "microservices": ("microservices", "micro services"),
    "distributed systems": (
        "distributed systems",
        "distributed system",
        "distributed software systems",
        "distributed software system",
    ),
    "cloud native": ("cloud native", "cloud-native"),
    "system design": ("system design", "systems design"),
    "data structures": ("data structures", "data structure"),
    "algorithms": ("algorithms", "algorithm"),
    "object-oriented programming": ("object-oriented programming", "object oriented programming", "oop"),
    "scripting": ("scripting", "scripting languages", "scripting language"),
    "ETL pipelines": ("ETL", "ETL pipelines", "ETL pipeline", "extract transform load", "extract-transform-load"),
    "data modelling": ("data modelling", "data modeling", "data models", "data model", "data-model design"),
    "exploratory data analysis": ("exploratory data analysis", "EDA", "data exploration"),
    "predictive modelling": ("predictive modelling", "predictive modeling", "predictive machine learning models", "predictive models"),
    "data visualization": ("data visualization", "data visualisation", "visualization tools", "visualization libraries", "visualisation tools", "visualisation libraries"),
    "jira": ("Jira",),
    "confluence": ("Confluence",),
    "miro": ("Miro",),
    "unit testing": ("unit testing", "unit tests", "unit test"),
    "integration testing": ("integration testing", "integration tests", "integration test"),
    "test automation": ("test automation", "automated testing"),
    "security": ("security", "cybersecurity", "cyber security"),
    "performance optimization": ("performance optimization", "performance tuning", "optimization"),
    "system scalability": (
        "system scalability",
        "software scalability",
        "scalable systems",
        "scalable software systems",
        "scalable applications",
        "large-scale software systems",
    ),
    "code quality": ("code quality", "software quality", "quality of code"),
    "large language models": ("large language model", "large language models", "LLM", "LLMs"),
    "large language model pipelines": (
        "large language model pipelines",
        "large language model based pipelines",
        "LLM pipelines",
        "LLM-based pipelines",
        "LLM based pipelines",
    ),
    "retrieval-augmented generation": (
        "retrieval-augmented generation",
        "retrieval augmented generation",
        "RAG",
    ),
    "agentic AI": ("agentic AI", "agentic workflows", "agentic workflow", "AI agents", "AI agent"),
    "parameter-efficient fine-tuning": (
        "parameter-efficient fine-tuning",
        "parameter efficient fine-tuning",
        "parameter-efficient fine tuning",
        "PEFT",
    ),
    "LoRA": ("LoRA", "low-rank adaptation", "low rank adaptation"),
    "QLoRA": (
        "QLoRA",
        "quantized low-rank adaptation",
        "quantised low-rank adaptation",
        "quantized low rank adaptation",
    ),
    "responsible AI": ("responsible AI", "responsible artificial intelligence"),
    "AI governance": ("AI governance", "artificial intelligence governance", "governance of AI systems"),
    "prompt and response guardrails": (
        "prompt and response guardrails",
        "prompt/response guardrails",
        "prompt and output guardrails",
        "input and output guardrails",
        "prompt and response safeguards",
    ),
    "model integration": (
        "model integration",
        "integrate AI models",
        "integrating AI models",
        "AI model integration",
        "integrating language models",
    ),
    "AI-assisted development": (
        "AI-assisted development",
        "AI assisted development",
        "AI-assisted coding",
        "AI coding assistance",
        "AI coding assistant",
        "AI-powered coding assistant",
    ),
    "generative AI": ("generative AI", "GenAI", "Gen AI"),
    "databricks": ("Databricks",),
    "unity catalog": ("Unity Catalog",),
}

RESPONSIBILITY_ALIASES: dict[str, tuple[str, ...]] = {
    "research": ("research",),
    "software development": ("software development", "software engineer", "software engineering"),
    "backend development": ("backend development", "back-end development", "backend engineering"),
    "frontend development": ("frontend development", "front-end development", "frontend engineering"),
    "full-stack development": ("full-stack development", "full stack development", "fullstack development"),
    "api development": ("api development", "API design", "API integration"),
    "architecture": ("architecture", "architectural design"),
    "project management": ("project management", "manage projects", "project manager"),
    "technical leadership": ("technical leadership", "technical lead", "tech lead"),
    "team leadership": ("team leadership", "lead a team", "leading a team"),
    "mentoring": ("mentoring", "mentor", "coaching"),
    "stakeholder management": ("stakeholder management", "stakeholder communication"),
    "communication": (
        "communication",
        "communication skills",
        "communicate",
        "written communication",
        "communicating technical findings",
        "present complex technical findings",
        "present technical findings",
        "convey complex technical concepts",
        "explain technical findings",
        "share technical findings",
        "communicate technical results",
    ),
    "ownership": (
        "ownership",
        "take ownership",
        "taking ownership",
        "own",
        "owns",
        "owned",
        "owning",
    ),
    "product outcomes": (
        "product outcomes",
        "product goals",
        "achieving product goals",
        "product impact",
        "improve product outcomes",
    ),
    "deadline adherence": (
        "adherence to deadlines",
        "meet deadlines",
        "meeting deadlines",
        "deadline management",
        "deliver on time",
        "on-time delivery",
    ),
    "resource allocation": (
        "resource allocation",
        "allocate resources",
        "efficient resource allocation",
    ),
    "documentation": ("documentation", "technical documentation", "documenting"),
    "code review": ("code review", "code reviews", "review code"),
    "debugging": ("debugging", "debug", "troubleshooting"),
    "collaboration": ("collaboration", "collaborate", "cross-functional"),
    "agile": ("agile", "agile methodology", "Agile concepts"),
    "scrum": ("scrum",),
    "kanban": ("kanban",),
    "software development lifecycle": (
        "software development lifecycle",
        "software development life cycle",
        "software delivery lifecycle",
        "software delivery life cycle",
        "SDLC",
        "software development process",
        "end-to-end software delivery process",
        "end to end software delivery process",
    ),
    "requirements translation": (
        "requirements translation",
        "stakeholder requirements into technical specifications",
        "translate business to technical requirements",
        "translate business requirements into technical requirements",
        "translate business requirements into software",
        "translate client needs into technical specifications",
        "convert customer goals into implementation-ready software specifications",
        "customer goals into implementation-ready software specifications",
        "turn customer requirements into software features",
        "business-to-software requirements translation",
    ),
    "technical execution": (
        "technical execution",
        "technical delivery",
        "hands-on technical delivery",
        "end-to-end technical implementation",
        "end to end technical delivery",
        "technical implementation",
        "execute technical work",
    ),
    "data-driven decision making": (
        "data-driven decision making",
        "data driven decision making",
        "data-driven decisions",
        "data driven decisions",
        "data-informed decisions",
        "data informed decision-making",
        "evidence-based choices",
        "evidence-based decision-making",
        "use data to inform decisions",
    ),
    "pipeline design": (
        "pipeline design",
        "design pipeline",
        "design pipelines",
        "designing pipeline",
        "designing pipelines",
        "design of pipelines",
    ),
    "pipeline development": (
        "pipeline development",
        "develop pipeline",
        "develop pipelines",
        "developing pipeline",
        "developing pipelines",
        "build pipeline",
        "build pipelines",
        "building pipeline",
        "building pipelines",
        "implement pipeline",
        "implement pipelines",
        "implementing pipeline",
        "implementing pipelines",
    ),
    "pipeline deployment": (
        "pipeline deployment",
        "deploy pipeline",
        "deploy pipelines",
        "deploying pipeline",
        "deploying pipelines",
        "deployment of pipeline",
        "deployment of pipelines",
    ),
}

CERTIFICATION_ALIASES: dict[str, tuple[str, ...]] = {
    "ccna": ("ccna",),
    "ccnp": ("ccnp",),
    "ccie": ("ccie",),
    "cissp": ("cissp",),
    "cka": ("cka", "certified kubernetes administrator"),
    "ckad": ("ckad", "certified kubernetes application developer"),
    "cks": ("cks", "certified kubernetes security specialist"),
    "pmp": ("pmp",),
    "comptia": ("comptia", "comp tia"),
    "itil": ("itil",),
}

TAXONOMY: dict[str, tuple[str, tuple[str, ...]]] = {
    **{canonical: ("hard_skill", aliases) for canonical, aliases in HARD_SKILL_ALIASES.items()},
    **{canonical: ("hard_skill", aliases) for canonical, aliases in TECHNICAL_CONCEPT_ALIASES.items()},
    **{canonical: ("responsibility", aliases) for canonical, aliases in RESPONSIBILITY_ALIASES.items()},
    **{canonical: ("certification", aliases) for canonical, aliases in CERTIFICATION_ALIASES.items()},
}

ALIAS_TO_CANONICAL: dict[str, str] = {
    alias.casefold(): canonical
    for canonical, (_kind, aliases) in TAXONOMY.items()
    for alias in aliases
}


__all__ = [
    "ALIAS_TO_CANONICAL",
    "CERTIFICATION_ALIASES",
    "HARD_SKILL_ALIASES",
    "TECHNICAL_CONCEPT_ALIASES",
    "RESPONSIBILITY_ALIASES",
    "TAXONOMY",
]
